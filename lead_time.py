"""Vorlaufzeit (Lead Time) des Modells beim Schwellenwert 0,4 auf dem Testzeitraum.

Für jede Blockade im Testzeitraum: die früheste Warnung (Risiko >= 0,4) desselben Druckers
und der Abstand bis zur Blockade in Stunden. Blockaden ohne Warnung zählen als verpasst.

Aufruf (im Ordner C:\\Users\\siver\\iop_all):
    .\\.venv\\Scripts\\python.exe lead_time.py
"""
import joblib
import numpy as np
import pandas as pd

from dataset import build
from features import FEATURES
from train import temporal_split

THRESHOLD = 0.4
HORIZON = 2880
FOLDER = "data/train_seed101"

model = joblib.load(f"models/h{HORIZON}_logistic.joblib")
df = build(FOLDER, horizon_min=HORIZON).dropna(subset=FEATURES)
_, _, te, _, _ = temporal_split(df)

te = te[np.isfinite(te["mtb_min"])].copy()
te["risk"] = model.predict_proba(te[FEATURES])[:, 1]
te["blockade_t"] = te["t"] + pd.to_timedelta(te["mtb_min"].round(), unit="m")

rows = []
for (printer, bt), grp in te.groupby(["printer", "blockade_t"]):
    warned = grp[grp["risk"] >= THRESHOLD]
    if warned.empty:
        rows.append((printer, bt, np.nan))
    else:
        first = warned["t"].min()
        rows.append((printer, bt, (bt - first).total_seconds() / 3600))

res = pd.DataFrame(rows, columns=["printer", "blockade", "lead_h"])
hit = res["lead_h"].notna()
print(f"Horizont {HORIZON // 60} h, Schwelle {THRESHOLD}, Testzeitraum")
print(f"Blockaden im Testzeitraum: {len(res)}")
print(f"gewarnt vor der Blockade:  {hit.sum()} ({hit.mean():.1%})")
print(f"verpasst:                  {(~hit).sum()}")
if hit.any():
    lh = res.loc[hit, "lead_h"]
    print(f"Vorlaufzeit Stunden: Median {lh.median():.1f}, 10 %-Quantil {lh.quantile(0.1):.1f}, "
          f"Minimum {lh.min():.1f}, Maximum {lh.max():.1f}")
