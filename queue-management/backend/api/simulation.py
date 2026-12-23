from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from backend import runtime
from backend.security import require_admin

router = APIRouter(prefix="/api/simulation", tags=["Simulation"])
admin = [Depends(require_admin)]


@router.get("")
def status():
    return runtime.simulation.status()


@router.post("/start", dependencies=admin)
def start(speed: float = Query(10, ge=1, le=60)):
    if runtime.camera.is_running:
        raise HTTPException(409, "Stop the camera before starting a simulation.")
    if not runtime.state_manager.states:
        raise HTTPException(409, "Add a queue first.")
    return runtime.simulation.start(speed)


@router.post("/stop", dependencies=admin)
def stop():
    return runtime.simulation.stop()


@router.post("/settings", dependencies=admin)
def settings(speed: Optional[float] = Query(None, ge=1, le=60), paused: Optional[bool] = None):
    return runtime.simulation.set_speed(speed, paused)
