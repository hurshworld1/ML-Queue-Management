"""
Everything the app knows about each line right now.

QueueStateManager holds the live state in memory. Changes come from one of three
places: a camera count, a person on the admin screen, or the simulator. In each
case it remembers what the line looked like when someone joined, so that when
they reach a counter the real wait can be used to teach the predictor.
"""
import json
import math
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Deque, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.database.models import (
    Anomaly, AppState, Counter, Prediction, Queue, QueueObservation, ServiceEvent, WaitingEvent, CameraConfig,
)
from backend.services.anomaly_service import AnomalyDetector
from ml.kalman_filter import AdaptiveKalmanFilter, ExponentialMovingAverage
from ml.online_predictor import OnlineEnsemblePredictor

DEFAULT_SERVICE_SECONDS = 45.0


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


class ServiceTimeTracker:
    """How long serving one person takes, with recent people counting more."""

    def __init__(self, half_life: float = 600.0):
        self._ema = ExponentialMovingAverage(half_life)
        self._recent: Deque[float] = deque(maxlen=50)

    def record(self, seconds: float, now: float):
        seconds = max(2.0, min(1200.0, seconds))
        self._recent.append(seconds)
        # A plain average is steadier than the EMA until there is some history
        if len(self._recent) <= 5:
            self._ema.reset()
            self._ema.update(sum(self._recent) / len(self._recent), now)
        else:
            self._ema.update(seconds, now)

    @property
    def samples(self) -> int:
        return len(self._recent)

    def average(self) -> float:
        return self._ema.value if self._ema.has_value else DEFAULT_SERVICE_SECONDS

    def variability(self) -> float:
        times = list(self._recent)[-20:]
        if len(times) < 3:
            return 10.0
        mean = sum(times) / len(times)
        return math.sqrt(sum((t - mean) ** 2 for t in times) / len(times))


@dataclass
class QueueState:
    id: int
    name: str = ""
    location: str = ""
    open: bool = True
    counters: List[dict] = field(default_factory=list)
    line: List[str] = field(default_factory=list)
    serving: Dict[int, str] = field(default_factory=dict)
    source: str = "manual"
    raw_count: int = 0
    updated: float = 0.0
    last_call: Optional[float] = None
    joined: Dict[str, tuple] = field(default_factory=dict)  # person -> (time, features)
    arrivals: Deque[float] = field(default_factory=lambda: deque(maxlen=400))
    departures: Deque[float] = field(default_factory=lambda: deque(maxlen=400))
    lengths: Deque[tuple] = field(default_factory=lambda: deque(maxlen=600))
    history: Deque[dict] = field(default_factory=lambda: deque(maxlen=900))
    service: ServiceTimeTracker = field(default_factory=ServiceTimeTracker)
    smoother: AdaptiveKalmanFilter = field(
        default_factory=lambda: AdaptiveKalmanFilter(process_noise=0.4, measurement_noise=0.6))

    @property
    def length(self) -> int:
        return len(self.line)

    @property
    def open_counters(self) -> int:
        # A queue nobody has set counters up for is treated as having one
        return sum(c["active"] for c in self.counters) if self.counters else 1


