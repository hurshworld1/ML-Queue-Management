import csv
import io
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query as Param
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend import runtime
from backend.database.connection import get_db
from backend.database.models import Counter, QueueObservation
from backend.schemas.queue import (
    CounterCreate, CounterResponse, CounterUpdate, QueueCreate, QueueResponse, QueueUpdate,
)
from backend.security import require_admin
from backend.services import analytics_service as analytics
from backend.services.queue_service import (
    create_counter, create_queue, delete_queue, get_queue, list_queues, record_observation, state_manager,
)

router = APIRouter(prefix="/api", tags=["Queues"])
admin = [Depends(require_admin)]


def find(db: Session, queue_id: int):
    queue = get_queue(db, queue_id)
    if not queue:
        raise HTTPException(404, "That queue does not exist.")
    return queue


@router.get("/queues", response_model=List[QueueResponse])
def list_all(db: Session = Depends(get_db)):
    return list_queues(db)


@router.post("/queues", response_model=QueueResponse, dependencies=admin)
@router.post("/config/queue", response_model=QueueResponse, dependencies=admin, include_in_schema=False)
def create(data: QueueCreate, db: Session = Depends(get_db)):
    queue = create_queue(db, data.name, data.location, data.status)
    for i in range(data.counters):
        create_counter(db, queue.id, f"Counter {i + 1}")
    runtime.resync()
    return queue


@router.get("/queues/{queue_id}", response_model=QueueResponse)
def detail(queue_id: int, db: Session = Depends(get_db)):
    return find(db, queue_id)


@router.patch("/queues/{queue_id}", response_model=QueueResponse, dependencies=admin)
def update(queue_id: int, data: QueueUpdate, db: Session = Depends(get_db)):
    queue = find(db, queue_id)
    for key, value in data.model_dump(exclude_none=True).items():
        setattr(queue, key, value)
    db.commit()
    db.refresh(queue)
    runtime.resync()
    return queue


@router.delete("/queues/{queue_id}", dependencies=admin)
def remove(queue_id: int, db: Session = Depends(get_db)):
    queue = find(db, queue_id)
    if runtime.camera.is_running and runtime.camera.stats["queue_id"] == queue_id:
        raise HTTPException(409, "The camera is watching this queue. Stop the camera first.")
    delete_queue(db, queue)
    runtime.resync()
    return {"status": "ok"}


# ── counters ──────────────────────────────────────────────────

@router.post("/config/counter", response_model=CounterResponse, dependencies=admin)
def add_counter(data: CounterCreate, db: Session = Depends(get_db)):
    find(db, data.queue_id)
    counter = create_counter(db, data.queue_id, data.name, data.active)
    runtime.resync()
    return counter


@router.patch("/counters/{counter_id}", response_model=CounterResponse, dependencies=admin)
def update_counter(counter_id: int, data: CounterUpdate, db: Session = Depends(get_db)):
    counter = db.get(Counter, counter_id)
    if not counter:
        raise HTTPException(404, "That counter does not exist.")
    for key, value in data.model_dump(exclude_none=True).items():
        setattr(counter, key, value)
    db.commit()
    db.refresh(counter)
    runtime.resync()
    return counter


@router.delete("/counters/{counter_id}", dependencies=admin)
def remove_counter(counter_id: int, db: Session = Depends(get_db)):
    counter = db.get(Counter, counter_id)
    if not counter:
        raise HTTPException(404, "That counter does not exist.")
    from backend.database.models import QueueObservation as Obs, ServiceEvent
    for model in (Obs, ServiceEvent):
        db.query(model).filter(model.counter_id == counter_id).update({"counter_id": None})
    db.delete(counter)
    db.commit()
    runtime.resync()
    return {"status": "ok"}


# ── live line ─────────────────────────────────────────────────

@router.get("/live")
def live_all():
    return runtime.live_payload()


@router.get("/queues/{queue_id}/live")
def live(queue_id: int, db: Session = Depends(get_db)):
    find(db, queue_id)
    return runtime.active().get_live_status(queue_id)


def _done(db: Session, queue_id: int, **extra) -> dict:
    manager = runtime.active()
    length = manager.get(queue_id).length
    if manager is state_manager:
        state = manager.get(queue_id)
        now = manager.clock()
        record_observation(db, {
            "queue_id": queue_id, "queue_length": length, "active_counters": state.open_counters,
            "arrival_rate": round(manager._per_minute(state.arrivals, now), 2),
            "departure_rate": round(manager._per_minute(state.departures, now), 2),
        })
    return {"status": "ok", "queue_id": queue_id, "queue_length": length, **extra}


