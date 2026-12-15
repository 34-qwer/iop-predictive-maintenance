"""Features for the extruder-blockage prediction.

ONE class computes the features, for training (replaying the CSV logs) and for the live agent
(replaying OPC UA observations). Same code path -> no training/serving skew.

Definitions (as in the lab, but over printing minutes only):
  E(t)   = energy used in minute t in Wh (difference of the cumulative Total_Power counter in kWh * 1000),
           defined only if minute t-1 and t are both 'printing'.
  E30    = mean of the last 30 energy values
  E120   = mean of the last 120 energy values
  slope  = E120 now minus E120 240 printing minutes ago
A window of 360 printing minutes is needed before the first valid sample.
The buffer is cleared at 'error' and 'maintenance' (a blockage or a service resets the hidden wear).
"""
from collections import deque

FEATURES = ["E30", "E120", "slope"]
WINDOW = 360


class FeatureBuffer:
    def __init__(self):
        self.prev_state = None
        self.prev_power = None
        self.e = deque(maxlen=WINDOW)

    def update(self, state, total_power_kwh):
        """Feed one minute. Returns the feature dict, or None if not printing / not enough history."""
        if state in ("error", "maintenance"):
            self.e.clear()
        elif self.prev_state == "printing" and state == "printing":
            self.e.append((total_power_kwh - self.prev_power) * 1000.0)
        self.prev_state = state
        self.prev_power = total_power_kwh
        if state != "printing" or len(self.e) < WINDOW:
            return None
        e = list(self.e)
        e120 = sum(e[-120:]) / 120
        return {
            "E30": sum(e[-30:]) / 30,
            "E120": e120,
            "slope": e120 - sum(e[-360:-240]) / 120,
        }
