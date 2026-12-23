import asyncio
import base64
import time
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend import config, runtime
from backend.database.connection import get_db
from backend.security import is_valid, require_admin
from backend.services.queue_service import get_queue

router = APIRouter(tags=["Camera"])
admin = [Depends(require_admin)]


class Zone(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    polygon: List[List[int]] = Field(min_length=3, max_length=12)
    zone_type: Literal["queue", "service"] = "queue"
    counter_id: Optional[int] = None


@router.get("/api/camera/status")
def status():
    return runtime.camera.stats


@router.post("/api/camera/start", dependencies=admin)
def start(queue_id: int = 1, camera: int = 0, db: Session = Depends(get_db)):
    if not get_queue(db, queue_id):
        raise HTTPException(404, "That queue does not exist.")
    if config.HOSTED:
        raise HTTPException(409, "A website cannot open your webcam. Connect it from your computer instead.")
    if runtime.simulation.running:
        raise HTTPException(409, "Stop the simulation before starting the camera.")
    return runtime.camera.start(queue_id=queue_id, camera_index=camera)


@router.post("/api/camera/stop", dependencies=admin)
def stop():
    return runtime.camera.stop()


@router.get("/api/camera/connection", dependencies=admin)
def connection():
    """What the camera program needs to connect. Admins only."""
    return {"hosted": config.HOSTED, "key": config.CAMERA_KEY}


@router.get("/api/camera/frame", dependencies=admin)
def frame():
    picture = runtime.camera.frame
    if picture is None:
        raise HTTPException(404, "There is no picture yet.")
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/api/camera/stream", dependencies=admin)
def stream():
    def pictures():
        while runtime.camera.is_running:
            picture = runtime.camera.frame
            if picture:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + picture + b"\r\n"
            time.sleep(0.1)
    return StreamingResponse(pictures(), media_type="multipart/x-mixed-replace; boundary=frame")


@router.get("/api/camera/zones", dependencies=admin)
def zones():
    return runtime.camera.zones.to_dict()


@router.put("/api/camera/zones", dependencies=admin)
def save_zones(data: List[Zone]):
    runtime.camera.save_zones([z.model_dump() for z in data])
    return runtime.camera.zones.to_dict()


@router.websocket("/ws/camera")
async def camera_socket(ws: WebSocket):
    """Live picture for admins. The token is the first message, so it never appears in a web address."""
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=5)
        token = first.get("token")
        if not is_valid(token):
            return await ws.close(code=4401)
        last = None
        while is_valid(token):
            stats, picture = runtime.camera.stats, runtime.camera.frame
            if picture is not None and picture is not last:
                stats["frame_b64"] = base64.b64encode(picture).decode()
                last = picture
            await ws.send_json(stats)
            await asyncio.sleep(0.12)
        await ws.close(code=4401)
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError, ValueError):
        pass
