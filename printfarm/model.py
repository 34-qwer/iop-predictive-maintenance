"""Core model: printers, jobs and the farm. Plain Python, one step = one minute.

Design notes
------------
* Every printer has a *hidden* wear state ``fouling`` (extruder fouling). It grows while
  printing, faster in "clustered" phases, and is only visible indirectly through a slightly
  increased power draw. When it reaches the cycle's critical value the extruder blocks.
  A service (``Farm.request_service``) or the repair after a blockade resets it.
* All random streams are derived from ``cfg.seed``: the job sequence, the regime phases and
  the critical values do not depend on what a policy does, so different maintenance
  strategies can be compared on identical scenarios (common random numbers).
"""
from __future__ import annotations

import random
from collections import defaultdict, deque, namedtuple
from datetime import datetime, timedelta

from .config import FarmConfig
from .parts import (
    COLORS,
    OTHER_ERROR_WEIGHTS,
    OTHER_ERRORS,
    PART_WEIGHTS,
    PARTS,
    SCRAP_REASONS,
    SCRAP_WEIGHTS,
)
from .shifts import ShiftCalendar

STATES = ("idle", "setup", "printing", "ready", "error", "maintenance")

PrinterObs = namedtuple(
    "PrinterObs",
    "id state temp_extruder temp_bed filament total_power order last_error last_error_time",
)
Observation = namedtuple("Observation", "time in_shift technicians_free printers")
ServiceRequest = namedtuple("ServiceRequest", "printer_id force", defaults=(False,))

ACCEPTED = "ACCEPTED"
REJECTED_UNKNOWN = "REJECTED_UNKNOWN_PRINTER"
REJECTED_BUSY = "REJECTED_BUSY"
REJECTED_PRINTING = "REJECTED_PRINTING"
REJECTED_OFF_SHIFT = "REJECTED_OFF_SHIFT"
REJECTED_NO_TECHNICIAN = "REJECTED_NO_TECHNICIAN"

NOMINAL_POWER_STEP = (85.0 + 112.0) / 2 / 60000.0  # mean power increment per print minute


class Job:
    __slots__ = ("job_id", "part", "color", "lot", "planned", "grams")

    def __init__(self, job_id, part, color, lot, planned, grams):
        self.job_id = job_id
        self.part = part
        self.color = color
        self.lot = lot
        self.planned = planned
        self.grams = grams


class JobSource:
    """Deterministic, endless sequence of jobs."""

    def __init__(self, cfg: FarmConfig):
        self.rng = random.Random(f"{cfg.seed}:jobs")
        self.n = 0

    def next(self) -> Job:
        rng = self.rng
        part = rng.choices(PARTS, weights=PART_WEIGHTS, k=1)[0]
        color = rng.choice(COLORS)
        lot = part.lotsize
        if part.pos != 1:
            lot = int(rng.choice([lot / 2, lot]))
        planned = round(part.duration * lot * rng.uniform(0.9, 1.1))
        self.n += 1
        return Job(self.n, part, color, lot, planned, part.filament_weight * lot)


class Regime:
    """Alternating calm / clustered phases of the fouling rate (independent of the policy)."""

    def __init__(self, cfg: FarmConfig, rng: random.Random, start: datetime):
        self.cfg = cfg
        self.rng = rng
        self.calm_rate = 1.0 / cfg.fouling_calm_minutes
        self.hot_rate = 1.0 / cfg.fouling_clustered_minutes
        clustered = rng.random() < cfg.clustered_start_p
        self.phases = [(start, start + timedelta(days=self._length(clustered)), clustered)]
        self.i = 0

    def _length(self, clustered: bool) -> float:
        if clustered:
            return self.rng.uniform(*self.cfg.clustered_days)
        return self.rng.expovariate(1.0 / self.cfg.calm_mean_days)

    def clustered(self, now: datetime) -> bool:
        while self.phases[self.i][1] <= now:
            self.i += 1
            if self.i == len(self.phases):
                _, end, c = self.phases[-1]
                c = not c
                self.phases.append((end, end + timedelta(days=self._length(c)), c))
        return self.phases[self.i][2]

    def rate(self, now: datetime) -> float:
        return self.hot_rate if self.clustered(now) else self.calm_rate


