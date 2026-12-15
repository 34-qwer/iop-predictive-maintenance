"""Maintenance policies for the headless runner and reference baselines.

A policy sees only what an OPC UA client would see (``Observation``) and returns service
requests. Write your own by subclassing ``Policy`` and pass it as ``module:ClassName`` to
``python -m printfarm evaluate --policy``.
"""
from __future__ import annotations

from collections import deque
from datetime import timedelta

from .model import ACCEPTED, NOMINAL_POWER_STEP, Observation, ServiceRequest


class Policy:
    name = "policy"
    interval = 1  # call act() every n simulated minutes

    def bind(self, farm) -> None:
        self.farm = farm

    def act(self, obs: Observation) -> list[ServiceRequest]:
        return []

    def on_result(self, request: ServiceRequest, result: str, now) -> None:
        pass


class NoMaintenance(Policy):
    """Run to failure: errors are only repaired reactively."""

    name = "none"


class Periodic(Policy):
    """Time-based preventive service every ``days`` days per printer (staggered)."""

    def __init__(self, days: float = 14.0):
        self.days = float(days)
        self.name = f"periodic:{days:g}"

    def bind(self, farm) -> None:
        super().bind(farm)
        n = len(farm.printers)
        self.next_due = {
            p.id: farm.start + timedelta(days=self.days * (p.id + 1) / n) for p in farm.printers
        }

    def act(self, obs):
        if not obs.in_shift:
            return []
        return [
            ServiceRequest(p.id, False)
            for p in obs.printers
            if obs.time >= self.next_due[p.id] and p.state in ("idle", "ready")
        ]

    def on_result(self, request, result, now):
        if result == ACCEPTED:
            self.next_due[request.printer_id] = now + timedelta(days=self.days)


class SlopePredictor(Policy):
    """Condition-based service from the power signature (uses only observable data).

    The mean power increment per print minute is ``NOMINAL * (1 + 0.05 f)``; the policy
    estimates the hidden fouling f from a sliding window and services printers whose
    estimate exceeds ``threshold``.
    """

    def __init__(self, threshold: float = 0.7, window: int = 240, min_samples: int = 120,
                 signature: float = 0.05):
        self.threshold = float(threshold)
        self.window = int(window)
        self.min_samples = int(min_samples)
        self.signature = signature
        self.name = f"slope:{threshold:g}"
        self.prev = {}
        self.win = {}

    def estimate(self, pid: int) -> float | None:
        w = self.win.get(pid)
        if w is None or len(w) < self.min_samples:
            return None
        mean = sum(w) / len(w)
        return (mean / NOMINAL_POWER_STEP - 1.0) / self.signature

    def act(self, obs):
        reqs = []
        for p in obs.printers:
            prev = self.prev.get(p.id)
            w = self.win.setdefault(p.id, deque(maxlen=self.window))
            if prev is not None and prev.state == "printing" and p.state == "printing":
                w.append(p.total_power - prev.total_power)
            self.prev[p.id] = p
            if obs.in_shift and p.state in ("idle", "ready", "setup"):
                f_hat = self.estimate(p.id)
                if f_hat is not None and f_hat >= self.threshold:
                    reqs.append(ServiceRequest(p.id, False))
        return reqs

    def on_result(self, request, result, now):
        if result == ACCEPTED:
            self.win[request.printer_id].clear()


def make_policy(spec: str) -> Policy:
    """``none`` | ``periodic:DAYS`` | ``slope:THRESHOLD`` | ``module:Class``."""
    head, _, arg = spec.partition(":")
    if head == "none":
        return NoMaintenance()
    if head == "periodic":
        return Periodic(float(arg or 14))
    if head == "slope":
        return SlopePredictor(float(arg or 0.7))
    import importlib

    module = importlib.import_module(head)
    return getattr(module, arg)()
