"""Phase-1-Metriken beim Schwellenwert 0,4 (PA: Precision, Recall, Treffer und Fehlalarme).

Für jeden Horizont (6 h, 24 h, 48 h) auf dem Testzeitraum:
Treffer (TP), verpasste Blockaden (FN), Fehlalarme (FP), Precision und Recall.

Aufruf (im Ordner C:\\Users\\siver\\iop_all):
    .\\.venv\\Scripts\\python.exe phase1_metrics.py
"""
import joblib
import numpy as np

from dataset import build
from features import FEATURES
from train import temporal_split

THRESHOLD = 0.4
HORIZONS = [360, 1440, 2880]
FOLDER = "data/train_seed101"

print(f"Schwelle {THRESHOLD}, Testzeitraum (letzte 20 %), Modell: logistische Regression")
print(f"{'Horizont':>9s} {'Positiv':>8s} {'TP':>6s} {'FN':>6s} {'FP':>6s} {'Precision':>10s} {'Recall':>8s}")

for h in HORIZONS:
    model = joblib.load(f"models/h{h}_logistic.joblib")
    df = build(FOLDER, horizon_min=h).dropna(subset=FEATURES)
    _, _, te, _, _ = temporal_split(df)
    risk = model.predict_proba(te[FEATURES])[:, 1]
    y = te["y"].to_numpy()
    warn = risk >= THRESHOLD

    tp = int(np.sum(warn & (y == 1)))
    fp = int(np.sum(warn & (y == 0)))
    fn = int(np.sum(~warn & (y == 1)))
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    print(f"{h // 60:>6d} h {y.mean():>8.3f} {tp:>6d} {fn:>6d} {fp:>6d} {precision:>10.3f} {recall:>8.3f}")
