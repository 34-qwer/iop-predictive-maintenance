"""Check: the NumPy scorer gives the same probabilities as sklearn's predict_proba."""
import joblib, numpy as np, pandas as pd
from dataset import build
from features import FEATURES
from assistant import FastLogistic
from train import temporal_split
for h in (360, 1440, 2880):
    m = joblib.load(f"models/h{h}_logistic.joblib")
    fs = FastLogistic(m)
    df = build("data/train_seed101", horizon_min=h)
    te = temporal_split(df)[2].head(2000)
    ref = m.predict_proba(te[FEATURES])[:, 1]
    mine = np.array([fs.score(r) for r in te[FEATURES].to_dict("records")])
    print(h, "max abs difference:", float(np.abs(ref - mine).max()))