class QueueStateManager:
    def __init__(self, clock=time.time, predictor: OnlineEnsemblePredictor = None):
        self.clock = clock
        self.lock = threading.RLock()
        self.states: Dict[int, QueueState] = {}
        self.predictor = predictor or OnlineEnsemblePredictor()
        self.detector = AnomalyDetector(clock=clock)
        self.outcomes: Deque[dict] = deque(maxlen=400)
        self.alerts: Dict[tuple, dict] = {}
        self.changed = 0
        self._next_person = 0

    # ── setup ─────────────────────────────────────────────────

    def get(self, queue_id: int) -> QueueState:
        with self.lock:
            if queue_id not in self.states:
                self.states[queue_id] = QueueState(id=queue_id, name=f"Queue {queue_id}", updated=self.clock())
            return self.states[queue_id]

    def describe(self, queue_id: int, name: str, location: str, is_open: bool, counters: List[dict]):
        with self.lock:
            s = self.get(queue_id)
            s.name, s.location, s.open, s.counters = name, location or "", is_open, counters
            self.changed += 1

    def forget(self, queue_id: int):
        with self.lock:
            self.states.pop(queue_id, None)
            self.detector.forget(queue_id)
            for key in [k for k in self.alerts if k[0] == queue_id]:
                del self.alerts[key]
            self.changed += 1

    # ── people joining and leaving ────────────────────────────

    def _new_id(self) -> str:
        self._next_person += 1
        return f"g{self._next_person}"

    def join(self, queue_id: int, person: str = None, source: str = "manual") -> str:
        """Someone joins the back of the line."""
        with self.lock:
            s = self.get(queue_id)
            person = person or self._new_id()
            now = self.clock()
            s.joined[person] = (now, self.features(s, now))
            s.line.append(person)
            s.arrivals.append(now)
            s.source = source
            self._touch(s, now)
            return person

    def start_service(self, queue_id: int, person: str = None, counter: int = None) -> Optional[dict]:
        """Someone reaches a counter, so their real wait is now known."""
        with self.lock:
            s = self.get(queue_id)
            if person is None:
                if not s.line:
                    return None
                person = s.line[0]
            now = self.clock()
            if person in s.line:
                s.line.remove(person)
            if counter is not None:
                s.serving[counter] = person
            outcome = self._learn(s, person, now)
            self._touch(s, now)
            return outcome or {"person": person}

    def finish_service(self, queue_id: int, seconds: float = None, counter: int = None):
        with self.lock:
            s = self.get(queue_id)
            now = self.clock()
            if counter is not None:
                s.serving.pop(counter, None)
            s.departures.append(now)
            if seconds:
                s.service.record(seconds, now)
            self.detector.record_service_completion(queue_id, now, seconds)
            self._touch(s, now)

    def call_next(self, queue_id: int) -> Optional[dict]:
        """Staff call the next person. The gap between calls tells us the service time."""
        with self.lock:
            s = self.get(queue_id)
            if not s.line:
                return None
            now = self.clock()
            person = s.line[0]
            waited_since = s.joined.get(person, (now, None))[0]
            seconds = None
            # Only a real measurement if this person was already waiting at the last call
            if s.last_call and waited_since <= s.last_call:
                seconds = (now - s.last_call) * max(1, s.open_counters)
                if not 5 <= seconds <= 1200:
                    seconds = None
            s.last_call = now
            outcome = self.start_service(queue_id)
            self.finish_service(queue_id, seconds)
            return outcome

    def _learn(self, s: QueueState, person: str, now: float) -> Optional[dict]:
        entry = s.joined.pop(person, None)
        if not entry or entry[1] is None:
            return None
        joined_at, features = entry
        actual = now - joined_at
        result = self.predictor.update(features, actual, timestamp=now)
        if result is None:
            return None
        outcome = {
            "queue_id": s.id, "person": person, "time": iso(now),
            "people_ahead": int(features["queue_length"]),
            "predicted_seconds": result["predicted_wait"],
            "formula_seconds": result["formula_pred"],
            "actual_seconds": round(actual, 1),
        }
        self.outcomes.append(outcome)
        return outcome

    def abandon(self, queue_id: int, person: str):
        """Someone leaves without being served. Nothing to learn from that."""
        with self.lock:
            s = self.get(queue_id)
            if person in s.line:
                s.line.remove(person)
            s.joined.pop(person, None)
            self._touch(s, self.clock())

    # ── counts ────────────────────────────────────────────────

    def set_count(self, queue_id: int, count: int, source: str = "manual"):
        """
        Make the line exactly this long. This is a correction, so the people
        added or removed are not used to measure waits.
        """
        with self.lock:
            s = self.get(queue_id)
            count = max(0, min(200, int(count)))
            self._resize(s, count)
            s.raw_count, s.source = count, source
            s.smoother.reset(count, self.clock())
            self._touch(s, self.clock())

    def observe_count(self, queue_id: int, raw: int, source: str = "camera"):
        """A reading from the camera, smoothed because detections flicker."""
        with self.lock:
            s = self.get(queue_id)
            now = self.clock()
            s.raw_count, s.source = raw, source
            smooth = s.smoother.update(raw, now)
            # Move only once the estimate is clearly closer to another whole number
            if abs(smooth - s.length) > 0.6:
                self._resize(s, max(0, round(smooth)))
            self._touch(s, now)

    def _resize(self, s: QueueState, count: int):
        while len(s.line) < count:
            s.line.append(self._new_id())
        while len(s.line) > count:
            s.joined.pop(s.line.pop(), None)

    def learn_wait(self, queue_id: int, features: dict, actual: float):
        """A wait measured elsewhere, by the camera."""
        with self.lock:
            s = self.get(queue_id)
            person = self._new_id()
            now = self.clock()
            s.joined[person] = (now - actual, features)
            return self._learn(s, person, now)

    def _touch(self, s: QueueState, now: float):
        s.updated = now
        s.lengths.append((now, s.length))
        self.detector.record_queue_length(s.id, s.length, now)
        self.changed += 1

    # ── reading ───────────────────────────────────────────────

    @staticmethod
    def _per_minute(events, now, window=300.0) -> float:
        return sum(1 for t in events if now - t < window) / (window / 60.0)

    @staticmethod
    def _growth(s: QueueState, now: float) -> float:
        """People per minute, over the last 3 minutes."""
        before = None
        for t, n in reversed(s.lengths):
            before = n
            if t < now - 180:
                break
        return 0.0 if before is None else (s.length - before) / 3.0

    def features(self, s: QueueState, now: float) -> Dict[str, float]:
        when = datetime.fromtimestamp(now)
        return {
            "queue_length": float(s.length),
            "arrival_rate": self._per_minute(s.arrivals, now),
            "departure_rate": self._per_minute(s.departures, now),
            "mean_service_time": s.service.average(),
            "active_counters": float(max(1, s.open_counters)),
            "queue_growth_rate": self._growth(s, now),
            "time_of_day": when.hour + when.minute / 60.0,
            "day_of_week": float(when.weekday()),
            "service_time_variability": s.service.variability(),
        }

    def get_live_status(self, queue_id: int, db: Session = None) -> dict:
        with self.lock:
            s = self.get(queue_id)
            now = self.clock()
            features = self.features(s, now)
            is_open = s.open and s.open_counters > 0
            p = self.predictor.predict_features(features)
            growth = features["queue_growth_rate"]
            minutes = lambda sec: round(sec / 60, 1) if is_open else None
            return {
                "queue_id": s.id,
                "queue_name": s.name,
                "location": s.location,
                "is_open": is_open,
                "queue_length": s.length,
                "raw_queue_length": s.raw_count if s.source == "camera" else s.length,
                "line": s.line[:60],
                "serving": [{"counter_id": c, "person": who} for c, who in s.serving.items()],
                "counters": s.counters,
                "estimated_wait_minutes": minutes(p["predicted_wait"]),
                "lower_bound_minutes": minutes(p["lower_bound"]),
                "upper_bound_minutes": minutes(p["upper_bound"]),
                "avg_service_time": round(s.service.average(), 1),
                "service_time_known": s.service.samples >= 3,
                "trend": "growing" if growth >= 0.33 else "shrinking" if growth <= -0.33 else "stable",
                "status": ("low" if s.length <= 3 else "moderate" if s.length <= 7 else "high")
                          if is_open else "closed",
                "last_updated": iso(s.updated),
                "active_counters": s.open_counters,
                "arrival_rate": round(features["arrival_rate"], 2),
                "departure_rate": round(features["departure_rate"], 2),
                "service_time_variability": round(features["service_time_variability"], 1),
                "model_agreement": p["model_agreement"],
                "source": s.source,
                "methods": {m: minutes(p[f"{m}_pred"]) for m in self.predictor.MODELS},
                "camera_offline": s.source == "camera" and now - s.updated > 30,
            }

    def snapshot(self) -> List[dict]:
        with self.lock:
            return [self.get_live_status(qid) for qid in sorted(self.states)]

    def sample_history(self):
        """Remember one point per queue for the charts."""
        with self.lock:
            now = self.clock()
            for s in self.states.values():
                f = self.features(s, now)
                s.history.append({
                    "timestamp": iso(now), "queue_length": s.length,
                    "wait_minutes": round(self.predictor.predict_features(f)["predicted_wait"] / 60, 2),
                    "arrival_rate": round(f["arrival_rate"], 2),
                    "departure_rate": round(f["departure_rate"], 2),
                    "active_counters": s.open_counters,
                })

    # ── alerts ────────────────────────────────────────────────

    def refresh_alerts(self) -> Dict[str, list]:
        """Raise new alerts and clear finished ones. Returns what changed."""
        with self.lock:
            now, found = self.clock(), {}
            for s in self.states.values():
                if s.open and s.open_counters > 0:
                    for a in self.detector.check_anomalies(s.id, s.length):
                        found[(s.id, a.type)] = a
            raised, cleared = [], []
            for key, a in found.items():
                if key in self.alerts:
                    self.alerts[key].update(evidence=a.evidence, severity=a.severity)
                    continue
                self._next_person += 1
                self.alerts[key] = {
                    "id": self._next_person, "timestamp": iso(now), "queue_id": a.queue_id,
                    "queue_name": self.get(a.queue_id).name, "type": a.type,
                    "severity": a.severity, "evidence": a.evidence, "dismissed": False,
                }
                raised.append(self.alerts[key])
            for key in [k for k in self.alerts if k not in found]:
                cleared.append(self.alerts.pop(key))
            return {"raised": raised, "cleared": cleared}

    def visible_alerts(self, queue_id: int = None) -> List[dict]:
        with self.lock:
            items = [a for a in self.alerts.values()
                     if not a["dismissed"] and queue_id in (None, a["queue_id"])]
            return sorted(items, key=lambda a: (a["severity"] != "high", a["timestamp"]))

    def dismiss_alert(self, alert_id: int) -> bool:
        with self.lock:
            for a in self.alerts.values():
                if a["id"] == alert_id:
                    a["dismissed"] = True
                    return True
            return False

    # ── remembering between restarts ──────────────────────────

    def save_learning(self, db: Session):
        with self.lock:
            data = self.predictor.to_dict()
            data["service"] = {str(s.id): list(s.service._recent) for s in self.states.values()}
            data["counts"] = {str(s.id): s.length for s in self.states.values()}
            data["saved_at"] = self.clock()
        row = db.get(AppState, "learning") or AppState(key="learning")
        row.value = json.dumps(data)
        db.add(row)
        db.commit()

    def load_learning(self, db: Session):
        row = db.get(AppState, "learning")
        if row is None:
            return
        try:
            data = json.loads(row.value)
            self.predictor.load_dict(data)
            recent = self.clock() - data.get("saved_at", 0) < 1800
            for qid, state in self.states.items():
                for t in (t for t in data.get("service", {}).get(str(qid), []) if t >= 8):
                    state.service.record(t, self.clock())
                # After a quick restart, carry on with the same line
                if recent and data.get("counts", {}).get(str(qid)):
                    self.set_count(qid, data["counts"][str(qid)])
        except (ValueError, KeyError, TypeError) as error:
            print(f"  Could not load what the model learned before, starting fresh ({error}).")


