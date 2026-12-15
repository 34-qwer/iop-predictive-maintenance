"""Testtraining OHNE MLflow-Registrierung: trainiert die logistische Regression auf einem Datenordner
und speichert sie nur lokal. Der Alias 'production' wird NICHT verändert.

Aufruf:
    .\\.venv\\Scripts\\python.exe train_test.py data\\train_slope_seed201 models_slope
"""
import sys
from pathlib import Path

import joblib
from sklearn.metrics import average_precision_score, roc_auc_score

from dataset import build
from features import FEATURES
from train import models, temporal_split

if len(sys.argv) != 3:
    sys.exit("Aufruf: python train_test.py <datenordner> <modellordner>")

folder, out = sys.argv[1], sys.argv[2]
HORIZON = 2880  # 48 Stunden, wie das produktive Modell

df = build(folder, horizon_min=HORIZON)
tr, va, te, c1, c2 = temporal_split(df)
m = models()["logistic"]
m.fit(tr[FEATURES], tr["y"])

p_va = m.predict_proba(va[FEATURES])[:, 1]
p_te = m.predict_proba(te[FEATURES])[:, 1]
print(f"Trainingsdaten: {folder}, Horizont {HORIZON} min, Positivanteil Test {te['y'].mean():.3f}")
print(f"val PR-AUC {average_precision_score(va['y'], p_va):.3f} | "
      f"test ROC-AUC {roc_auc_score(te['y'], p_te):.3f} | "
      f"test PR-AUC {average_precision_score(te['y'], p_te):.3f}")

Path(out).mkdir(exist_ok=True)
joblib.dump(m, Path(out) / f"h{HORIZON}_logistic.joblib")
print(f"gespeichert -> {out}\\h{HORIZON}_logistic.joblib (nicht in MLflow registriert)")
