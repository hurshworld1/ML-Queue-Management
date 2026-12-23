"""Spots trouble in a queue: service stalled, sudden crowds, unusually slow counters."""
import time
from collections import deque
from dataclasses import dataclass
from typing import Dict, List

import numpy as np


@dataclass
class AnomalyAlert:
    queue_id: int
    type: str
    severity: str
    evidence: str
    timestamp: float


class AnomalyDetector:
    def __init__(self, no_service_threshold: float = 240.0, queue_growth_threshold: int = 5,
                 slow_factor: float = 1.8, clock=time.time):
        self.no_service_threshold = no_service_threshold
        self.queue_growth_threshold = queue_growth_threshold
        self.slow_factor = slow_factor
        self.clock = clock
        self._lengths: Dict[int, deque] = {}
        self._service: Dict[int, deque] = {}
        self._last_served: Dict[int, float] = {}

    def record_queue_length(self, queue_id: int, length: int, timestamp: float = None):
        ts = self.clock() if timestamp is None else timestamp
        lengths = self._lengths.setdefault(queue_id, deque(maxlen=400))
        if length == 0 or not lengths:
            # The "nobody served" clock starts when people start waiting
            self._last_served[queue_id] = ts
        lengths.append((ts, length))

    def record_service_completion(self, queue_id: int, timestamp: float = None, seconds: float = None):
        self._last_served[queue_id] = self.clock() if timestamp is None else timestamp
        if seconds:
            self._service.setdefault(queue_id, deque(maxlen=100)).append(seconds)

    def forget(self, queue_id: int):
        for store in (self._lengths, self._service, self._last_served):
            store.pop(queue_id, None)

    def check_anomalies(self, queue_id: int, current_queue_length: int) -> List[AnomalyAlert]:
        now = self.clock()
        alerts = []

        def add(kind, severity, evidence):
            alerts.append(AnomalyAlert(queue_id, kind, severity, evidence, now))

        if current_queue_length > 0 and queue_id in self._last_served:
            idle = now - self._last_served[queue_id]
            if idle > self.no_service_threshold:
                severity = "high" if idle > self.no_service_threshold * 1.5 else "medium"
                add("no_service_completion", severity,
                    f"Nobody has been served for {int(idle // 60)} minutes and "
                    f"{current_queue_length} {'person is' if current_queue_length == 1 else 'people are'} waiting.")

        recent = [(t, n) for t, n in self._lengths.get(queue_id, ()) if t >= now - 120]
        if len(recent) >= 2:
            growth = recent[-1][1] - min(n for _, n in recent)
            if growth >= self.queue_growth_threshold:
                add("sudden_queue_growth", "medium",
                    f"The line grew by {growth} people in the last 2 minutes.")

        times = list(self._service.get(queue_id, ()))
        if len(times) >= 15:
            latest, usual = float(np.mean(times[-5:])), float(np.median(times[:-5]))
            if latest > usual * self.slow_factor:
                add("slow_service", "high",
                    f"The last 5 people took {latest:.0f} seconds each. The usual is {usual:.0f} seconds.")
        return alerts