@router.post("/queues/{queue_id}/join", dependencies=admin)
def join(queue_id: int, db: Session = Depends(get_db)):
    """One person joins the back of the line."""
    find(db, queue_id)
    if runtime.simulation.running:
        runtime.simulation.add_people(queue_id, 1)
    else:
        state_manager.join(queue_id)
    return _done(db, queue_id)


@router.post("/queues/{queue_id}/call-next", dependencies=admin)
def call_next(queue_id: int, db: Session = Depends(get_db)):
    """The person at the front goes to a counter."""
    find(db, queue_id)
    if runtime.simulation.running:
        raise HTTPException(409, "In a simulation the counters call people by themselves.")
    outcome = state_manager.call_next(queue_id)
    if outcome is None:
        raise HTTPException(409, "Nobody is waiting in this queue.")
    if "actual_seconds" in outcome:
        from backend.database.models import WaitingEvent
        now = state_manager.clock()
        db.add(WaitingEvent(queue_id=queue_id, person_temp_id=outcome["person"],
                            queue_enter_time=runtime._utc(now - outcome["actual_seconds"]),
                            service_start_time=runtime._utc(now), actual_wait=outcome["actual_seconds"]))
        db.commit()
    return _done(db, queue_id, waited_seconds=outcome.get("actual_seconds"))


@router.post("/queues/{queue_id}/adjust", dependencies=admin)
def adjust(queue_id: int, delta: int = 0, db: Session = Depends(get_db)):
    """Correct the count up or down."""
    find(db, queue_id)
    if runtime.simulation.running:
        change = runtime.simulation.add_people if delta > 0 else runtime.simulation.remove_people
        change(queue_id, min(50, abs(delta)))
    else:
        state_manager.set_count(queue_id, state_manager.get(queue_id).length + delta)
    return _done(db, queue_id, delta=delta)


@router.post("/queues/{queue_id}/set-length", dependencies=admin)
def set_length(queue_id: int, length: int = Param(0, ge=0, le=200), db: Session = Depends(get_db)):
    """Correct the count to an exact number."""
    find(db, queue_id)
    current = runtime.active().get(queue_id).length
    return adjust(queue_id, length - current, db)


# ── history ───────────────────────────────────────────────────

Span = Literal["1h", "24h", "7d", "30d", "all"]


@router.get("/queues/{queue_id}/analytics")
def queue_analytics(queue_id: int, range: Span = "all", db: Session = Depends(get_db)):
    queue = find(db, queue_id)
    if runtime.simulation.running:
        return analytics.simulated_analytics(runtime.simulation.manager, queue_id)
    return analytics.live_analytics(db, queue, range)


@router.get("/queues/{queue_id}/history")
def history(queue_id: int, limit: int = Param(100, ge=1, le=2000), db: Session = Depends(get_db)):
    queue = find(db, queue_id)
    if runtime.simulation.running:
        return list(runtime.simulation.manager.get(queue_id).history)[-limit:][::-1]
    rows = analytics.real_observations(db, queue).order_by(QueueObservation.timestamp.desc()).limit(limit).all()
    return [{"timestamp": analytics._utc_iso(o.timestamp), "queue_length": o.queue_length,
             "arrival_rate": o.arrival_rate, "departure_rate": o.departure_rate} for o in rows]


@router.get("/queues/{queue_id}/export.csv", dependencies=admin)
def export(queue_id: int, range: Span = "all", db: Session = Depends(get_db)):
    queue = find(db, queue_id)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["time_utc", "people_waiting", "arrivals_per_min", "departures_per_min", "counters_open"])
    if runtime.simulation.running:
        rows = [(p["timestamp"], p["queue_length"], p["arrival_rate"], p["departure_rate"], p["active_counters"])
                for p in runtime.simulation.manager.get(queue_id).history]
    else:
        rows = [(analytics._utc_iso(o.timestamp), o.queue_length, o.arrival_rate, o.departure_rate, o.active_counters)
                for o in analytics.real_observations(db, queue, range).order_by(QueueObservation.timestamp)]
    writer.writerows(rows)
    name = f"queue-{queue_id}{'-simulated' if runtime.simulation.running else ''}.csv"
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ── alerts ────────────────────────────────────────────────────

@router.get("/alerts")
def alerts(queue_id: Optional[int] = None, limit: int = 50):
    return runtime.active().visible_alerts(queue_id)[:limit]


@router.post("/alerts/{alert_id}/dismiss", dependencies=admin)
def dismiss(alert_id: int):
    if not runtime.active().dismiss_alert(alert_id):
        raise HTTPException(404, "That alert has already cleared.")
    return {"status": "ok"}
