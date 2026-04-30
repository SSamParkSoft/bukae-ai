import unittest
from unittest.mock import patch

try:
    from src.engine.vision.scene_analyzer import (
        _content_thresholds_for_profile,
        analyze_scenes,
        analyze_scenes_with_trace,
    )
except ModuleNotFoundError:
    _content_thresholds_for_profile = None
    analyze_scenes = None
    analyze_scenes_with_trace = None


class _FakeTimecode:
    def __init__(self, seconds: float):
        self._seconds = seconds

    def get_seconds(self) -> float:
        return self._seconds


def _fake_scene(start: float, end: float):
    return (_FakeTimecode(start), _FakeTimecode(end))


@unittest.skipIf(analyze_scenes_with_trace is None, "scenedetect is not installed")
class SceneAnalyzerTest(unittest.TestCase):
    def test_short_profile_uses_short_threshold_path(self):
        self.assertEqual(
            _content_thresholds_for_profile(threshold=27.0, fallback_profile="short"),
            [27.0, 18.0],
        )

    def test_analyze_scenes_with_trace_records_attempts_and_selected_algorithm(self):
        with patch("src.engine.vision.scene_analyzer.os.path.exists", return_value=True), \
             patch(
                 "src.engine.vision.scene_analyzer.detect",
                 side_effect=[[], [_fake_scene(0.0, 1.5), _fake_scene(1.5, 3.0)]],
             ):
            result = analyze_scenes_with_trace(
                video_path="/tmp/video.mp4",
                threshold=27.0,
                fallback_profile="short",
            )

        self.assertEqual(len(result["cuts"]), 2)
        self.assertEqual(result["trace"]["profile"], "short")
        self.assertEqual(result["trace"]["attempt_count"], 2)
        self.assertEqual(result["trace"]["selected_algorithm"], "ContentDetector")
        self.assertEqual(result["trace"]["selected_threshold"], 18.0)
        self.assertEqual(result["trace"]["fallback_attempt_count"], 1)
        self.assertFalse(result["trace"]["attempts"][0]["accepted"])
        self.assertTrue(result["trace"]["attempts"][1]["accepted"])

    def test_analyze_scenes_records_adaptive_fallback(self):
        with patch("src.engine.vision.scene_analyzer.os.path.exists", return_value=True), \
             patch(
                 "src.engine.vision.scene_analyzer.detect",
                 side_effect=[[], [], [_fake_scene(0.0, 2.0), _fake_scene(2.0, 4.0)]],
             ):
            result = analyze_scenes_with_trace(
                video_path="/tmp/video.mp4",
                threshold=27.0,
                fallback_profile="short",
            )

        self.assertEqual(result["trace"]["selected_algorithm"], "AdaptiveDetector")
        self.assertEqual(result["trace"]["attempt_count"], 3)
        self.assertEqual(result["trace"]["attempts"][-1]["algorithm"], "AdaptiveDetector")

    def test_analyze_scenes_keeps_legacy_list_return(self):
        with patch("src.engine.vision.scene_analyzer.os.path.exists", return_value=True), \
             patch(
                 "src.engine.vision.scene_analyzer.detect",
                 return_value=[_fake_scene(0.0, 1.0), _fake_scene(1.0, 2.0)],
             ):
            cuts = analyze_scenes(video_path="/tmp/video.mp4", threshold=27.0)

        self.assertIsInstance(cuts, list)
        self.assertEqual(cuts[0]["cut_index"], 1)


if __name__ == "__main__":
    unittest.main()
