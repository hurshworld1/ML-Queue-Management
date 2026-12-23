"""Where the stand-alone camera program (vision/camera_runner.py) sends what it sees."""
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.models import ServiceEvent, WaitingEvent
from backend.schemas.queue import PredictionCreate, QueueObservationCreate, ServiceEventCreate, WaitingEventCreate
from backend.security import require_admin_or_local
from backend.services.queue_service import get_queue, record_observation, record_prediction, state_manager

router = APIRouter(prefix="/api", tags=["Camera program"], dependencies=[Depends(require_admin_or_local)])


_last_saved = {}


def _check(db, queue_id):
    if not get_queue(db, queue_id):
        raise HTTPException(404, "That queue does not exist.")


@router.get("/camera/check")
def check_key():
    """Lets the camera program test its key."""
    return {"status": "ok"}


@router.post("/events")
def store_event(data: QueueObservationCreate, db: Session = Depends(get_db)):
    _check(db, data.queue_id)
    state_manager.observe_count(data.queue_id, data.queue_length)
    # Counts arrive every second. One point every 10 seconds is plenty for history.
    now, obs = time.monotonic(), None
    if now - _last_saved.get(data.queue_id, -99) >= 10:
        _last_saved[data.queue_id] = now
        obs = record_observation(db, data.model_dump())
    return {"status": "ok", "observation_id": obs.id if obs else None,
            "anomalies": len(state_manager.visible_alerts(data.queue_id))}


@router.post("/predictions")
def store_prediction(data: PredictionCreate, db: Session = Depends(get_db)):
    _check(db, data.queue_id)
    pred = record_prediction(db, data.queue_id, data.predicted_wait, data.lower_bound, data.upper_bound)
    return {"status": "ok", "prediction_id": pred.id}


@router.post("/service-events")
def store_service_event(data: ServiceEventCreate, db: Session = Depends(get_db)):
    _check(db, data.queue_id)
    event = ServiceEvent(**data.model_dump())
    db.add(event)
    db.commit()
    if data.service_time and data.service_time >= 8:  # quicker than that is someone walking past
        state_manager.finish_service(data.queue_id, data.service_time)
    return {"status": "ok", "event_id": event.id}


@router.post("/waiting-events")
def store_waiting_event(data: WaitingEventCreate, db: Session = Depends(get_db)):
    _check(db, data.queue_id)
    event = WaitingEvent(**data.model_dump(exclude={"features"}))
    db.add(event)
    db.commit()
    if data.features and data.actual_wait is not None:
        state_manager.learn_wait(data.queue_id, data.features.model_dump(), data.actual_wait)
    return {"status": "ok", "event_id": event.id}
