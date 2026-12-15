"""Phase 1: train and compare models for several prediction horizons, with a TEMPORAL split (no shuffling).

Every training run is logged to MLflow (parameters, metrics, model). The chosen model is registered
in the MLflow model registry as 'blockage-predictor' and gets the alias 'production'.

    export MLFLOW_TRACKING_URI=http://localhost:5000
    python train.py data/train_seed101 --out models --register 2880

Split: first 60 % of the timeline = train, next 20 % = validation, last 20 % = test.
Metrics: ROC-AUC and average precision (PR-AUC). Accuracy is NOT used (rare positives).
"""
import argparse
import json
import os
from pathlib import Path

import joblib
import mlflow
import mlflow.sklearn
from mlflow.tracking import MlflowClient
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from dataset import build
from features import FEATURES

MODEL_NAME = "blockage-predictor"
EXPERIMENT = "blockage-prediction"


def models():
    return {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000)),
        "tree_depth4": DecisionTreeClassifier(max_depth=4, class_weight="balanced", min_samples_leaf=50, random_state=0),
        "knn25": make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=25)),
    }


def temporal_split(df):
    t = df["t"].sort_values().values
    c1, c2 = t[int(len(t) * 0.6)], t[int(len(t) * 0.8)]
    return df[df["t"] < c1], df[(df["t"] >= c1) & (df["t"] < c2)], df[df["t"] >= c2], c1, c2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder with the simulated training logs")
    ap.add_argument("--out", default="models", help="local folder for joblib copies and report.json")
    ap.add_argument("--horizons", default="360,1440,2880", help="minutes: 6 h, 24 h, 48 h")
    ap.add_argument("--register", type=int, default=2880,
                    help="horizon (minutes) of the logistic model that is registered as 'production'")
    ap.add_argument("--tracking-uri", default=os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000"))
    a = ap.parse_args()

    mlflow.set_tracking_uri(a.tracking_uri)
    mlflow.set_experiment(EXPERIMENT)
    client = MlflowClient()
    Path(a.out).mkdir(exist_ok=True)

    report, run_ids = {}, {}
    for h in [int(x) for x in a.horizons.split(",")]:
        df = build(a.folder, horizon_min=h)
        tr, va, te, c1, c2 = temporal_split(df)
        res = {}
        for name, m in models().items():
            with mlflow.start_run(run_name=f"h{h}_{name}") as run:
                mlflow.log_params({
                    "horizon_min": h,
                    "model": name,
                    "features": ",".join(FEATURES),
                    "data_folder": a.folder,
                    "split_train_end": str(c1),
                    "split_val_end": str(c2),
                    "n_train": len(tr),
                    "n_val": len(va),
                    "n_test": len(te),
                })
                m.fit(tr[FEATURES], tr["y"])
                p_va = m.predict_proba(va[FEATURES])[:, 1]
                p_te = m.predict_proba(te[FEATURES])[:, 1]
                metrics = {
                    "val_pr_auc": average_precision_score(va["y"], p_va),
                    "test_roc_auc": roc_auc_score(te["y"], p_te),
                    "test_pr_auc": average_precision_score(te["y"], p_te),
                    "test_positive_share": float(te["y"].mean()),
                }
                mlflow.log_metrics(metrics)
                mlflow.sklearn.log_model(m, artifact_path="model", serialization_format="cloudpickle")
                joblib.dump(m, Path(a.out) / f"h{h}_{name}.joblib")
                run_ids[(h, name)] = run.info.run_id
            res[name] = metrics
            print(f"h={h:5d} {name:12s} val PR-AUC {metrics['val_pr_auc']:.3f} | "
                  f"test ROC-AUC {metrics['test_roc_auc']:.3f} | test PR-AUC {metrics['test_pr_auc']:.3f}")
        best = max(res, key=lambda k: res[k]["val_pr_auc"])  # per horizon, selection on validation only
        report[str(h)] = {"best_by_validation": best, "models": res}

    # Register the model chosen by the cost-based tuning (not by PR-AUC across horizons, see WALKTHROUGH)
    rid = run_ids[(a.register, "logistic")]
    result = mlflow.register_model(f"runs:/{rid}/model", MODEL_NAME)
    client.set_registered_model_alias(MODEL_NAME, "production", result.version)
    print(f"registered '{MODEL_NAME}' version {result.version} (horizon {a.register} min, logistic) as alias 'production'")

    Path(a.out, "report.json").write_text(json.dumps(report, indent=2, default=float))


if __name__ == "__main__":
    main()
