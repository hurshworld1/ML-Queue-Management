"""Shared objects: which state is on show, the camera, the simulation, saving and broadcasting."""
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Set

from fastapi import WebSocket

from backend import config
from backend.database.connection import SessionLocal
from backend.database.models import Anomaly, QueueObservation, ServiceEvent, WaitingEvent
from backend.services.camera_service import CameraStream
from backend.services.queue_service import state_manager, sync_from_database
from backend.services.simulation_service import SimulationService


def _utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)


def _save_camera_event(kind: str, data: dict):
    with SessionLocal() as db:
        if kind == "service":
            db.add(ServiceEvent(queue_id=data["queue_id"], person_temp_id=data["person"],
                                start_time=_utc(data["end"] - data["seconds"]), end_time=_utc(data["end"]),
                                service_time=round(data["seconds"], 1)))
        else:
            db.add(WaitingEvent(queue_id=data["queue_id"], person_temp_id=data["person"],
                                queue_enter_time=_utc(data["since"]),
                                service_start_time=_utc(data["since"] + data["seconds"]),
                                actual_wait=round(data["seconds"], 1)))
        db.commit()


simulation = SimulationService(state_manager)
camera = CameraStream(state_manager, _save_camera_event)
clients: Set[WebSocket] = set()


def active():
    """The state people see: simulated while a simulation runs, otherwise real."""
    return simulation.manager or state_manager


def resync():
    with SessionLocal() as db:
        sync_from_database(state_manager, db)
    simulation.sync()


def live_payload() -> dict:
    manager = active()
    return {"type": "live", "simulation": simulation.status(),
            "camera": {k: camera.stats[k] for k in ("status", "queue_id")}, "hosted": config.HOSTED,
            "queues": manager.snapshot(), "alerts": manager.visible_alerts()}


async def broadcast_loop():
    """Work the picture out once, then send the same message to everyone watching."""
    sent, quiet = None, 0
    while True:
        await asyncio.sleep(1.0 if config.HOSTED else 0.5)
        if not clients:
            continue
        key = (id(active()), active().changed, str(simulation.status()), camera.stats["status"],
               len(active().visible_alerts()))
        quiet += 1
        if key == sent and quiet < 10:
            continue
        sent, quiet = key, 0
        payload = await asyncio.to_thread(live_payload)
        for ws in list(clients):
            try:
                await asyncio.wait_for(ws.send_json(payload), timeout=2)
            except Exception:
                clients.discard(ws)


_saved_change = None


def _housekeeping(tick: int):
    global _saved_change
    manager = active()
    changes = manager.refresh_alerts()
    if manager is not state_manager:
        return
    camera_on = tick % 2 == 0 and camera.is_running and camera.stats["status"] == "running"
    # Leave the database alone when nothing happened, so free databases can sleep
    if changes["raised"] or changes["cleared"] or camera_on:
        _save_activity(manager, changes, camera_on)
    if tick % 12 == 0:
        manager.sample_history()
    if tick % (60 if config.HOSTED else 12) == 0 and manager.changed != _saved_change:
        with SessionLocal() as db:
            manager.save_learning(db)
        _saved_change = manager.changed
    if config.HOSTED and tick % 8640 == 1:
        _forget_old_history()


def _save_activity(manager, changes, camera_on):
    with SessionLocal() as db:
        for a in changes["raised"]:
            db.add(Anomaly(queue_id=a["queue_id"], type=a["type"], severity=a["severity"], evidence=a["evidence"]))
        for a in changes["cleared"]:
            db.query(Anomaly).filter(Anomaly.queue_id == a["queue_id"], Anomaly.type == a["type"],
                                     Anomaly.resolved.is_(False)).update({"resolved": True})
        if camera_on:
            s = manager.get(camera.stats["queue_id"])
            now = manager.clock()
            db.add(QueueObservation(queue_id=s.id, queue_length=s.length, active_counters=s.open_counters,
                                    arrival_rate=manager._per_minute(s.arrivals, now),
                                    departure_rate=manager._per_minute(s.departures, now)))
        db.commit()


def _forget_old_history():
    old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=config.KEEP_DAYS)
    with SessionLocal() as db:
        for column in (QueueObservation.timestamp, ServiceEvent.start_time, WaitingEvent.queue_enter_time,
                       Anomaly.timestamp):
            db.query(column.class_).filter(column < old).delete(synchronize_session=False)
        db.commit()


async def housekeeping_loop():
    tick = 0
    while True:
        await asyncio.sleep(5)
        tick += 1
        try:
            await asyncio.to_thread(_housekeeping, tick)
        except Exception as error:
            print(f"  Housekeeping problem: {error}")
