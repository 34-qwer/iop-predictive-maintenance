"""Headless runs: dataset generation and policy evaluation."""
from __future__ import annotations

from datetime import timedelta

from .config import FarmConfig
from .kpi import summarize
from .model import Farm
from .policies import Policy
from .sinks import CsvSink


def run(cfg: FarmConfig, policy: Policy | None = None, days: float | None = None,
        sink: CsvSink | None = None, progress: bool = False) -> Farm:
    farm = Farm(cfg, sink)
    if policy is not None:
        policy.bind(farm)
    end = farm.start + timedelta(days=days) if days else None
    interval = policy.interval if policy else 1
    while True:
        if end is not None and farm.now >= end:
            break
        if farm.finished:
            break
        if policy is not None and farm.minute % interval == 0:
            for req in policy.act(farm.observe()) or ():
                result = farm.request_service(req.printer_id, req.force)
                policy.on_result(req, result, farm.now)
        farm.step()
        if progress and farm.minute % (1440 * 10) == 0:
            print(f"  simulated {farm.minute // 1440} days, {farm.completed} jobs completed", flush=True)
    return farm


def evaluate(cfg: FarmConfig, policy_factory, seeds, days: float) -> list[dict]:
    rows = []
    for seed in seeds:
        policy = policy_factory()
        farm = run(cfg.with_(seed=seed, total_jobs=None), policy, days=days)
        row = {"policy": policy.name, "seed": seed}
        row.update(summarize(farm))
        rows.append(row)
    return rows
