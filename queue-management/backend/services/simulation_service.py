"""
Runs the whole app without a camera, using simulated customers.

The simulation has its own state, its own predictor and its own clock. Nothing
it produces is written to the database, so real history stays real.
"""
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from backend.services.queue_service import QueueStateManager, iso
from ml.simulator import QueueSimulator, SimCallbacks

SERVICE_SECONDS = [40, 45, 60, 35, 50]
BUSYNESS = [1.0, 0.95, 0.9, 0.85, 1.0]
WARM_UP_HOURS = 4
LEARN_HOURS = 2


class SimulationService:
    def __init__(self, live: QueueStateManager):
        self.live = live
        self.manager: Optional[QueueStateManager] = None
        self.speed = 10.0
        self.paused = False
        self.now = 0.0
        self._sims = {}
        self._thread = None
        self._lock = threading.RLock()

    @property
    def running(self) -> bool:
        return self.manager is not None

    def status(self) -> dict:
        return {
            "running": self.running, "speed": self.speed, "paused": self.paused,
            "clock": iso(self.now) if self.running else None,
        }

    def start(self, speed: float = 10.0) -> dict:
        with self._lock:
            if self.running:
                return self.status()
            self.speed, self.paused = speed, False
            # The simulated day opens just before the lunch rush
            opening = datetime.now().replace(hour=11, minute=40, second=0, microsecond=0)
            self.now = (opening - timedelta(hours=WARM_UP_HOURS)).timestamp()
            manager = QueueStateManager(clock=lambda: self.now)
            self._sims = {}
            for i, s in enumerate(sorted(self.live.states.values(), key=lambda s: s.id)):
                self._add(manager, s, i)
            self._warm_up(manager, opening.timestamp())
            self.manager = manager
            self._thread = threading.Thread(target=self._loop, args=(manager,), daemon=True)
            self._thread.start()
            return self.status()

    def stop(self) -> dict:
        with self._lock:
            self.manager, self._sims = None, {}
        self.live.changed += 1
        return self.status()

    def _add(self, manager, s, i):
        counters = [dict(c) for c in s.counters] or [{"id": -s.id, "name": "Counter 1", "active": True}]
        manager.describe(s.id, s.name, s.location, s.open, counters)
        qid = s.id

        def at(t):
            self.now = t

        def arrived(p, t):
            at(t)
            manager.join(qid, p.id, source="simulation")

        def started(p, t):
            at(t)
            manager.start_service(qid, p.id, p.counter)

        def ended(p, t):
            at(t)
            manager.finish_service(qid, p.service_seconds, p.counter)

        self._sims[qid] = QueueSimulator(
            name=s.name, counters=self._open_ids(s.open, counters),
            mean_service=SERVICE_SECONDS[i % 5], busyness=BUSYNESS[i % 5],
            start_time=self.now, seed=100 + qid, callbacks=SimCallbacks(arrived, started, ended),
            time_of_day=lambda t: (datetime.fromtimestamp(t) -
                                   datetime.fromtimestamp(t).replace(hour=0, minute=0, second=0)).total_seconds(),
        )

    @staticmethod
    def _open_ids(is_open, counters):
        return [c["id"] for c in counters if c["active"]] if is_open else []

    def _warm_up(self, manager, until: float):
        """Play the morning quickly so charts and the predictor start with history."""
        learn_from = until - LEARN_HOURS * 3600
        real_update = manager.predictor.update
        manager.predictor.update = lambda *a, **k: None
        while self.now < until:
            if self.now >= learn_from:
                manager.predictor.update = lambda f, w, timestamp=0.0: real_update(f, w, timestamp, allow_refit=False)
            self._advance(manager, min(until, self.now + 60))
        manager.predictor.update = real_update
        manager.predictor.forest.refit()

    def _advance(self, manager, target: float):
        start = self.now
        for sim in self._sims.values():
            sim.run_until(target)
        self.now = target
        if int(start // 60) != int(target // 60):
            manager.sample_history()
        manager.changed += 1

    def _loop(self, manager):
        last = time.monotonic()
        while self.manager is manager:
            time.sleep(0.1)
            now = time.monotonic()
            elapsed, last = min(now - last, 1.0), now
            if self.paused:
                continue
            with self._lock, manager.lock:
                if self.manager is manager:
                    self._advance(manager, self.now + elapsed * self.speed)

    def set_speed(self, speed: float = None, paused: bool = None) -> dict:
        if speed is not None:
            self.speed = max(1.0, min(60.0, speed))
        if paused is not None:
            self.paused = paused
        return self.status()

    # ── acting on the simulated line ──────────────────────────

    def add_people(self, queue_id: int, count: int):
        with self._lock, self.manager.lock:
            for _ in range(count):
                self._sims[queue_id].add_person()

    def remove_people(self, queue_id: int, count: int):
        with self._lock, self.manager.lock:
            for _ in range(count):
                sim = self._sims[queue_id]
                if sim.waiting:
                    person = sim.waiting[-1]
                    sim.remove_person()
                    self.manager.abandon(queue_id, person.id)

    def sync(self):
        """Queues or counters were edited, so carry the change into the simulation."""
        if not self.running:
            return
        with self._lock, self.manager.lock:
            for qid in set(self._sims) - set(self.live.states):
                del self._sims[qid]
                self.manager.forget(qid)
            for i, s in enumerate(sorted(self.live.states.values(), key=lambda s: s.id)):
                if s.id not in self._sims:
                    self._add(self.manager, s, i)
                    continue
                counters = [dict(c) for c in s.counters] or [{"id": -s.id, "name": "Counter 1", "active": True}]
                self.manager.describe(s.id, s.name, s.location, s.open, counters)
                self._sims[s.id].set_open_counters(self._open_ids(s.open, counters))
