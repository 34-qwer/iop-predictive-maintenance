"""CSV output in the printer log format (semicolon, decimal comma).

Files written to the output directory:
  Printer_<i>.csv          one row per minute: Timestamp;State;Temp_Extruder;Temp_Bed;Filament;Total_Power
  Printer_<i>_error.csv    Timestamp;Error
  Printproduction.csv      one row per print attempt (completed / failed)
  Printproduction_QM_scrap.csv  quality-control result per completed job
  events.csv               ground truth (hidden wear state at errors and services); not to be used as a feature
  Printer_<i>_truth.csv    optional per-minute hidden state (--truth)
  predictions.csv          (serve mode) risk scores / warnings written by agents
"""
from __future__ import annotations

import os


def _num(x) -> str:
    return str(x).replace(".", ",")


class CsvSink:
    def __init__(self, outdir: str, num_printers: int, truth: bool = False):
        os.makedirs(outdir, exist_ok=True)
        self.outdir = outdir

        def open_(name, header):
            f = open(os.path.join(outdir, name), "w", encoding="utf-8", newline="\n",
                     buffering=1 << 20)
            f.write(header + "\n")
            return f

        self.printer_f = [
            open_(f"Printer_{i}.csv", "Timestamp;State;Temp_Extruder;Temp_Bed;Filament;Total_Power")
            for i in range(num_printers)
        ]
        self.error_f = [open_(f"Printer_{i}_error.csv", "Timestamp;Error") for i in range(num_printers)]
        self.prod_f = open_(
            "Printproduction.csv",
            "Order;Start;BOM Item;Material;Colour;Target Duration;Actual Duration;Status;"
            "Printer;Lot size;Material qty. in g",
        )
        self.scrap_f = open_(
            "Printproduction_QM_scrap.csv",
            "Order;BOM Item;Printer;Lot size;material breakout;support structure remains;"
            "under-extrusion;warpage;OK;not OK",
        )
        self.event_f = open_("events.csv", "Timestamp;Printer;Event;Detail;Fouling;F_crit")
        self.pred_f = None
        self.truth_f = None
        if truth:
            self.truth_f = [
                open_(f"Printer_{i}_truth.csv", "Timestamp;Fouling;F_crit;Clustered")
                for i in range(num_printers)
            ]

    def printer_rows(self, ts: str, printers) -> None:
        for p in printers:
            self.printer_f[p.id].write(
                f"{ts};{p.state};{_num(p.ext)};{_num(p.bed)};{p.filament_present()};"
                f"{_num(round(p.power, 4))}\n"
            )
            if self.truth_f is not None:
                self.truth_f[p.id].write(
                    f"{ts};{p.fouling:.5f};{p.f_crit:.4f};{int(p.regime.clustered(p.farm.now))}\n"
                )

    def error(self, ts: str, pid: int, name: str) -> None:
        self.error_f[pid].write(f"{ts};{name}\n")

    def event(self, row) -> None:
        now, pid, kind, detail, f, fc = row
        self.event_f.write(f"{now:%Y-%m-%d %H:%M:%S};{pid};{kind};{detail};{_num(f)};{_num(fc)}\n")

    def job_row(self, order, start, job, duration, status, pid, grams) -> None:
        self.prod_f.write(
            f"{order};{start:%Y-%m-%d %H:%M:%S};{job.part.pos}a;PETG;{job.color};"
            f"{job.part.duration};{duration};{status};{pid};{job.lot};{grams}\n"
        )

    def scrap_row(self, order, job, pid, numbers) -> None:
        counts, ok, nio = numbers
        self.scrap_f.write(
            f"{order};{job.part.pos}a;{pid};{job.lot};{counts['material breakout']};"
            f"{counts['support structure remains']};{counts['under-extrusion']};"
            f"{counts['warpage']};{ok};{nio}\n"
        )

    def prediction(self, sim_time, pid, risk, warning) -> None:
        if self.pred_f is None:
            self.pred_f = open(os.path.join(self.outdir, "predictions.csv"), "w", encoding="utf-8",
                               newline="\n")
            self.pred_f.write("Timestamp;Printer;RiskScore;EarlyWarning\n")
        self.pred_f.write(f"{sim_time:%Y-%m-%d %H:%M:%S};{pid};{_num(round(risk, 4))};{int(warning)}\n")
        self.pred_f.flush()

    def flush(self) -> None:
        for f in self._all():
            f.flush()

    def close(self) -> None:
        for f in self._all():
            f.close()

    def _all(self):
        files = [*self.printer_f, *self.error_f, self.prod_f, self.scrap_f, self.event_f]
        if self.pred_f is not None:
            files.append(self.pred_f)
        if self.truth_f is not None:
            files.extend(self.truth_f)
        return files
