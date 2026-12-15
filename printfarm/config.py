"""Configuration of the print-farm simulation.

All model constants live here so that the scenario can be changed (JSON file via
``--config``) without touching the code. Defaults are calibrated against reference data
of the real cell (6 printers, ~1000 jobs, ~50 extruder blockades per printer in 257 days).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from datetime import datetime

_TUPLE_FIELDS = {
    "setup_minutes",
    "repair_minutes",
    "service_minutes",
    "clustered_days",
    "first_service_days",
}


@dataclass
class FarmConfig:
    # --- general -----------------------------------------------------------------------
    seed: int = 1                       # all random streams derive from this seed
    start: str = "2026-01-05 08:45:21"  # simulated start time
    num_printers: int = 6
    total_jobs: int | None = None       # None = endless supply of jobs
    # --- maintenance resources ---------------------------------------------------------
    technicians: int = 2                # max. number of printers in service at the same time
    service_only_in_shift: bool = True  # technicians only work in the shift (workdays 8-17 h)
    shift_start_hour: int = 8
    shift_end_hour: int = 17
    # --- durations in minutes (uniform, inclusive) ------------------------------------
    setup_minutes: tuple = (15, 22)     # job set-up (material / colour change)
    repair_minutes: tuple = (15, 22)    # clearing an error during the shift
    service_minutes: tuple = (30, 45)   # preventive service (extruder cleaning)
    # --- hidden wear state "extruder fouling" f ---------------------------------------
    # f grows per print minute; the extruder blocks when f reaches the cycle's critical
    # value f_crit (~1). Service or the repair after a blockade resets f to 0.
    fouling_calm_minutes: float = 6000.0    # print minutes until f=1 in a calm phase
    fouling_clustered_minutes: float = 1000.0 # print minutes until f=1 in a clustered phase
    calm_mean_days: float = 6.0             # mean length of calm phases (exponential)
    clustered_days: tuple = (1.0, 3.0)      # length of clustered phases (uniform)
    clustered_start_p: float = 0.2          # probability that a printer starts clustered
    job_wear_sigma: float = 0.35            # log-normal spread of the wear rate per print
    f_crit_sigma: float = 0.15              # log-normal spread of f_crit per cycle
    power_signature: float = 0.05           # power draw rises by this factor * f (precursor)
    # --- other errors (empty filament, connection, crash, ...) -------------------------
    other_error_rate: float = 1 / 1200      # per print minute, until the first service
    first_service_days: tuple = (4.0, 10.0) # day of the first service of each printer
    printer2_slowdown: float = 1.1          # printer 2 is systematically 10 % slower
    # --- cost model (used for KPI "cost_total") ----------------------------------------
    cost_downtime_per_hour: float = 40.0    # per hour a printer is in error or in service
    cost_material_per_kg: float = 25.0      # filament lost in failed prints
    cost_service: float = 30.0              # per service action

    def __post_init__(self) -> None:
        for name in _TUPLE_FIELDS:
            setattr(self, name, tuple(getattr(self, name)))

    @property
    def start_dt(self) -> datetime:
        return datetime.strptime(self.start, "%Y-%m-%d %H:%M:%S")

    def with_(self, **changes) -> "FarmConfig":
        return replace(self, **changes)

    @classmethod
    def from_json(cls, path: str) -> "FarmConfig":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        return cls(**data)
