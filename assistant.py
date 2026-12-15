"""Phase 2 (headless): predictor agent + maintenance agent as one simulation Policy.

Run:  PYTHONPATH=<sim>:. python -m printfarm evaluate --policy assistant:Assistant --seeds 1-3 --days 120
Settings via environment variables (the policy interface only takes 'module:Class'):
  ASSIST_HORIZON   prediction horizon in minutes whose model is used (360, 1440, 2880)  [360]
  ASSIST_MODEL     model name: logistic | tree_depth4 | knn25                              [logistic]
  ASSIST_THRESHOLD risk threshold that triggers a service request                        [0.9]
  ASSIST_MODELS    directory with the joblib models                                        [models]
  ASSIST_LOG       CSV file for the decision log (one line per service request)            [none]

Architecture (what the code does each simulated minute):
  1. Predictor:   FeatureBuffer per printer (same code as training) -> features -> model.predict_proba -> risk
  2. Maintenance: during the shift, printers that are not printing and whose risk >= threshold are
                  requested, highest risk first. The simulation itself enforces the rules
                  (2 technicians, no printing printer without force, shift only) and answers with a code.
  3. Logging:     every request and its answer is written to the decision log.
"""
import csv
import os

import joblib
import numpy as np
import pandas as pd

from printfarm.model import ACCEPTED, ServiceRequest
from printfarm.policies import Policy

from features import FEATURES, FeatureBuffer


class FastLogistic:
    """The same maths as sklearn's StandardScaler + LogisticRegression, in NumPy (about 100x faster
    for one sample per call). Checked against predict_proba in check_fast.py."""

    def __init__(self, pipeline):
        scaler, clf = pipeline.steps[0][1], pipeline.steps[-1][1]
        self.mu, self.sd = scaler.mean_, scaler.scale_
        self.w, self.b = clf.coef_[0], clf.intercept_[0]

    def score(self, f):
        x = (np.array([f[k] for k in FEATURES]) - self.mu) / self.sd
        return float(1.0 / (1.0 + np.exp(-(x @ self.w + self.b))))


class Assistant(Policy):
    name = "assistant"

    def __init__(self):
        self.horizon = int(os.environ.get("ASSIST_HORIZON", 360))
        self.model_name = os.environ.get("ASSIST_MODEL", "logistic")
        self.threshold = float(os.environ.get("ASSIST_THRESHOLD", 0.9))
        models_dir = os.environ.get("ASSIST_MODELS", "models")
        model = joblib.load(os.path.join(models_dir, f"h{self.horizon}_{self.model_name}.joblib"))
        if self.model_name != "logistic":
            raise ValueError("this version only has the fast path for the logistic model")
        self.scorer = FastLogistic(model)
        self.name = f"assistant(h{self.horizon},{self.model_name},t{self.threshold:g})"
        self.buffers = {}
        self.risk = {}
        self.log_path = os.environ.get("ASSIST_LOG")
        self.log = None
        self.requests_made = 0

    def bind(self, farm):
        super().bind(farm)
        if self.log_path:
            self.log = open(self.log_path, "w", newline="", encoding="utf-8")
            self.writer = csv.writer(self.log, delimiter=";")
            self.writer.writerow(["sim_time", "printer", "risk", "answer"])

    def act(self, obs):
        # 1. predictor: update features and risk for every printer
        for p in obs.printers:
            buf = self.buffers.setdefault(p.id, FeatureBuffer())
            f = buf.update(p.state, p.total_power)
            if f is not None:
                self.risk[p.id] = self.scorer.score(f)  # new value while printing
            elif p.state in ("error", "maintenance"):
                self.risk[p.id] = None   # wear was reset: no valid estimate until a new window exists
            # otherwise keep the last known risk: a printer that is not printing still has its wear

        # 2. maintenance agent: only in shift, only printers that are not printing
        if not obs.in_shift:
            return []
        candidates = [
            (self.risk[p.id], p.id)
            for p in obs.printers
            if p.state in ("idle", "ready", "setup") and self.risk.get(p.id) is not None
            and self.risk[p.id] >= self.threshold
        ]
        candidates.sort(reverse=True)
        requests = [ServiceRequest(pid, False) for _, pid in candidates]
        self.requests_made += len(requests)
        return requests

    def on_result(self, request, result, now):
        if self.log is not None:
            self.writer.writerow([now, request.printer_id, round(self.risk.get(request.printer_id) or 0, 4), result])
            self.log.flush()
