"""Numbers and charts built from recorded history."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.models import Prediction, Queue, QueueObservation, WaitingEvent

RANGES = {"1h": 1, "24h": 24, "7d": 24 * 7, "30d": 24 * 30, "all": None}


def _utc_iso(value: datetime) -> str:
    return value.replace(tzinfo=None).isoformat() + "Z"


def _local_hour(value: datetime) -> int:
    return value.replace(tzinfo=timezone.utc).astimezone().hour


def real_observations(db: Session, queue: Queue, span: str = "all"):
    """Observations for a queue, ignoring sample rows dated before it existed."""
    query = db.query(QueueObservation).filter(QueueObservation.queue_id == queue.id)
    if queue.created_at:
        query = query.filter(QueueObservation.timestamp >= queue.created_at)
    hours = RANGES.get(span)
    if hours:
        query = query.filter(QueueObservation.timestamp >= datetime.now(timezone.utc).replace(tzinfo=None)
                             - timedelta(hours=hours))
    return query


def _thin(points: list, limit: int = 240) -> list:
    if len(points) <= limit:
        return points
    step = len(points) / limit
    return [points[int(i * step)] for i in range(limit - 1)] + [points[-1]]


def live_analytics(db: Session, queue: Queue, span: str) -> dict:
    rows = real_observations(db, queue, span).order_by(QueueObservation.timestamp).all()
    waits = db.query(func.count(WaitingEvent.id), func.avg(WaitingEvent.actual_wait)).filter(
        WaitingEvent.queue_id == queue.id, WaitingEvent.actual_wait.isnot(None))
    if queue.created_at:
        waits = waits.filter(WaitingEvent.queue_enter_time >= queue.created_at)
    if RANGES.get(span):
        waits = waits.filter(WaitingEvent.queue_enter_time >=
                             datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=RANGES[span]))
    count, avg_wait = waits.one()
    points = [{"timestamp": _utc_iso(o.timestamp), "queue_length": o.queue_length} for o in rows]
    by_hour = {}
    for o in rows:
        by_hour.setdefault(_local_hour(o.timestamp), []).append(o.queue_length)
    predictions = db.query(func.count(Prediction.id)).filter(Prediction.queue_id == queue.id).scalar()
    return _shape(queue.id, points, by_hour, count, avg_wait, predictions)


def simulated_analytics(manager, queue_id: int) -> dict:
    with manager.lock:
        points = [dict(p) for p in manager.get(queue_id).history]
        waits = [o["actual_seconds"] for o in manager.outcomes if o["queue_id"] == queue_id]
    by_hour = {}
    for p in points:
        when = datetime.fromisoformat(p["timestamp"].replace("Z", "+00:00"))
        by_hour.setdefault(when.astimezone().hour, []).append(p["queue_length"])
    return _shape(queue_id, points, by_hour, len(waits), sum(waits) / len(waits) if waits else None, len(points))


def _shape(queue_id, points, by_hour, waits, avg_wait, predictions) -> dict:
    lengths = [p["queue_length"] for p in points]
    hours = [{"hour": h, "average": round(sum(v) / len(v), 1), "samples": len(v)} for h, v in sorted(by_hour.items())]
    return {
        "queue_id": queue_id,
        "total_observations": len(points),
        "total_predictions": predictions,
        "average_queue_length": round(sum(lengths) / len(lengths), 1) if lengths else 0,
        "longest_line": max(lengths) if lengths else 0,
        "people_measured": waits,
        "average_wait_seconds": round(avg_wait, 1) if avg_wait is not None else None,
        "busiest_hour": max(hours, key=lambda h: h["average"])["hour"] if hours else None,
        "by_hour": hours,
        "history": _thin(points),
    }
