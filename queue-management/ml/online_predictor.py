"""
Online ensemble that predicts how long a new person will wait.

Four predictors look at the line at the moment someone joins it:

1. Queue formula    people ahead x seconds per person / open counters
2. Linear model     recursive least squares, corrects the formula's habits
3. Random forest    refitted on a rolling window, catches non-linear patterns
4. Recent pace      weighted moving average of seconds waited per person ahead

When that person finally reaches a counter their real wait is known. Every
predictor is scored on what it said at the time, the ensemble shifts weight
towards the ones that have been right lately, and then all of them learn from it.

Scoring always happens before learning, so the reported errors are honest:
no predictor is ever tested on an answer it has already seen.
"""

import math
import threading
from collections import deque
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

import numpy as np

FEATURE_NAMES = [
    "queue_length",
    "arrival_rate",
    "departure_rate",
    "mean_service_time",
    "active_counters",
    "queue_growth_rate",
    "time_of_day",
    "day_of_week",
    "service_time_variability",
]

# Rough size of each feature. Dividing by these keeps the maths stable:
# without it, a 30-second service time drowns out a queue of 3 people.
FEATURE_SCALES = {
    "queue_length": 10.0,
    "arrival_rate": 5.0,
    "departure_rate": 5.0,
    "mean_service_time": 60.0,
    "active_counters": 3.0,
    "queue_growth_rate": 5.0,
    "time_of_day": 24.0,
    "day_of_week": 7.0,
    "service_time_variability": 30.0,
}

WAIT_SCALE = 60.0
MAX_WAIT = 3600.0


@dataclass
class Observation:
    """What the line looked like when someone joined, and how long they then waited."""
    features: Dict[str, float]
    actual_wait: float
    timestamp: float


def formula_wait(features: Dict[str, float]) -> float:
    """Classic queueing estimate in seconds. No learning involved."""
    counters = max(1.0, features.get("active_counters", 1.0))
    return max(0.0, features.get("queue_length", 0.0)) * features.get("mean_service_time", 30.0) / counters


def _vector(features: Dict[str, float]) -> np.ndarray:
    scaled = [features.get(n, 0.0) / FEATURE_SCALES[n] for n in FEATURE_NAMES]
    return np.array([formula_wait(features) / WAIT_SCALE, *scaled, 1.0])


class OnlineLinearRegressor:
    """
    Linear regression updated one person at a time (recursive least squares).

    Starts out agreeing exactly with the queue formula and only moves away from
    it as real waits show that it should.
    """

    def __init__(self, forgetting: float = 0.995):
        size = len(FEATURE_NAMES) + 2
        self.forgetting = forgetting
        self.weights = np.zeros(size)
        self.weights[0] = 1.0
        self._P = np.eye(size) * 0.5
        self._n_updates = 0

    def predict(self, features: Dict[str, float]) -> float:
        value = float(self.weights @ _vector(features)) * WAIT_SCALE
        return min(MAX_WAIT, max(0.0, value))

    def update(self, features: Dict[str, float], actual: float):
        x = _vector(features)
        error = actual / WAIT_SCALE - float(self.weights @ x)
        Px = self._P @ x
        gain = Px / (self.forgetting + float(x @ Px))
        self.weights += gain * error
        self._P = (self._P - np.outer(gain, Px)) / self.forgetting
        # Stop uncertainty growing without limit on features that never vary
        self._P = (self._P + self._P.T) / 2
        trace = float(np.trace(self._P))
        if trace > 50.0:
            self._P *= 50.0 / trace
        self._n_updates += 1

    @property
    def weight_dict(self) -> Dict[str, float]:
        names = ["queue_formula", *FEATURE_NAMES, "bias"]
        return {n: round(float(w), 4) for n, w in zip(names, self.weights)}


