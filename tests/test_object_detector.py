import unittest
from unittest.mock import patch

import numpy as np

try:
    from src.engine.vision.object_detector import analyze_objects_from_frame_bank
except ModuleNotFoundError:
    analyze_objects_from_frame_bank = None


class _FakeValue:
    def __init__(self, value):
        self._value = value

    def item(self):
        return self._value


class _FakeArray:
    def __init__(self, values):
        self._values = values

    def cpu(self):
        return self

    def numpy(self):
        return self._values


class _FakeBox:
    def __init__(self, cls_id, xyxy, track_id=None):
        self.cls = [_FakeValue(cls_id)]
        self.xyxy = [_FakeArray(xyxy)]
        self.id = _FakeValue(track_id) if track_id is not None else None


class _FakeResult:
    def __init__(self, boxes):
        self.boxes = boxes


class _FakeModel:
    def predict(self, source, verbose=False):
        results = []
        for index, _frame in enumerate(source):
            if index == 0:
                results.append(_FakeResult([_FakeBox(0, [0, 0, 10, 10])]))
            else:
                results.append(_FakeResult([_FakeBox(67, [0, 0, 5, 5])]))
        return results


class _FakeTrackingModel:
    def __init__(self):
        self._index = 0

    def track(self, source, verbose=False, persist=True, tracker="bytetrack.yaml"):
        self._index += 1
        cls_id = 0 if self._index == 1 else 67
        return [_FakeResult([_FakeBox(cls_id, [0, 0, 10, 10], track_id=self._index)])]


@unittest.skipIf(
    analyze_objects_from_frame_bank is None,
    "object detector runtime dependencies are not installed in the local test environment",
)
class ObjectDetectorTest(unittest.TestCase):
    def test_analyze_objects_from_frame_bank_aggregates_batch_results(self):
        fake_frame = np.zeros((10, 10, 3), dtype=np.uint8)
        with patch("src.engine.vision.object_detector.os.path.exists", return_value=True), \
             patch("src.engine.vision.object_detector.cv2.imread", return_value=fake_frame), \
             patch("src.engine.vision.object_detector._get_yolo_model", return_value=_FakeModel()):
            result = analyze_objects_from_frame_bank(
                {
                    "frames": [
                        {"local_path": "/tmp/frame-1.jpg"},
                        {"local_path": "/tmp/frame-2.jpg"},
                    ]
                },
                batch_size=2,
            )

        self.assertEqual(result["inference_source"], "frame_bank")
        self.assertEqual(result["sampled_count"], 2)
        self.assertGreater(result["person_ratio"], 0.0)
        self.assertGreater(result["product_ratio"], 0.0)
        self.assertEqual(len(result["object_timeline"]), 2)
        self.assertTrue(result["object_timeline"][0]["person_present"])
        self.assertTrue(result["object_timeline"][1]["product_present"])
        self.assertEqual(result["tracking_status"], "predict")

    def test_analyze_objects_from_frame_bank_can_use_tracking_flag(self):
        fake_frame = np.zeros((10, 10, 3), dtype=np.uint8)
        with patch("src.engine.vision.object_detector.os.path.exists", return_value=True), \
             patch("src.engine.vision.object_detector.cv2.imread", return_value=fake_frame), \
             patch("src.engine.vision.object_detector._get_yolo_model", return_value=_FakeTrackingModel()), \
             patch("src.engine.vision.object_detector.settings.yolo_tracking_enabled", True), \
             patch("src.engine.vision.object_detector.settings.yolo_tracker", "bytetrack.yaml"):
            result = analyze_objects_from_frame_bank(
                {
                    "frames": [
                        {"local_path": "/tmp/frame-1.jpg", "frame_id": "frame_1"},
                        {"local_path": "/tmp/frame-2.jpg", "frame_id": "frame_2"},
                    ]
                },
                batch_size=2,
            )

        self.assertEqual(result["tracking_status"], "tracking")
        self.assertTrue(result["tracking_enabled"])
        self.assertEqual(result["tracker"], "bytetrack.yaml")
        self.assertEqual(result["object_timeline"][0]["track_ids"], [1])
        self.assertEqual(result["object_timeline"][1]["track_ids"], [2])


if __name__ == "__main__":
    unittest.main()
