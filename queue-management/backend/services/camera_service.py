"""
Webcam -> people count -> live queue.

One thread always holds the newest frame. A second runs detection and tracking
on whatever is newest, so a slow computer skips frames instead of falling behind.
Frames stay in memory: nothing from the camera is ever saved to disk.
"""
import os
import threading
import time
from collections import deque
from typing import Dict, List

from backend import config

MIN_VISIT = 4.0          # seconds. Shorter sightings are flicker or people walking past
MIN_SERVICE = 8.0        # nobody is really served faster than this
DETECTIONS_PER_SECOND = 8


class CameraStream:
    def __init__(self, manager, on_event=None):
        self.manager = manager
        self.on_event = on_event or (lambda kind, data: None)
        self._lock = threading.Lock()
        self._running = False
        self._threads: List[threading.Thread] = []
        self._latest = None
        self._frame = None
        self._queue_id = None
        self._people: Dict[str, dict] = {}
        self._last_departure = None
        self._stats = self._blank("stopped")
        self.zones = self._load_zones()

    @staticmethod
    def _blank(status: str) -> dict:
        return {"status": status, "message": "", "queue_id": None, "queue_count": 0, "total_count": 0,
                "being_served": 0, "ignored": 0, "fps": 0.0, "frames": 0, "avg_service_time": None,
                "departures_per_min": 0.0}

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    @property
    def frame(self):
        with self._lock:
            return self._frame

    def _set(self, **values):
        with self._lock:
            self._stats.update(values)

    # ── zones ─────────────────────────────────────────────────

    def _load_zones(self):
        from vision.roi import ROICreator
        roi = ROICreator()
        if os.path.exists(config.ZONES_PATH):
            try:
                roi.load(config.ZONES_PATH)
            except (ValueError, KeyError, OSError):
                print("  roi_config.json could not be read, so the whole picture is used.")
        return roi

    def save_zones(self, zones: List[dict]):
        from vision.roi import ROICreator
        roi = ROICreator()
        roi.from_dict(zones)
        roi.save(config.ZONES_PATH)
        self.zones = roi

    # ── control ───────────────────────────────────────────────

    def start(self, queue_id: int = 1, camera_index: int = 0) -> dict:
        if self._running:
            return {"status": "already_running", "queue_id": self._queue_id}
        self._running = True
        self._queue_id = queue_id
        self._people, self._last_departure = {}, None
        with self._lock:
            self._stats, self._frame, self._latest = self._blank("starting"), None, None
            self._stats["queue_id"] = queue_id
        self._threads = [threading.Thread(target=self._run, args=(camera_index,), daemon=True)]
        self._threads[0].start()
        return {"status": "started", "queue_id": queue_id, "camera": camera_index}

    def stop(self) -> dict:
        self._running = False
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=4)
        with self._lock:
            self._stats, self._frame = self._blank("stopped"), None
        return {"status": "stopped"}

    def _fail(self, message: str):
        self._running = False
        with self._lock:
            self._stats, self._frame = self._blank("error"), None
            self._stats["message"] = message

    # ── pipeline ──────────────────────────────────────────────

    def _run(self, camera_index: int):
        capture = None
        try:
            import cv2
            self._set(message="Opening the camera")
            # DirectShow opens webcams far faster than the Windows default
            backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
            capture = cv2.VideoCapture(camera_index, backend)
            if not capture.isOpened() and os.name == "nt":
                capture = cv2.VideoCapture(camera_index)
            if not capture.isOpened():
                return self._fail("The camera did not open. Close other apps that use it, "
                                  "such as Zoom or Teams, or choose the other camera.")
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            self._set(message="Loading the person detector")
            from vision.detector import PersonDetector
            from vision.liveness import LivenessChecker
            from vision.tracker_v2 import ByteTracker
            detector = PersonDetector(model_path=os.path.join(config.PROJECT_ROOT, "yolov8n.pt"))
            tracker = ByteTracker(max_age=DETECTIONS_PER_SECOND * 2, min_hits=2)

            grabber = threading.Thread(target=self._grab, args=(capture,), daemon=True)
            grabber.start()
            self._threads.append(grabber)
            self._process(cv2, detector, tracker, LivenessChecker())
        except ImportError as error:
            self._fail(f"A camera package is missing ({error.name}). Run: pip install -r requirements.txt")
        except Exception as error:
            import traceback
            traceback.print_exc()
            self._fail(f"The camera stopped: {error}")
        finally:
            was_error = self.stats["status"] == "error"
            self._running = False
            time.sleep(0.05)
            if capture is not None:
                capture.release()
            if not was_error:
                with self._lock:
                    self._stats, self._frame = self._blank("stopped"), None

    def _grab(self, capture):
        misses = 0
        while self._running:
            ok, frame = capture.read()
            if ok:
                misses = 0
                self._latest = frame
            else:
                misses += 1
                if misses > 50:
                    return self._fail("The camera stopped sending pictures. Check that it is still plugged in.")
                time.sleep(0.02)

    def _process(self, cv2, detector, tracker, liveness):
        times, done = deque(maxlen=20), None
        frames = 0
        while self._running:
            frame = self._latest
            if frame is None or frame is done:
                time.sleep(0.005)
                continue
            began, done = time.time(), frame
            tracks = tracker.update(detector.detect(frame))
            tracks, ignored = liveness.real_people(frame, tracks, detector.screens, began)
            waiting, serving = self._split(tracks)
            self.follow(waiting, serving, began)

            picture = self._draw(cv2, frame.copy(), waiting, serving, ignored)
            ok, jpeg = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 75])
            times.append(began)
            frames += 1
            fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 2 else 0.0
            state = self.manager.get(self._queue_id)
            with self._lock:
                if ok:
                    self._frame = jpeg.tobytes()
                self._stats.update(
                    status="running", message="", queue_count=len(waiting),
                    total_count=len(tracks), being_served=len(serving), ignored=len(ignored), fps=round(fps, 1), frames=frames,
                    avg_service_time=round(state.service.average(), 1) if state.service.samples else None,
                    departures_per_min=round(self.manager._per_minute(state.departures, time.time()), 1),
                )
            time.sleep(max(0.0, 1 / DETECTIONS_PER_SECOND - (time.time() - began)))

    def _split(self, tracks):
        """Sort people into waiting and being served, using the zones drawn on the picture."""
        if not self.zones.zones:
            return list(tracks), []
        waiting, serving = [], []
        for t in tracks:
            x1, _, x2, y2 = t.bbox
            # Feet decide which zone someone stands in, falling back to the middle of the body
            zone = self.zones.which_zone(((x1 + x2) // 2, y2 - 4)) or self.zones.which_zone(t.center)
            if zone is not None:
                (serving if zone.zone_type == "service" else waiting).append(t)
        return waiting, serving

    def follow(self, waiting, serving, now: float):
        """Turn who is visible into arrivals, waits and service times."""
        qid = self._queue_id
        waiting_ids, serving_ids = {t.track_id for t in waiting}, {t.track_id for t in serving}
        state = self.manager.get(qid)
        for pid in waiting_ids | serving_ids:
            if pid not in self._people:
                features = self.manager.features(state, now)
                self._people[pid] = {"since": now, "features": features, "served": None, "counted": False,
                                     "queued": pid in waiting_ids}
            person = self._people[pid]
            if not person["counted"] and now - person["since"] >= MIN_VISIT:
                person["counted"] = True
                state.arrivals.append(now)
            if pid in serving_ids and person["served"] is None:
                person["served"] = now
                if person["queued"]:
                    self._waited(qid, person, now - person["since"])

        gone = [pid for pid in self._people if pid not in waiting_ids | serving_ids]
        for pid in gone:
            person = self._people.pop(pid)
            visit = now - person["since"]
            if visit < MIN_VISIT:
                continue
            has_service_zone = any(z.zone_type == "service" for z in self.zones.zones)
            if person["served"] is not None:
                seconds = now - person["served"]
            elif has_service_zone:
                continue  # left the line without being served
            else:
                # With no service zone, work it out from the gap since the last person left
                seconds = visit
                if self._last_departure and person["since"] < self._last_departure:
                    seconds = min(visit, (now - self._last_departure) * max(1, state.open_counters))
                if seconds >= MIN_SERVICE:
                    self._waited(qid, person, max(0.0, visit - seconds))
            self._last_departure = now
            if seconds < MIN_SERVICE:
                continue
            self.manager.finish_service(qid, seconds)
            self.on_event("service", {"queue_id": qid, "person": pid, "seconds": seconds, "end": now})
        self.manager.observe_count(qid, len(waiting))

    def _waited(self, qid, person, seconds):
        self.manager.learn_wait(qid, person["features"], seconds)
        self.on_event("wait", {"queue_id": qid, "person": "camera", "seconds": seconds,
                               "since": person["since"], "features": person["features"]})

    def _draw(self, cv2, frame, waiting, serving, ignored):
        for people, colour in ((waiting, (200, 142, 14)), (serving, (76, 160, 30)), (ignored, (150, 150, 150))):
            for t in people:
                x1, y1, x2, y2 = t.bbox
                cv2.rectangle(frame, (x1, y1), (x2, y2), colour, 2, cv2.LINE_AA)
        return frame