class OnlineRandomForest:
    """Random forest kept fresh by refitting on the most recent waits."""

    def __init__(self, n_trees: int = 30, refit_every: int = 25, min_samples: int = 40, window: int = 500):
        self.n_trees = n_trees
        self.refit_every = refit_every
        self.min_samples = min_samples
        self._X: deque = deque(maxlen=window)
        self._y: deque = deque(maxlen=window)
        self._model = None
        self._since_fit = 0
        self._n_updates = 0

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    def predict(self, features: Dict[str, float]) -> float:
        # Until there is enough data to split on, defer to the formula
        if self._model is None:
            return formula_wait(features)
        return max(0.0, float(self._model.predict(_vector(features)[None, :])[0]) * WAIT_SCALE)

    def update(self, features: Dict[str, float], actual: float, allow_refit: bool = True):
        self._X.append(_vector(features))
        self._y.append(actual / WAIT_SCALE)
        self._since_fit += 1
        self._n_updates += 1
        due = self._model is None or self._since_fit >= self.refit_every
        if allow_refit and due and len(self._y) >= self.min_samples:
            self.refit()

    def refit(self):
        from sklearn.ensemble import RandomForestRegressor

        if len(self._y) < self.min_samples:
            return
        model = RandomForestRegressor(
            n_estimators=self.n_trees, min_samples_leaf=4, max_features=0.7, random_state=42,
        )
        model.fit(np.array(self._X), np.array(self._y))
        self._model = model
        self._since_fit = 0


class WeightedMovingAverage:
    """Average seconds waited per person ahead, with recent people counting more."""

    def __init__(self, window: int = 30, decay: float = 0.92):
        self.decay = decay
        self._paces: deque = deque(maxlen=window)

    def predict(self, features: Dict[str, float]) -> float:
        ahead = max(0.0, features.get("queue_length", 0.0))
        counters = max(1.0, features.get("active_counters", 1.0))
        if not self._paces:
            return formula_wait(features)
        weights = [self.decay ** i for i in range(len(self._paces))][::-1]
        pace = sum(p * w for p, w in zip(self._paces, weights)) / sum(weights)
        return ahead * pace / counters

    def update(self, features: Dict[str, float], actual: float):
        ahead = features.get("queue_length", 0.0)
        if ahead >= 1:
            self._paces.append(actual * max(1.0, features.get("active_counters", 1.0)) / ahead)


