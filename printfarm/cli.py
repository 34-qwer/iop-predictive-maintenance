"""Command line interface: serve | generate | evaluate."""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time

from .config import FarmConfig
from .kpi import summarize
from .policies import make_policy
from .runner import evaluate, run
from .sinks import CsvSink


def _parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds.extend(range(int(a), int(b) + 1))
        elif part:
            seeds.append(int(part))
    return seeds


def _config(args) -> FarmConfig:
    cfg = FarmConfig.from_json(args.config) if args.config else FarmConfig()
    changes = {}
    if getattr(args, "seed", None) is not None:
        changes["seed"] = args.seed
    if getattr(args, "start", None):
        changes["start"] = args.start
    if getattr(args, "printers", None):
        changes["num_printers"] = args.printers
    return cfg.with_(**changes) if changes else cfg


def cmd_generate(args) -> None:
    cfg = _config(args)
    if args.jobs:
        cfg = cfg.with_(total_jobs=args.jobs)
    if not args.jobs and not args.days:
        sys.exit("generate: give --jobs and/or --days")
    sink = CsvSink(args.out, cfg.num_printers, truth=args.truth)
    t0 = time.time()
    farm = run(cfg, None, days=args.days, sink=sink, progress=True)
    sink.close()
    print(f"done in {time.time() - t0:.0f} s -> {os.path.abspath(args.out)}")
    for k, v in summarize(farm).items():
        print(f"  {k:26s} {v}")


def cmd_evaluate(args) -> None:
    cfg = _config(args)
    rows = []
    for spec in args.policy:
        rows += evaluate(cfg, lambda s=spec: make_policy(s), _parse_seeds(args.seeds), args.days)
    cols = ["policy", "blockades", "other_errors", "services", "services_aborting_print",
            "mean_fouling_at_service", "downtime_hours", "availability", "jobs_failed",
            "grams_lost", "cost_total"]
    print(f"{'policy':16s} " + " ".join(f"{c[:14]:>14s}" for c in cols[1:]) + "   (mean over seeds)")
    for spec in dict.fromkeys(r["policy"] for r in rows):
        sel = [r for r in rows if r["policy"] == spec]
        cells = []
        for c in cols[1:]:
            vals = [r[c] for r in sel if r[c] is not None]
            cells.append(f"{sum(vals) / len(vals):14.2f}" if vals else f"{'-':>14s}")
        print(f"{spec:16s} " + " ".join(cells))
    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
            w.writeheader()
            w.writerows(rows)
        print(f"per-seed results -> {args.out}")


def cmd_serve(args) -> None:
    import asyncio
    import logging

    from .opcua_server import serve

    logging.basicConfig(level=logging.WARNING)
    cfg = _config(args)
    try:
        asyncio.run(
            serve(cfg, args.endpoint, args.speed, args.data_dir, args.truth, args.expose_truth)
        )
    except KeyboardInterrupt:
        pass


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="printfarm", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--config", help="JSON file overriding FarmConfig defaults")
        p.add_argument("--seed", type=int, default=None)
        p.add_argument("--start", help='simulated start time "YYYY-MM-DD HH:MM:SS"')
        p.add_argument("--printers", type=int, default=None)

    g = sub.add_parser("generate", help="headless run without maintenance -> CSV data set")
    common(g)
    g.add_argument("--jobs", type=int, help="run until this many jobs are completed")
    g.add_argument("--days", type=float, help="or: run for this many simulated days")
    g.add_argument("--out", default="data")
    g.add_argument("--truth", action="store_true", help="also write the hidden state per minute")
    g.set_defaults(func=cmd_generate)

    e = sub.add_parser("evaluate", help="compare maintenance policies on identical scenarios")
    common(e)
    e.add_argument("--policy", nargs="+", default=["none", "periodic:14", "periodic:7"])
    e.add_argument("--seeds", default="1-5")
    e.add_argument("--days", type=float, default=120)
    e.add_argument("--out", help="CSV file for the per-seed results")
    e.set_defaults(func=cmd_evaluate)

    s = sub.add_parser("serve", help="OPC UA server with live simulation")
    common(s)
    s.add_argument("--endpoint", default="opc.tcp://0.0.0.0:4840/printfarm")
    s.add_argument("--speed", type=float, default=60.0, help="simulated minutes per wall second")
    s.add_argument("--data-dir", default="data", help="CSV logs ('' disables logging)")
    s.add_argument("--truth", action="store_true", help="write hidden state per minute to CSV")
    s.add_argument("--expose-truth", action="store_true", help="publish hidden state as OPC UA nodes (debug)")
    s.set_defaults(func=cmd_serve)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
