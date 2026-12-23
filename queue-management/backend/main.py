"""
ML Queue Management API.

backend/api/       the web addresses, grouped by subject
backend/services/  live queue state, camera, simulation, alerts, analytics
backend/runtime.py what is shared between them, plus live updates
"""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import config, runtime
from backend.api import auth, camera, ingest, model, queues, simulation
from backend.database.connection import SessionLocal, init_db
from backend.seed import ensure_database


@asynccontextmanager
async def lifespan(app):
    ensure_database() if config.HOSTED else init_db()
    runtime.resync()
    with SessionLocal() as db:
        runtime.state_manager.load_learning(db)
    if config.AUTO_SIMULATE and runtime.state_manager.states:
        await asyncio.to_thread(runtime.simulation.start)
    tasks = [asyncio.create_task(runtime.broadcast_loop()), asyncio.create_task(runtime.housekeeping_loop())]
    yield
    for task in tasks:
        task.cancel()
    runtime.simulation.stop()
    if runtime.camera.is_running:
        runtime.camera.stop()
    with SessionLocal() as db:
        runtime.state_manager.save_learning(db)


app = FastAPI(title="QueueVision API", version="3.1.0", lifespan=lifespan,
              docs_url=None if config.HOSTED else "/docs", redoc_url=None,
              openapi_url=None if config.HOSTED else "/openapi.json",
              description="Live queue counts and wait times that improve as people are served.")

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

@app.middleware("http")
async def safety_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    if config.HOSTED:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


for part in (auth, queues, ingest, camera, model, simulation):
    app.include_router(part.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    return {"status": "ok", "service": "ML Queue Management API", "version": app.version}


@app.websocket("/ws/live")
async def live_socket(ws: WebSocket):
    await ws.accept()
    if len(runtime.clients) >= config.MAX_VIEWERS:
        return await ws.close(code=1013)
    try:
        await ws.send_json(await asyncio.to_thread(runtime.live_payload))
        runtime.clients.add(ws)
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        runtime.clients.discard(ws)


# ── The website itself ────────────────────────────────────────

_dist = Path(config.FRONTEND_DIST).resolve()
if (_dist / "index.html").is_file():
    if (_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def website(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "There is nothing at this address.")
        target = (_dist / path).resolve()
        # Never serve anything outside the built website
        if target.is_relative_to(_dist) and target.is_file():
            return FileResponse(target)
        return FileResponse(_dist / "index.html", headers={"Cache-Control": "no-cache"})
