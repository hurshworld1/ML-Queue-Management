"""
Decides whether a detected "person" is really there, or is only a picture of one.

Two checks:
1. Screens. Someone whose box sits inside a phone, laptop, TV or book is ignored.
2. Movement. A photo or poster only ever moves as one flat piece, even when it is
   being waved around. A real body bends, sways and turns. Nobody is counted until
   they have been seen moving like a body.

Limit: with one ordinary webcam this cannot be perfect. A video on a very large
screen whose edges are outside the picture can still look real.
"""
from collections import deque
from typing import Dict

import cv2
import numpy as np

CHECK_EVERY = 0.35      # seconds between the two pictures being compared
NEEDED, WINDOW = 3, 10  # body-like movement in 3 of the last 10 checks


def inside_screen(bbox, screens, share=0.6) -> bool:
    x1, y1, x2, y2 = bbox
    area = max(1, (x2 - x1) * (y2 - y1))
    for sx1, sy1, sx2, sy2 in screens:
        w, h = min(x2, sx2) - max(x1, sx1), min(y2, sy2) - max(y1, sy1)
        if w > 0 and h > 0 and w * h / area >= share:
            return True
    return False


def moves_like_a_body(before, after, bbox) -> bool:
    """True when points on the person do not all move together as one flat sheet."""
    x1, y1, x2, y2 = bbox
    mx, my = int((x2 - x1) * 0.15), int((y2 - y1) * 0.08)
    x1, y1, x2, y2 = max(0, x1 + mx), max(0, y1 + my), x2 - mx, y2 - my
    if x2 - x1 < 16 or y2 - y1 < 24:
        return False
    mask = np.zeros_like(before)
    mask[y1:y2, x1:x2] = 255
    points = cv2.goodFeaturesToTrack(before, 120, 0.01, 5, mask=mask)
    if points is None or len(points) < 15:
        return False
    moved, ok, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, winSize=(21, 21), maxLevel=3)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(after, before, moved, None, winSize=(21, 21), maxLevel=3)
    # Keep only points that track back to where they started
    good = (ok.ravel() == 1) & (ok2.ravel() == 1) & (np.abs(points - back).reshape(-1, 2).max(1) < 0.7)
    a, b = points.reshape(-1, 2)[good], moved.reshape(-1, 2)[good]
    if len(a) < 15:
        return False
    sheet, _ = cv2.findHomography(a, b, cv2.RANSAC, 1.5)
    if sheet is None:
        return False
    error = np.linalg.norm(cv2.perspectiveTransform(a[None], sheet)[0] - b, axis=1)
    return float((error > 1.5).mean()) > 0.12


class LivenessChecker:
    def __init__(self):
        self._evidence: Dict[str, deque] = {}
        self._real = set()
        self._before = None
        self._time = 0.0

    def real_people(self, frame, tracks, screens, now: float):
        """Split tracks into (real people, pictures or not yet sure)."""
        ids = {t.track_id for t in tracks}
        self._real &= ids
        self._evidence = {k: v for k, v in self._evidence.items() if k in ids}
        if self._before is None or now - self._time >= CHECK_EVERY:
            grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if self._before is not None and now - self._time < 2:
                for t in tracks:
                    if t.track_id not in self._real:
                        seen = self._evidence.setdefault(t.track_id, deque(maxlen=WINDOW))
                        seen.append(moves_like_a_body(self._before, grey, t.bbox))
                        if sum(seen) >= NEEDED:
                            self._real.add(t.track_id)
            self._before, self._time = grey, now
        real, rejected = [], []
        for t in tracks:
            shown = inside_screen(t.bbox, screens)
            if shown:
                self._real.discard(t.track_id)
                self._evidence.pop(t.track_id, None)
            (real if t.track_id in self._real and not shown else rejected).append(t)
        return real, rejected
