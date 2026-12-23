"""
Discrete-event queue simulator.

People arrive at random, wait in one line, and are served by whichever counter
is free. Because the simulator knows exactly how long each person waited, it is
used for two things:

1. Training and evaluating the ML models on realistic data (ml/generate_demo_data.py)
2. Running the whole app without a camera (backend/services/simulation_service.py)
"""

import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional

# How busy each hour is, relative to what the counters can handle (1.0 = at capacity).
HOURLY_LOAD = {
    7: 0.45, 8: 0.62, 9: 0.72, 10: 0.70, 11: 0.88, 12: 1.12, 13: 1.10,
    14: 0.82, 15: 0.62, 16: 0.74, 17: 0.98, 18: 0.95, 19: 0.72, 20: 0.60,
}
DEFAULT_LOAD = 0.50


def load_at(seconds_of_day: float) -> float:
    """Demand at a time of day, blended smoothly between hours."""
    hour = (seconds_of_day / 3600.0) % 24
    lower = int(hour)
    mix = hour - lower
    a = HOURLY_LOAD.get(lower, DEFAULT_LOAD)
    b = HOURLY_LOAD.get((lower + 1) % 24, DEFAULT_LOAD)
    return a * (1 - mix) + b * mix


@dataclass
class SimPerson:
    id: str
    arrived_at: float
    service_seconds: float
    started_at: Optional[float] = None
    counter: Optional[int] = None

    @property
    def wait_seconds(self) -> float:
        return (self.started_at or self.arrived_at) - self.arrived_at


@dataclass
class SimCallbacks:
    """Hooks fired as things happen, each with (person, time)."""
    on_arrival: Callable = lambda person, now: None
    on_service_start: Callable = lambda person, now: None
    on_service_end: Callable = lambda person, now: None


class QueueSimulator:
    """One line of people served by one or more counters."""

    MAX_LINE = 18  # beyond this, new arrivals take one look and leave

    def __init__(
        self,
        name: str,
        counters: List[int],
        mean_service: float,
        start_time: float,
        busyness: float = 1.0,
        seed: int = 0,
        time_of_day: Callable[[float], float] = None,
        callbacks: SimCallbacks = None,
    ):
        self.name = name
        self.base_service = mean_service
        self.busyness = busyness
        self.rng = random.Random(seed)
        self.now = start_time
        self.callbacks = callbacks or SimCallbacks()
        self._time_of_day = time_of_day or (lambda t: t % 86400)

        self.open_counters: List[int] = list(counters)
        # Demand is sized for the normal number of counters, so closing one
        # makes the line grow, exactly as it would in real life.
        self._normal_counters = max(1, len(counters))

        self.waiting: Deque[SimPerson] = deque()
        self.serving: Dict[int, SimPerson] = {}
        self._ends: Dict[int, float] = {}
        self._pace = 1.0  # staff speed up and slow down through the day
        self._next_id = 0
        self._next_arrival = start_time + self._arrival_gap()

    # ── random draws ──────────────────────────────────────────

    def arrival_rate(self) -> float:
        """Expected arrivals per second right now."""
        capacity = self._normal_counters / self.base_service
        return max(1e-4, capacity * load_at(self._time_of_day(self.now)) * self.busyness)

    def _arrival_gap(self) -> float:
        return self.rng.expovariate(self.arrival_rate())

    def _service_draw(self) -> float:
        self._pace = min(1.35, max(0.75, self._pace + self.rng.gauss(0, 0.03)))
        sigma = 0.35
        mean = self.base_service * self._pace
        value = self.rng.lognormvariate(math.log(mean) - sigma ** 2 / 2, sigma)
        return max(5.0, value)

    # ── things that change the line ───────────────────────────

    def add_person(self) -> SimPerson:
        person = SimPerson(f"p{self._next_id}", self.now, self._service_draw())
        self._next_id += 1
        self.waiting.append(person)
        self.callbacks.on_arrival(person, self.now)
        self._fill_counters()
        return person

    def remove_person(self) -> bool:
        """The last person in line gives up and leaves."""
        if not self.waiting:
            return False
        self.waiting.pop()
        return True

    def set_open_counters(self, counters: List[int]):
        self.open_counters = list(counters)
        self._fill_counters()

    def _fill_counters(self):
        for counter in self.open_counters:
            if counter in self.serving or not self.waiting:
                continue
            person = self.waiting.popleft()
            person.started_at = self.now
            person.counter = counter
            self.serving[counter] = person
            self._ends[counter] = self.now + person.service_seconds
            self.callbacks.on_service_start(person, self.now)

    # ── clock ─────────────────────────────────────────────────

    def run_until(self, target: float):
        """Play every event up to `target`, in order."""
        while True:
            counter = min(self._ends, key=self._ends.get) if self._ends else None
            next_end = self._ends[counter] if counter is not None else math.inf
            upcoming = min(next_end, self._next_arrival)
            if upcoming > target:
                break
            self.now = upcoming
            if next_end <= self._next_arrival:
                person = self.serving.pop(counter)
                del self._ends[counter]
                self.callbacks.on_service_end(person, self.now)
                self._fill_counters()
            else:
                line = len(self.waiting)
                stays = line < self.MAX_LINE and self.rng.random() > (line / self.MAX_LINE) ** 3
                if stays:
                    self.add_person()
                self._next_arrival = self.now + self._arrival_gap()
        self.now = target
