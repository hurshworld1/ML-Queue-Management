"""
Generate training data by running the queue simulator.

Each row is one person: what the line looked like when they joined it, and how
long they actually waited. Nothing in the target is calculated from the
features, so model scores reflect real predictive skill.
"""

import os
from collections import deque
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ml.feature_engineering import FeatureEngineer
from ml.simulator import QueueSimulator, SimCallbacks

DEFAULT_PATH = os.path.join(os.path.dirname(__file__), "data", "demo_queue_data.csv")

SETUPS = [  # counters, seconds per person, busyness
    ([1, 2], 38, 1.00),
    ([1], 45, 0.95),
    ([1], 65, 0.90),
    ([1, 2, 3], 50, 1.00),
]


def generate_demo_data(n_samples: int = 1500, output_path: str = None, seed: int = 42, **_) -> pd.DataFrame:
    output_path = output_path or DEFAULT_PATH
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    rows = []
    per_setup = n_samples // len(SETUPS) + 1
    for setup_id, (counters, service, busyness) in enumerate(SETUPS, start=1):
        rows.extend(_simulate(setup_id, counters, service, busyness, per_setup, seed + setup_id))

    df = pd.DataFrame(rows).sort_values("timestamp").head(n_samples).reset_index(drop=True)
    df.to_csv(output_path, index=False)
    print(f"  Generated {len(df)} simulated customers -> {output_path}")
    return df


def _simulate(queue_id, counters, service, busyness, wanted, seed):
    start = datetime(2026, 1, 5, 8, 0)
    engineer = FeatureEngineer(window_seconds=900)
    snapshots, rows, waits = {}, [], deque(maxlen=10)

    def arrived(person, now):
        when = start + timedelta(seconds=now)
        ahead = len(sim.waiting) - 1
        if ahead == 0 and len(sim.serving) < len(sim.open_counters):
            ahead = 0
        features = engineer.compute_features(ahead, len(sim.open_counters), now=now)
        features["time_of_day"] = when.hour + when.minute / 60
        features["day_of_week"] = when.weekday()
        snapshots[person.id] = (when, features)
        engineer.record_arrival(now)
        engineer.record_queue_length(len(sim.waiting), now)

    def started(person, now):
        when, features = snapshots.pop(person.id)
        engineer.record_wait_time(person.wait_seconds, now)
        engineer.record_queue_length(len(sim.waiting), now)
        waits.append(person.wait_seconds)
        rows.append({
            "timestamp": when.isoformat(), "queue_id": queue_id, "counter_id": person.counter,
            **{k: round(float(v), 3) for k, v in features.items()},
            "predicted_wait": round(features["queue_length"] * features["mean_service_time"]
                                    / max(1, features["active_counters"]), 1),
            "actual_wait": round(person.wait_seconds, 1),
        })

    def ended(person, now):
        engineer.record_departure(now)
        engineer.record_service_time(person.service_seconds, now)

    sim = QueueSimulator(
        name=f"setup {queue_id}", counters=counters, mean_service=service, busyness=busyness,
        start_time=0.0, seed=seed, time_of_day=lambda t: (t + 8 * 3600) % 86400,
        callbacks=SimCallbacks(arrived, started, ended),
    )
    day, rng = 0, np.random.default_rng(seed)
    while len(rows) < wanted and day < 60:
        # Counters open and close through the day
        for hour in range(12):
            staffed = len(counters) if rng.random() > 0.25 else max(1, len(counters) - 1)
            sim.set_open_counters(counters[:staffed])
            sim.run_until(day * 86400 + (hour + 1) * 3600)
        day += 1
        sim.run_until(day * 86400)
    return rows


if __name__ == "__main__":
    generate_demo_data()
