"""Key performance indicators of a simulation run."""
from __future__ import annotations

from .model import Farm


def summarize(farm: Farm) -> dict:
    cfg = farm.cfg
    minutes = max(1, farm.minute)
    n = len(farm.printers)

    def total(key):
        return sum(p.counters.get(key, 0) for p in farm.printers)

    state_total = {}
    for p in farm.printers:
        for s, m in p.state_minutes.items():
            state_total[s] = state_total.get(s, 0) + m
    downtime = state_total.get("error", 0) + state_total.get("maintenance", 0)
    services = int(total("services"))
    sf = [f for p in farm.printers for f in p.service_fouling]
    blockades = int(total("errors:Extruder blocked"))
    other = int(total("errors") - total("errors:Extruder blocked"))
    grams_lost = total("grams_lost")
    cost_downtime = downtime / 60.0 * cfg.cost_downtime_per_hour
    cost_material = grams_lost / 1000.0 * cfg.cost_material_per_kg
    cost_service = services * cfg.cost_service
    return {
        "days": round(minutes / 1440.0, 1),
        "jobs_completed": int(total("jobs_completed")),
        "jobs_failed": int(total("jobs_failed")),
        "blockades": blockades,
        "other_errors": other,
        "services": services,
        "services_aborting_print": int(total("services_aborting_print")),
        "mean_fouling_at_service": round(sum(sf) / len(sf), 3) if sf else None,
        "downtime_hours": round(downtime / 60.0, 1),
        "availability": round(1.0 - downtime / (minutes * n), 4),
        "printing_share": round(state_total.get("printing", 0) / (minutes * n), 4),
        "grams_lost": int(grams_lost),
        "wasted_print_hours": round(total("wasted_print_minutes") / 60.0, 1),
        "cost_downtime": round(cost_downtime, 1),
        "cost_material": round(cost_material, 1),
        "cost_service": round(cost_service, 1),
        "cost_total": round(cost_downtime + cost_material + cost_service, 1),
    }
