"""Build (features, label) samples from printer CSV logs. Label: a blockage follows within `horizon` minutes."""
from pathlib import Path

import numpy as np
import pandas as pd

from features import FEATURES, FeatureBuffer


def load_printer(folder, k):
    d = pd.read_csv(Path(folder) / f"Printer_{k}.csv", sep=";", decimal=",", low_memory=False)
    d["Timestamp"] = pd.to_datetime(d["Timestamp"])
    e = pd.read_csv(Path(folder) / f"Printer_{k}_error.csv", sep=";")
    e["Timestamp"] = pd.to_datetime(e["Timestamp"])
    blk = np.sort(e.loc[e["Error"] == "Extruder blocked", "Timestamp"].values)
    return d, blk


def build(folder, n_printers=6, horizon_min=360, step=10):
    """Returns DataFrame with columns printer, t (timestamp), E30, E120, slope, y, mtb_min.
    Only every `step`-th sample is kept (consecutive minutes are nearly identical)."""
    rows = []
    for k in range(n_printers):
        d, blk = load_printer(folder, k)
        buf = FeatureBuffer()
        ts = d["Timestamp"].values
        states = d["State"].values
        powers = d["Total_Power"].values
        for i in range(len(d)):
            f = buf.update(states[i], float(powers[i]))
            if f is None:
                continue
            mtb = np.inf
            j = np.searchsorted(blk, ts[i])
            if j < len(blk):
                mtb = (blk[j] - ts[i]) / np.timedelta64(1, "m")
            rows.append((k, ts[i], f["E30"], f["E120"], f["slope"], mtb))
    df = pd.DataFrame(rows, columns=["printer", "t", "E30", "E120", "slope", "mtb_min"])
    df["y"] = ((df["mtb_min"] > 0) & (df["mtb_min"] <= horizon_min)).astype(int)
    return df.iloc[::step].reset_index(drop=True)


if __name__ == "__main__":
    import sys
    df = build(sys.argv[1], horizon_min=int(sys.argv[2]) if len(sys.argv) > 2 else 360)
    print(df.shape, "positive share:", round(df["y"].mean(), 4))
    print(df.describe().T[["mean", "min", "max"]])