class Printer:
    def __init__(self, pid: int, farm: "Farm"):
        cfg = farm.cfg
        self.id = pid
        self.farm = farm
        self.cfg = cfg
        self.rng = random.Random(f"{cfg.seed}:printer:{pid}")
        self.cycle_rng = random.Random(f"{cfg.seed}:cycle:{pid}")
        self.regime = Regime(cfg, random.Random(f"{cfg.seed}:regime:{pid}"), farm.start)

        self.state = "idle"
        self.timer = 0
        self.ext = round(self.rng.uniform(18.0, 22.0), 2)
        self.bed = round(self.rng.uniform(18.0, 22.0), 2)
        self.power = round(self.rng.uniform(180.0, 220.0), 3)  # energy counter (kWh-like)
        self.job: Job | None = None
        self.order_no: str | None = None
        self.job_start: datetime | None = None
        self.planned_total = 0
        self.remaining = 0
        self.last_error: str | None = None
        self.last_error_time: datetime | None = None

        # hidden state
        self.fouling = 0.0
        self.cycle = 0
        self.f_crit = self._draw_f_crit()
        self.job_wear = 1.0
        self.first_service_at = farm.start + timedelta(
            days=self.cycle_rng.uniform(*cfg.first_service_days)
        )

        self.state_minutes: dict[str, int] = defaultdict(int)
        self.counters: dict[str, float] = defaultdict(float)
        self.service_fouling: list[float] = []

    # ------------------------------------------------------------------ helpers
    def _draw_f_crit(self) -> float:
        return max(0.5, self.cycle_rng.lognormvariate(0.0, self.cfg.f_crit_sigma))

    def _reset_wear(self) -> None:
        self.fouling = 0.0
        self.cycle += 1
        self.f_crit = self._draw_f_crit()

    def filament_present(self) -> bool:
        if self.state == "setup" and 5 < self.timer < 15:
            return False
        if self.state == "error" and self.last_error == "Empty filament":
            return False
        return True

    def observe(self) -> PrinterObs:
        return PrinterObs(
            self.id,
            self.state,
            self.ext,
            self.bed,
            self.filament_present(),
            round(self.power, 4),
            self.order_no if self.state == "printing" else None,
            self.last_error,
            self.last_error_time,
        )

    def _heat(self) -> None:
        rng = self.rng
        if self.bed < 90.0:
            self.bed += round(rng.uniform(9.0, 15.0), 2)
        else:
            self.bed = round(self.bed * rng.uniform(0.995, 1.005), 2)
        if self.bed > 91.0:
            self.bed = 90.0 + round(rng.uniform(0.1, 1.0), 2)
        if self.ext < 250.0:
            self.ext += round(rng.uniform(35.0, 45.0), 2)
        else:
            self.ext = round(self.ext * rng.uniform(0.999, 1.001), 2)
        if self.ext > 251.0:
            self.ext = 250.0 + round(rng.uniform(0.1, 1.0), 2)

    def _cool(self) -> None:
        rng = self.rng
        if self.bed > 20.0:
            self.bed = round(self.bed - rng.uniform(10, 20), 2)
        if self.bed <= 20.0:
            self.bed = round(rng.uniform(18.0, 20.0), 2)
        if self.ext > 20.0:
            self.ext = round(self.ext - rng.uniform(25, 35), 2)
        if self.ext <= 20.0:
            self.ext = round(rng.uniform(18.0, 20.0), 2)

    def _wait_after_event(self, now: datetime) -> int:
        """Minutes the printer stays in ready/error: short during the shift, else until the
        next shift starts."""
        if self.farm.cal.in_shift(now):
            return self.rng.randint(*self.cfg.repair_minutes)
        return self.farm.cal.minutes_to_next_shift(now, self.id)

    # ------------------------------------------------------------------ simulation step
    def step(self, now: datetime) -> None:
        rng = self.rng
        st = self.state
        if st == "printing":
            self._print_minute(now)
        elif st == "idle":
            job = self.farm.take_job()
            if job is not None:
                self.job = job
                self.state = "setup"
                self.timer = rng.randint(*self.cfg.setup_minutes)
        elif st == "setup":
            self.power += rng.uniform(35.0, 55.0) / 60000.0
            self.timer -= 1
            if self.timer <= 0:
                self._start_print(now)
        else:  # ready, error, maintenance
            self.power += rng.uniform(35.0, 55.0) / 60000.0
            self._cool()
            self.timer -= 1
            if self.timer <= 0:
                self._recover(now)
        self.state_minutes[self.state] += 1

    def _start_print(self, now: datetime) -> None:
        job = self.job
        planned = job.planned
        if self.id == 2:
            planned = int(planned * self.cfg.printer2_slowdown)
        self.planned_total = planned
        self.remaining = planned
        self.job_start = now
        self.order_no = self.farm.new_order_number(now)
        self.job_wear = self.rng.lognormvariate(0.0, self.cfg.job_wear_sigma)
        self.state = "printing"

    def _print_minute(self, now: datetime) -> None:
        rng = self.rng
        cfg = self.cfg
        self._heat()
        self.counters["print_minutes"] += 1
        self.fouling += self.regime.rate(now) * self.job_wear
        self.power += (
            rng.uniform(85.0, 112.0) / 60000.0 * (1.0 + cfg.power_signature * self.fouling)
        )
        if self.fouling >= self.f_crit:
            self._fail(now, "Extruder blocked")
            return
        if now < self.first_service_at and rng.random() < cfg.other_error_rate:
            name = rng.choices(OTHER_ERRORS, weights=OTHER_ERROR_WEIGHTS, k=1)[0]
            self._fail(now, name)
            return
        self.remaining -= 1
        if self.remaining <= 0:
            self._complete(now)

    def _complete(self, now: datetime) -> None:
        self.farm.job_completed(self, now)
        self.job = None
        self.order_no = None
        self.state = "ready"
        self.timer = self._wait_after_event(now)

    def _fail(self, now: datetime, name: str) -> None:
        self.last_error = name
        self.last_error_time = now
        self.counters["errors"] += 1
        self.counters["errors:" + name] += 1
        self.farm.log_error(self, now, name)
        self.farm.job_failed(self, now, reason=name)
        self.job = None
        self.order_no = None
        self.remaining = 0
        self.state = "error"
        self.timer = self._wait_after_event(now)

    def _recover(self, now: datetime) -> None:
        prev = self.state
        if prev == "error" and self.last_error == "Extruder blocked":
            self._reset_wear()  # blockage cleared
        elif prev == "maintenance":
            self._reset_wear()
            self.farm.event(now, self, "service_end")
        self.state = "idle"

    # ------------------------------------------------------------------ service
    def begin_service(self, now: datetime) -> None:
        self.service_fouling.append(self.fouling)
        self.counters["services"] += 1
        self.first_service_at = min(self.first_service_at, now)  # teething problems fixed
        self.state = "maintenance"
        self.timer = self.rng.randint(*self.cfg.service_minutes)
        self.farm.event(now, self, "service_start")