class OnlineEnsemblePredictor:
    """Combines the four predictors, trusting whichever has been most accurate lately."""

    FEATURE_NAMES = FEATURE_NAMES
    MODELS = ["formula", "linear", "forest", "wma"]
    SCORE_WINDOW = 60

    def __init__(self):
        self._lock = threading.RLock()
        self.linear = OnlineLinearRegressor()
        self.forest = OnlineRandomForest()
        self.wma = WeightedMovingAverage()
        self._weights = {name: 1.0 / len(self.MODELS) for name in self.MODELS}
        self._errors = {name: deque(maxlen=self.SCORE_WINDOW) for name in self.MODELS}
        self._ensemble_errors: deque = deque(maxlen=self.SCORE_WINDOW)
        self._residuals: deque = deque(maxlen=150)
        self._in_range: deque = deque(maxlen=150)
        self._observations: deque = deque(maxlen=500)
        self._n_updates = 0

    # ── predicting ────────────────────────────────────────────

    def _all(self, features: Dict[str, float]) -> Dict[str, float]:
        return {
            "formula": formula_wait(features),
            "linear": self.linear.predict(features),
            "forest": self.forest.predict(features),
            "wma": self.wma.predict(features),
        }

    def predict_features(self, features: Dict[str, float]) -> Dict[str, float]:
        """Predict from a feature dict. All times are in seconds."""
        with self._lock:
            nobody_ahead = features.get("queue_length", 0) <= 0
            parts = self._all(features)
            predicted = 0.0 if nobody_ahead else sum(parts[m] * self._weights[m] for m in self.MODELS)
            low, high = (0.0, 0.0) if nobody_ahead else self._range(predicted)
            spread = float(np.std(list(parts.values()))) if not nobody_ahead else 0.0
            return {
                "predicted_wait": round(predicted, 1),
                "lower_bound": round(low, 1),
                "upper_bound": round(high, 1),
                "model_agreement": round(1.0 / (1.0 + spread / max(predicted, 30.0)), 3),
                "formula_pred": round(parts["formula"], 1),
                "linear_pred": round(parts["linear"], 1),
                "forest_pred": round(parts["forest"], 1),
                "wma_pred": round(parts["wma"], 1),
            }

    def predict(
        self,
        queue_length: int,
        arrival_rate: float = 0.0,
        departure_rate: float = 0.0,
        mean_service_time: float = 30.0,
        active_counters: int = 1,
        queue_growth_rate: float = 0.0,
        time_of_day: float = 12.0,
        day_of_week: int = 0,
        service_time_variability: float = 0.0,
    ) -> Dict[str, float]:
        """Predict the wait for someone joining right now."""
        return self.predict_features({
            "queue_length": float(queue_length),
            "arrival_rate": float(arrival_rate),
            "departure_rate": float(departure_rate),
            "mean_service_time": float(mean_service_time),
            "active_counters": float(active_counters),
            "queue_growth_rate": float(queue_growth_rate),
            "time_of_day": float(time_of_day),
            "day_of_week": float(day_of_week),
            "service_time_variability": float(service_time_variability),
        })

    def _range(self, predicted: float):
        """Range that about 8 in 10 recent waits would have fallen inside."""
        size = max(predicted, 30.0)
        if len(self._residuals) >= 20:
            low, high = (float(v) for v in np.quantile(np.array(self._residuals), [0.10, 0.90]))
        else:
            low, high = -0.35, 0.35
        return max(0.0, predicted + min(low, 0.0) * size), predicted + max(high, 0.0) * size

    # ── learning ──────────────────────────────────────────────

    def update(self, features: Dict[str, float], actual_wait: float, timestamp: float = 0.0,
               allow_refit: bool = True) -> Optional[Dict[str, float]]:
        """Score every predictor on a finished wait, then let them all learn from it."""
        if actual_wait < 0 or not math.isfinite(actual_wait):
            return None
        actual = min(float(actual_wait), MAX_WAIT)
        with self._lock:
            result = self.predict_features(features)
            parts = self._all(features)
            if features.get("queue_length", 0) > 0:
                for name in self.MODELS:
                    self._errors[name].append(abs(parts[name] - actual))
                predicted = result["predicted_wait"]
                self._ensemble_errors.append(abs(predicted - actual))
                self._in_range.append(result["lower_bound"] <= actual <= result["upper_bound"])
                self._residuals.append((actual - predicted) / max(predicted, 30.0))
                self.linear.update(features, actual)
                self.forest.update(features, actual, allow_refit)
                self.wma.update(features, actual)
                self._update_weights()
            self._observations.append(Observation(dict(features), actual, timestamp))
            self._n_updates += 1
            return result

    def _update_weights(self):
        """Weight each predictor by 1 / error squared over the last 60 waits."""
        scores = {}
        for name in self.MODELS:
            errors = self._errors[name]
            if len(errors) < 8:
                return
            scores[name] = 1.0 / max(self._mae(errors), 1.0) ** 2
        total = sum(scores.values())
        self._weights = {n: 0.02 + 0.92 * s / total for n, s in scores.items()}

    @staticmethod
    def _mae(errors) -> float:
        return sum(errors) / len(errors) if errors else 0.0

    # ── reporting and saving ──────────────────────────────────

    def get_metrics(self) -> Dict[str, float]:
        with self._lock:
            overall = self._mae(self._ensemble_errors)
            baseline = self._mae(self._errors["formula"])
            out = {f"{n}_weight": round(self._weights[n], 3) for n in self.MODELS}
            out.update({f"{n}_mae": round(self._mae(self._errors[n]), 2) for n in self.MODELS})
            out.update({
                "total_updates": self._n_updates,
                "overall_mae": round(overall, 2),
                "scored": len(self._ensemble_errors),
                "improvement_vs_formula": round(1 - overall / baseline, 3) if baseline > 0 else 0.0,
                "range_coverage": round(float(sum(self._in_range)) / len(self._in_range), 3) if self._in_range else None,
                "forest_ready": self.forest.is_ready,
                "observations_learned": len(self._observations),
            })
            return out

    def to_dict(self) -> dict:
        with self._lock:
            return {"observations": [asdict(o) for o in self._observations]}

    def load_dict(self, data: dict):
        """Rebuild what was learned by replaying saved waits."""
        for o in data.get("observations", []):
            self.update(o["features"], o["actual_wait"], o.get("timestamp", 0.0), allow_refit=False)
        self.forest.refit()
