import pytest
import numpy as np
from unittest.mock import MagicMock, patch

from vision.detector import PersonDetector, Detection
from vision.tracker import PersonTracker, Track
from vision.roi import ROICreator, QueueZone
from vision.event_extractor import EventExtractor


class TestPersonDetector:
    def test_detection_dataclass(self):
        det = Detection(bbox=(10, 20, 100, 200), confidence=0.85, class_id=0, class_name="person")
        assert det.bbox == (10, 20, 100, 200)
        assert det.confidence == 0.85

    def test_point_in_polygon(self):
        polygon = [(0, 0), (100, 0), (100, 100), (0, 100)]
        assert PersonDetector._point_in_polygon((50, 50), polygon) is True
        assert PersonDetector._point_in_polygon((150, 50), polygon) is False

    def test_point_in_triangle(self):
        polygon = [(0, 0), (100, 0), (50, 100)]
        assert PersonDetector._point_in_polygon((50, 30), polygon) is True
        assert PersonDetector._point_in_polygon((0, 80), polygon) is False


class TestPersonTracker:
    def test_create_tracks_from_detections(self):
        tracker = PersonTracker(min_hits=1)
        detections = [
            Detection(bbox=(10, 10, 50, 50), confidence=0.9, class_id=0, class_name="person"),
            Detection(bbox=(60, 60, 100, 100), confidence=0.8, class_id=0, class_name="person"),
        ]
        tracks = tracker.update(detections)
        assert len(tracker.tracks) == 2

    def test_iou_computation(self):
        bboxes_a = [(0, 0, 100, 100)]
        bboxes_b = [(50, 50, 150, 150)]
        iou = PersonTracker._compute_iou_matrix(bboxes_a, bboxes_b)
        # Intersection area = 50*50 = 2500, Union = 100*100 + 100*100 - 2500 = 17500
        expected_iou = 2500 / 17500
        assert abs(iou[0, 0] - expected_iou) < 0.001

    def test_track_center(self):
        track = Track(track_id="t1", bbox=(0, 0, 100, 200))
        assert track.center == (50, 100)


class TestROICreator:
    def test_add_zone(self):
        roi = ROICreator()
        zone = roi.add_queue_zone("queue1", [(0, 0), (100, 0), (100, 100), (0, 100)])
        assert zone.name == "queue1"
        assert len(roi.zones) == 1

    def test_point_in_zone(self):
        roi = ROICreator()
        roi.add_queue_zone("queue1", [(0, 0), (100, 0), (100, 100), (0, 100)])
        assert roi.point_in_zone((50, 50), "queue1") is True
        assert roi.point_in_zone((150, 50), "queue1") is False

    def test_which_zone(self):
        roi = ROICreator()
        roi.add_queue_zone("queue1", [(0, 0), (100, 0), (100, 100), (0, 100)])
        roi.add_queue_zone("queue2", [(200, 0), (300, 0), (300, 100), (200, 100)])
        zone = roi.which_zone((50, 50))
        assert zone is not None and zone.name == "queue1"
        zone2 = roi.which_zone((250, 50))
        assert zone2 is not None and zone2.name == "queue2"

    def test_to_dict_and_from_dict(self):
        roi = ROICreator()
        roi.add_queue_zone("q1", [(0, 0), (10, 0), (10, 10)])
        data = roi.to_dict()
        roi2 = ROICreator()
        roi2.from_dict(data)
        assert len(roi2.zones) == 1
        assert roi2.zones[0].name == "q1"


class TestEventExtractor:
    def test_no_events_empty_tracks(self):
        roi = ROICreator()
        roi.add_queue_zone("queue1", [(0, 0), (100, 0), (100, 100), (0, 100)])
        extractor = EventExtractor(roi, queue_id=1)
        events = extractor.process_tracks([])
        assert len(events) == 0


def box(x, y=100):
    return Detection(bbox=(x, y, x + 60, y + 160), confidence=0.9, class_id=0, class_name="person")


class TestByteTracker:
    def test_one_walker_is_one_person(self):
        from vision.tracker_v2 import ByteTracker
        t, ids = ByteTracker(min_hits=1), set()
        for i in range(40):
            ids |= {k.track_id for k in t.update([box(20 + i * 8)])}
        assert len(ids) == 1

    def test_short_gap_keeps_identity(self):
        from vision.tracker_v2 import ByteTracker
        t, ids = ByteTracker(min_hits=1), set()
        for i in range(30):
            ids |= {k.track_id for k in t.update([] if 10 <= i < 14 else [box(200)])}
        assert len(ids) == 1


class TestCameraFollowing:
    def test_waits_are_measured_with_a_service_zone(self):
        from types import SimpleNamespace as T
        from backend.services.camera_service import CameraStream
        from backend.services.queue_service import QueueStateManager
        now = [1000.0]
        m = QueueStateManager(clock=lambda: now[0])
        cam = CameraStream(m)
        cam._queue_id = 1
        cam.zones.add_service_zone("Counter", [(0, 0), (1, 0), (1, 1)], 1)
        a, b = T(track_id="a"), T(track_id="b")
        for second in range(61):
            now[0] = 1000.0 + second
            waiting = [x for x, start, end in ((a, 0, 10), (b, 5, 30)) if start <= second < end]
            serving = [x for x, start, end in ((a, 10, 30), (b, 30, 55)) if start <= second < end]
            cam.follow(waiting, serving, now[0])
        assert [round(o["actual_seconds"]) for o in m.outcomes] == [10, 25]
        assert list(m.get(1).service._recent) == [20.0, 25.0]
        assert m.get(1).length == 0


class TestOnlyRealPeople:
    """Uses an invented pattern, so no real person's picture is needed."""

    @staticmethod
    def _picture():
        import cv2
        rng = np.random.default_rng(3)
        small = rng.integers(0, 255, (60, 80), dtype=np.uint8)
        return cv2.resize(small, (640, 480), interpolation=cv2.INTER_CUBIC)

    def _count(self, frame_at):
        import cv2
        from types import SimpleNamespace as T
        from vision.liveness import LivenessChecker
        check, person = LivenessChecker(), T(track_id="a", bbox=(200, 80, 440, 440))
        real = []
        for i in range(24):
            real, _ = check.real_people(cv2.cvtColor(frame_at(i), cv2.COLOR_GRAY2BGR), [person], [], i * 0.4)
        return len(real)

    def test_still_photo_is_ignored(self):
        assert self._count(lambda i: self._picture()) == 0

    def test_waved_photo_is_ignored(self):
        import cv2
        def waved(i):
            m = cv2.getRotationMatrix2D((320, 240), 4 * np.sin(i), 1 + 0.03 * np.cos(i))
            m[:, 2] += (6 * np.sin(i * 1.3), 4 * np.cos(i))
            return cv2.warpAffine(self._picture(), m, (640, 480), borderMode=cv2.BORDER_REFLECT)
        assert self._count(waved) == 0

    def test_bending_body_is_counted(self):
        import cv2
        ys, xs = np.mgrid[0:480, 0:640].astype(np.float32)
        def body(i):
            return cv2.remap(self._picture(), xs + 6 * np.sin(ys / 35 + i).astype(np.float32),
                             ys + 4 * np.sin(xs / 40 + i * 1.4).astype(np.float32), cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REFLECT)
        assert self._count(body) == 1

    def test_person_on_a_screen_is_ignored(self):
        from vision.liveness import inside_screen
        assert inside_screen((110, 110, 190, 290), [(100, 100, 200, 300)])
        assert not inside_screen((100, 50, 400, 480), [(200, 250, 240, 320)])  # holding a phone