# ─── Database operations ────────────────────────────────────

def create_queue(db: Session, name: str, location: str = "", status: str = "active") -> Queue:
    queue = Queue(name=name.strip(), location=(location or "").strip(), status=status)
    db.add(queue)
    db.commit()
    db.refresh(queue)
    return queue


def get_queue(db: Session, queue_id: int) -> Optional[Queue]:
    return db.query(Queue).filter(Queue.id == queue_id).first()


def list_queues(db: Session) -> List[Queue]:
    return db.query(Queue).order_by(Queue.id).all()


def delete_queue(db: Session, queue: Queue):
    """Delete a queue and everything recorded about it."""
    for model in (QueueObservation, ServiceEvent, WaitingEvent, Prediction, Anomaly, CameraConfig, Counter):
        db.query(model).filter(model.queue_id == queue.id).delete(synchronize_session=False)
    db.query(Queue).filter(Queue.id == queue.id).delete(synchronize_session=False)
    db.commit()


def create_counter(db: Session, queue_id: int, name: str, active: bool = True) -> Counter:
    counter = Counter(queue_id=queue_id, name=name.strip(), active=active)
    db.add(counter)
    db.commit()
    db.refresh(counter)
    return counter


def record_observation(db: Session, data: dict) -> QueueObservation:
    obs = QueueObservation(**data)
    db.add(obs)
    db.commit()
    db.refresh(obs)
    return obs


def record_prediction(db: Session, queue_id: int, predicted: float,
                      lower: float = None, upper: float = None) -> Prediction:
    pred = Prediction(queue_id=queue_id, predicted_wait=predicted, lower_bound=lower, upper_bound=upper)
    db.add(pred)
    db.commit()
    db.refresh(pred)
    return pred


def sync_from_database(manager: QueueStateManager, db: Session):
    """Load queue names and counters into the live state."""
    queues = list_queues(db)
    for q in queues:
        manager.describe(q.id, q.name, q.location, q.status != "closed",
                         [{"id": c.id, "name": c.name, "active": bool(c.active)}
                          for c in sorted(q.counters, key=lambda c: c.id)])
    for missing in set(manager.states) - {q.id for q in queues}:
        manager.forget(missing)


state_manager = QueueStateManager()
