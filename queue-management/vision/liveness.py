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

CHECK_EVERY = 0.35       # seconds between checks
LOOK_BACK = (0.35, 1.5)  # compare with a moment ago and with a little longer ago
NEEDED, WINDOW = 4, 12   # body-like movement in 4 of the last 12 comparisons


def inside_screen(bbox, screens, share=0.6) -> bool:
    x1, y1, x2, y2 = bbox
    area = max(1, (x2 - x1) * (y2 - y1))
    for sx1, sy1, sx2, sy2 in screens:
        w, h = min(x2, sx2) - max(x1, sx1), min(y2, sy2) - max(y1, sy1)
        if w > 0 and h > 0 and w * h / area >= share:
            return True
    return False


def _follow(before, after, mask, count):
    """Find points inside the mask and where each one went."""
    points = cv2.goodFeaturesToTrack(before, count, 0.01, 4, mask=mask)
    if points is None:
        return np.empty((0, 2), np.float32), np.empty((0, 2), np.float32)
    moved, ok, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, winSize=(17, 17), maxLevel=3)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(after, before, moved, None, winSize=(17, 17), maxLevel=3)
    # Keep only points that track back to where they started
    good = (ok.ravel() == 1) & (ok2.ravel() == 1) & (np.abs(points - back).reshape(-1, 2).max(1) < 0.7)
    return points.reshape(-1, 2)[good], moved.reshape(-1, 2)[good]


def moves_like_a_body(before, after, bbox) -> bool:
    """
    A photo is one flat sheet, so everything on it moves together, including the
    scenery printed around the person. Someone real either changes shape, or moves
    while the room right behind them stays where it is.
    """
    H, W = before.shape
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    if w < 12 or h < 24:
        return False
    # Look closely: cut the area out and enlarge small people
    rx1, ry1 = max(0, int(x1 - w * .45)), max(0, int(y1 - h * .15))
    rx2, ry2 = min(W, int(x2 + w * .45)), min(H, int(y2 + h * .15))
    zoom = min(3.0, max(1.0, 200.0 / h))
    cut = [cv2.resize(g[ry1:ry2, rx1:rx2], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LINEAR)
           for g in (before, after)]
    bx1, by1, bx2, by2 = [int(v * zoom) for v in (x1 - rx1, y1 - ry1, x2 - rx1, y2 - ry1)]
    bw, bh = bx2 - bx1, by2 - by1

    inside = np.zeros_like(cut[0])
    inside[max(0, by1 + int(bh * .06)):by2 - int(bh * .06), max(0, bx1 + int(bw * .15)):bx2 - int(bw * .15)] = 255
    a, b = _follow(*cut, inside, 120)
    if len(a) < 8:
        return False
    sheet, _ = cv2.findHomography(a, b, cv2.RANSAC, 1.5 * min(zoom, 1.5))
    if sheet is None:
        return False
    limit = 1.5 * min(zoom, 1.5)

    def off_sheet(p, q):
        return np.linalg.norm(cv2.perspectiveTransform(p[None], sheet)[0] - q, axis=1) > limit

    # 1. The person changes shape
    if len(a) >= 15 and off_sheet(a, b).mean() > 0.12:
        return True

    # 2. The person moves and what is around them does not come along
    around = np.full_like(cut[0], 255)
    around[max(0, by1 - 4):by2 + 4, max(0, bx1 - 4):bx2 + 4] = 0
    c, d = _follow(*cut, around, 80)
    if len(c) < 8 or np.median(np.linalg.norm(b - a, axis=1)) < 2.0 * zoom:
        return False
    still = np.linalg.norm(d - c, axis=1) < 0.8 * zoom
    return float((still & off_sheet(c, d)).mean()) > 0.6


class LivenessChecker:
    def __init__(self):
        self._evidence: Dict[str, deque] = {}
        self._real = set()
        self._past = deque()  # (time, picture, {person: box})

    def real_people(self, frame, tracks, screens, now: float):
        """Split tracks into (real people, pictures or not yet sure)."""
        ids = {t.track_id for t in tracks}
        self._real &= ids
        self._evidence = {k: v for k, v in self._evidence.items() if k in ids}
        if not self._past or now - self._past[-1][0] >= CHECK_EVERY:
            grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            for ago in LOOK_BACK:
                old = next((p for p in reversed(self._past) if now - p[0] >= ago * .95), None)
                if old is None or now - old[0] > ago + 1.5:
                    continue
                for t in tracks:
                    if t.track_id in self._real or t.track_id not in old[2]:
                        continue
                    seen = self._evidence.setdefault(t.track_id, deque(maxlen=WINDOW))
                    seen.append(moves_like_a_body(old[1], grey, old[2][t.track_id]))
                    if sum(seen) >= NEEDED:
                        self._real.add(t.track_id)
            self._past.append((now, grey, {t.track_id: tuple(int(v) for v in t.bbox) for t in tracks}))
            while now - self._past[0][0] > 3:
                self._past.popleft()
        real, rejected = [], []
        for t in tracks:
            shown = inside_screen(t.bbox, screens)
            if shown:
                self._real.discard(t.track_id)
                self._evidence.pop(t.track_id, None)
            (real if t.track_id in self._real and not shown else rejected).append(t)
        return real, rejected