class Farm:
    def __init__(self, cfg: FarmConfig, sink=None):
        self.cfg = cfg
        self.sink = sink
        self.start = cfg.start_dt
        self.now = self.start
        self.minute = 0
        self.cal = ShiftCalendar(cfg.shift_start_hour, cfg.shift_end_hour)
        self.source = JobSource(cfg)
        self.queue: deque[Job] = deque()
        self.issued = 0
        self.completed = 0
        self.failed = 0
        self.monthly_cnt = 0
        self.qm_rng = random.Random(f"{cfg.seed}:qm")
        self.events: list[tuple] = []
        self.printers = [Printer(i, self) for i in range(cfg.num_printers)]
        self.ts = self.now.strftime("%Y-%m-%d %H:%M:%S")

    # ------------------------------------------------------------------ jobs & logging
    def take_job(self) -> Job | None:
        if self.queue:
            return self.queue.popleft()
        if self.cfg.total_jobs is not None and self.issued >= self.cfg.total_jobs:
            return None
        self.issued += 1
        return self.source.next()

    def new_order_number(self, now: datetime) -> str:
        self.monthly_cnt += 1
        return f"{now.year - 2000}{now.month:02d}_{self.monthly_cnt:03d}"

    def event(self, now, printer, kind, detail=""):
        row = (now, printer.id, kind, detail, round(printer.fouling, 4), round(printer.f_crit, 4))
        self.events.append(row)
        if self.sink:
            self.sink.event(row)

    def log_error(self, printer, now, name):
        self.event(now, printer, "error", name)
        if self.sink:
            self.sink.error(self.ts, printer.id, name)

    def job_completed(self, printer: Printer, now: datetime) -> None:
        job = printer.job
        self.completed += 1
        duration = int((now - printer.job_start).total_seconds() / 60)
        printer.counters["jobs_completed"] += 1
        if self.sink:
            self.sink.job_row(
                printer.order_no, printer.job_start, job, duration, "completed", printer.id,
                float(job.grams),
            )
            self.sink.scrap_row(printer.order_no, job, printer.id, self._scrap_numbers(job))

    def job_failed(self, printer: Printer, now: datetime, reason: str) -> None:
        job = printer.job
        self.failed += 1
        duration = int((now - printer.job_start).total_seconds() / 60)
        share = duration / printer.planned_total if printer.planned_total else 1.0
        grams = int(job.grams * min(1.0, share))
        printer.counters["jobs_failed"] += 1
        printer.counters["grams_lost"] += grams
        printer.counters["wasted_print_minutes"] += duration
        if self.sink:
            self.sink.job_row(
                printer.order_no, printer.job_start, job, duration, "failed", printer.id, grams
            )
        self.queue.appendleft(job)  # rework gets priority

    def _scrap_numbers(self, job: Job):
        rng = self.qm_rng
        nio = rng.randint(0, job.lot)
        reason = rng.choices(SCRAP_REASONS, weights=SCRAP_WEIGHTS, k=1)[0]
        if job.part.pos == 1 and rng.random() < 0.7:
            reason = "warpage"
        if job.part.pos == 5 and rng.random() < 0.7:
            reason = "support structure remains"
        counts = dict.fromkeys(SCRAP_REASONS, 0)
        if rng.random() < 0.25:
            counts[reason] = nio
        else:
            nio = 0
        return counts, job.lot - nio, nio

    # ------------------------------------------------------------------ service API
    def technicians_free(self) -> int:
        busy = sum(1 for p in self.printers if p.state == "maintenance")
        return max(0, self.cfg.technicians - busy)

    def request_service(self, printer_id: int, force: bool = False) -> str:
        """Start a preventive service (extruder cleaning) on a printer.

        Allowed in states idle / ready / setup. A running print is only aborted with
        ``force=True`` (the job fails and its material is lost). Returns a result code.
        """
        if not 0 <= printer_id < len(self.printers):
            return REJECTED_UNKNOWN
        p = self.printers[printer_id]
        now = self.now
        if p.state in ("error", "maintenance"):
            return REJECTED_BUSY
        if self.cfg.service_only_in_shift and not self.cal.in_shift(now):
            return REJECTED_OFF_SHIFT
        if self.technicians_free() <= 0:
            return REJECTED_NO_TECHNICIAN
        if p.state == "printing":
            if not force:
                return REJECTED_PRINTING
            p.counters["services_aborting_print"] += 1
            self.event(now, p, "print_aborted_for_service", p.order_no or "")
            self.job_failed(p, now, reason="service")
            p.job = None
            p.order_no = None
            p.remaining = 0
        elif p.state == "setup":
            self.queue.appendleft(p.job)
            p.job = None
        p.begin_service(now)
        return ACCEPTED

    # ------------------------------------------------------------------ stepping
    def step(self) -> None:
        now = self.now
        self.ts = now.strftime("%Y-%m-%d %H:%M:%S")
        for p in self.printers:
            p.step(now)
        if self.sink:
            self.sink.printer_rows(self.ts, self.printers)
        nxt = now + timedelta(minutes=1)
        if nxt.month != now.month:
            self.monthly_cnt = 0
        self.now = nxt
        self.minute += 1

    def observe(self) -> Observation:
        return Observation(
            self.now,
            self.cal.in_shift(self.now),
            self.technicians_free(),
            [p.observe() for p in self.printers],
        )

    @property
    def finished(self) -> bool:
        return self.cfg.total_jobs is not None and self.completed >= self.cfg.total_jobs
