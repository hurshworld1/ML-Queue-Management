"""
Connects this computer's webcam to a QueueVision website running somewhere else.

    python run.py connect --url https://your-app.onrender.com --key YOUR_CAMERA_KEY --queue-id 1

Detection happens here. Only numbers are sent: how many people are waiting and
how long they waited. Pictures never leave this computer.
"""
import argparse
import os
import queue
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.services.camera_service import CameraStream
from backend.services.queue_service import QueueStateManager, iso


def main():
    p = argparse.ArgumentParser(description="Send this webcam's people count to your website")
    p.add_argument("--url", required=True)
    p.add_argument("--key", default=os.environ.get("CAMERA_KEY", ""))
    p.add_argument("--queue-id", type=int, default=1)
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--no-window", action="store_true", help="do not show the camera picture")
    a = p.parse_args()
    base = a.url.rstrip("/")
    if not base.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        sys.exit("  The address must start with https:// so the camera key stays private.")

    web = requests.Session()
    web.headers["X-Camera-Key"] = a.key
    outbox = queue.Queue(maxsize=500)

    def event(kind, d):
        if kind == "service":
            item = ("service-events", {"queue_id": d["queue_id"], "person_temp_id": d["person"],
                                       "start_time": iso(d["end"] - d["seconds"]), "end_time": iso(d["end"]),
                                       "service_time": round(d["seconds"], 1)})
        else:
            item = ("waiting-events", {"queue_id": d["queue_id"], "person_temp_id": d["person"],
                                       "queue_enter_time": iso(d["since"]),
                                       "service_start_time": iso(d["since"] + d["seconds"]),
                                       "actual_wait": round(d["seconds"], 1), "features": d["features"]})
        if not outbox.full():
            outbox.put(item)

    print(f"  Connecting to {base}. A sleeping website can take a minute to wake up.")
    try:
        r = web.get(f"{base}/api/queues/{a.queue_id}/live", timeout=90)
        if r.status_code == 404:
            sys.exit(f"  There is no queue number {a.queue_id} on the website.")
        r.raise_for_status()
        live = r.json()
        if web.get(f"{base}/api/camera/check", timeout=30).status_code != 200:
            sys.exit("  The website did not accept the camera key. Copy it again from Admin > Camera.")
    except (requests.RequestException, ValueError) as error:
        sys.exit(f"  Could not reach the website: {error}")

    manager = QueueStateManager()
    manager.describe(a.queue_id, live["queue_name"], "", True, live["counters"])
    camera = CameraStream(manager, event)
    camera.start(a.queue_id, a.camera)
    print(f"  Watching {live['queue_name']}. Press Ctrl+C to stop.")
    shown, online, beat = None, True, 0
    try:
        while True:
            stats = camera.stats
            if stats["status"] in ("error", "stopped"):
                sys.exit(f"  {stats['message'] or 'The camera stopped.'}")
            if stats["status"] == "running" and time.time() - beat >= 1:
                beat = time.time()
                try:
                    count = manager.get(a.queue_id).length
                    r = web.post(f"{base}/api/events", timeout=10, json={"queue_id": a.queue_id, "queue_length": count})
                    if r.status_code in (401, 404):
                        sys.exit("  The website refused the count. Check the camera key and queue number.")
                    r.raise_for_status()
                    while not outbox.empty():
                        path, body = outbox.queue[0]
                        web.post(f"{base}/api/{path}", json=body, timeout=10).raise_for_status()
                        outbox.get()
                    if not online:
                        print("  Connected again.")
                    online = True
                    if count != shown:
                        shown = count
                        print(f"  {time.strftime('%H:%M:%S')}  {count} waiting")
                except requests.RequestException:
                    if online:
                        print("  The website is not answering. Still trying.")
                    online = False
            if not a.no_window and camera.frame:
                import cv2
                import numpy as np
                cv2.imshow("QueueVision camera (press Q to stop)",
                           cv2.imdecode(np.frombuffer(camera.frame, np.uint8), cv2.IMREAD_COLOR))
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        camera.stop()
        print("  Camera stopped.")


if __name__ == "__main__":
    main()
