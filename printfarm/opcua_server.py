"""OPC UA front end of the simulation (asyncua).

Address space (namespace http://ostfalia.de/iop/printfarm, all NodeIds are strings):

  PrintFarm                        Object   ns=<idx>;s=PrintFarm
    Clock, InShift, TechniciansFree, QueueLength, JobsCompleted, JobsFailed, SimSpeed
    KPI.<name>                     read-only KPIs (updated every 15 simulated minutes)
    Printer_<i>                    Object
      Printer_<i>.State            idle | setup | printing | ready | error | maintenance
      Printer_<i>.TempExtruder, .TempBed, .Filament, .TotalPower
      Printer_<i>.CurrentOrder, .LastError, .LastErrorTime
      Printer_<i>.LastServiceResult
      Printer_<i>.ServiceRequested  (writable) flag-style service request
      Printer_<i>.RiskScore         (writable) written by your predictor
      Printer_<i>.EarlyWarning      (writable) written by your predictor
      Printer_<i>.StartService      Method(force: Boolean) -> String result code
"""
from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime

from asyncua import Server, ua

from .config import FarmConfig
from .kpi import summarize
from .model import ACCEPTED, Farm
from .sinks import CsvSink

NS_URI = "http://ostfalia.de/iop/printfarm"


class FarmServer:
    def __init__(self, farm: Farm, endpoint: str, speed: float, expose_truth: bool = False):
        self.farm = farm
        self.endpoint = endpoint
        self.speed = speed
        self.expose_truth = expose_truth
        self.server = Server()
        self.idx = 0
        self.nodes: dict[str, object] = {}
        self.last: dict[str, object] = {}
        self.types: dict[str, ua.VariantType] = {}

    # ---------------------------------------------------------------- address space
    async def _var(self, parent, ident, name, value, vt, writable=False):
        node = await parent.add_variable(
            ua.NodeId(ident, self.idx), ua.QualifiedName(name, self.idx), ua.Variant(value, vt)
        )
        if writable:
            await node.set_writable()
        self.nodes[ident] = node
        self.types[ident] = vt
        self.last[ident] = value
        return node

    async def build(self) -> None:
        s = self.server
        await s.init()
        s.set_endpoint(self.endpoint)
        s.set_server_name("IoP PrintFarm Simulation")
        s.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        self.idx = idx = await s.register_namespace(NS_URI)
        V = ua.VariantType
        farm_obj = await s.nodes.objects.add_object(ua.NodeId("PrintFarm", idx),
                                                    ua.QualifiedName("PrintFarm", idx))
        await self._var(farm_obj, "Clock", "Clock", self._clock(), V.String)
        await self._var(farm_obj, "InShift", "InShift", False, V.Boolean)
        await self._var(farm_obj, "TechniciansFree", "TechniciansFree", self.farm.cfg.technicians, V.Int32)
        await self._var(farm_obj, "QueueLength", "QueueLength", 0, V.Int32)
        await self._var(farm_obj, "JobsCompleted", "JobsCompleted", 0, V.Int32)
        await self._var(farm_obj, "JobsFailed", "JobsFailed", 0, V.Int32)
        await self._var(farm_obj, "SimSpeed", "SimSpeed", float(self.speed), V.Double)

        kpi_obj = await farm_obj.add_object(ua.NodeId("KPI", idx), ua.QualifiedName("KPI", idx))
        for key, value in summarize(self.farm).items():
            if value is None:
                value = 0.0
            vt = V.Int32 if isinstance(value, int) else V.Double
            await self._var(kpi_obj, f"KPI.{key}", key, value, vt)

        for p in self.farm.printers:
            name = f"Printer_{p.id}"
            obj = await farm_obj.add_object(ua.NodeId(name, idx), ua.QualifiedName(name, idx))
            o = p.observe()
            await self._var(obj, f"{name}.State", "State", o.state, V.String)
            await self._var(obj, f"{name}.TempExtruder", "TempExtruder", float(o.temp_extruder), V.Double)
            await self._var(obj, f"{name}.TempBed", "TempBed", float(o.temp_bed), V.Double)
            await self._var(obj, f"{name}.Filament", "Filament", True, V.Boolean)
            await self._var(obj, f"{name}.TotalPower", "TotalPower", float(o.total_power), V.Double)
            await self._var(obj, f"{name}.CurrentOrder", "CurrentOrder", "", V.String)
            await self._var(obj, f"{name}.LastError", "LastError", "", V.String)
            await self._var(obj, f"{name}.LastErrorTime", "LastErrorTime", "", V.String)
            await self._var(obj, f"{name}.LastServiceResult", "LastServiceResult", "", V.String)
            await self._var(obj, f"{name}.ServiceRequested", "ServiceRequested", False, V.Boolean, True)
            await self._var(obj, f"{name}.RiskScore", "RiskScore", 0.0, V.Double, True)
            await self._var(obj, f"{name}.EarlyWarning", "EarlyWarning", False, V.Boolean, True)
            if self.expose_truth:
                await self._var(obj, f"{name}.Debug_Fouling", "Debug_Fouling", 0.0, V.Double)
                await self._var(obj, f"{name}.Debug_FCrit", "Debug_FCrit", 1.0, V.Double)
            await obj.add_method(
                ua.NodeId(f"{name}.StartService", idx),
                ua.QualifiedName("StartService", idx),
                self._make_service_method(p.id),
                [V.Boolean],
                [V.String],
            )

    def _make_service_method(self, pid: int):
        async def start_service(parent, *args):
            force = False
            if args:
                force = bool(getattr(args[0], "Value", args[0]))
            result = self.farm.request_service(pid, force)
            await self._set(f"Printer_{pid}.LastServiceResult", result)
            return [ua.Variant(result, ua.VariantType.String)]

        return start_service

    # ---------------------------------------------------------------- helpers
    def _clock(self) -> str:
        return self.farm.now.strftime("%Y-%m-%dT%H:%M:%S")

    async def _set(self, ident: str, value) -> None:
        if self.last.get(ident) != value:
            self.last[ident] = value
            await self.nodes[ident].write_value(ua.Variant(value, self.types[ident]))

    async def _publish(self) -> None:
        farm = self.farm
        await self._set("Clock", self._clock())
        await self._set("InShift", farm.cal.in_shift(farm.now))
        await self._set("TechniciansFree", farm.technicians_free())
        await self._set("QueueLength", len(farm.queue))
        await self._set("JobsCompleted", farm.completed)
        await self._set("JobsFailed", farm.failed)
        for p in farm.printers:
            o = p.observe()
            n = f"Printer_{p.id}"
            await self._set(f"{n}.State", o.state)
            await self._set(f"{n}.TempExtruder", float(o.temp_extruder))
            await self._set(f"{n}.TempBed", float(o.temp_bed))
            await self._set(f"{n}.Filament", bool(o.filament))
            await self._set(f"{n}.TotalPower", float(o.total_power))
            await self._set(f"{n}.CurrentOrder", o.order or "")
            await self._set(f"{n}.LastError", o.last_error or "")
            await self._set(
                f"{n}.LastErrorTime",
                o.last_error_time.strftime("%Y-%m-%dT%H:%M:%S") if o.last_error_time else "",
            )
            if self.expose_truth:
                await self._set(f"{n}.Debug_Fouling", round(p.fouling, 4))
                await self._set(f"{n}.Debug_FCrit", round(p.f_crit, 4))
        if farm.minute % 15 == 0:
            for key, value in summarize(farm).items():
                ident = f"KPI.{key}"
                vt = self.types[ident]
                value = 0 if value is None else value
                await self._set(ident, int(value) if vt == ua.VariantType.Int32 else float(value))

    async def _read_agent_inputs(self) -> None:
        farm = self.farm
        sink = farm.sink
        for p in farm.printers:
            n = f"Printer_{p.id}"
            if await self.nodes[f"{n}.ServiceRequested"].read_value():
                result = farm.request_service(p.id, False)
                await self._set(f"{n}.LastServiceResult", result)
                if result == ACCEPTED:
                    await self._set(f"{n}.ServiceRequested", False)
                    await self.nodes[f"{n}.ServiceRequested"].write_value(
                        ua.Variant(False, ua.VariantType.Boolean))
            if sink is not None:
                risk = float(await self.nodes[f"{n}.RiskScore"].read_value())
                warn = bool(await self.nodes[f"{n}.EarlyWarning"].read_value())
                prev = self._pred.get(p.id)
                if prev != (risk, warn):
                    self._pred[p.id] = (risk, warn)
                    sink.prediction(farm.now, p.id, risk, warn)

    # ---------------------------------------------------------------- main loop
    async def run(self) -> None:
        self._pred: dict[int, tuple] = {}
        await self.build()
        period = 1.0 / self.speed if self.speed > 0 else 0.0
        print(f"OPC UA server listening on {self.endpoint}  (namespace {NS_URI}, "
              f"seed {self.farm.cfg.seed}, {self.speed:g} sim-min/s)", flush=True)
        async with self.server:
            next_t = time.monotonic()
            while True:
                await self._read_agent_inputs()
                self.farm.step()
                await self._publish()
                if self.farm.sink is not None and self.farm.minute % 60 == 0:
                    self.farm.sink.flush()
                next_t += period
                delay = next_t - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                else:
                    next_t = time.monotonic()
                    await asyncio.sleep(0)


async def serve(cfg: FarmConfig, endpoint: str, speed: float, data_dir: str,
                truth: bool = False, expose_truth: bool = False) -> None:
    sink = CsvSink(data_dir, cfg.num_printers, truth=truth) if data_dir else None
    farm = Farm(cfg, sink)
    server = FarmServer(farm, endpoint, speed, expose_truth)
    try:
        await server.run()
    finally:
        if sink is not None:
            sink.close()
