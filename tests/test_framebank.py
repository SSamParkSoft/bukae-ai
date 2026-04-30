import unittest

from src.pipeline.framebank import (
    FrameBankConfig,
    _apply_framebank_profile,
    _compute_frame_quality_metrics,
    _cut_boundary_sample_points,
    build_sample_points,
    summarize_frame_bank_for_payload,
)


class FrameBankTest(unittest.TestCase):
    def test_build_sample_points_prioritizes_hook_and_boundaries_with_cap(self):
        config = FrameBankConfig(
            enabled=True,
            profile="balanced",
            hook_fps=8.0,
            transition_fps=6.0,
            body_fps=2.0,
            cta_fps=4.0,
            max_frames=20,
            cut_boundary_max_per_cut=2,
            jpeg_quality=86,
            max_width=720,
        )

        points = build_sample_points(
            duration_sec=30.0,
            cuts=[
                {"start_time_sec": 0.0, "end_time_sec": 2.0},
                {"start_time_sec": 2.0, "end_time_sec": 4.0},
                {"start_time_sec": 26.0, "end_time_sec": 30.0},
            ],
            config=config,
        )

        self.assertLessEqual(len(points), 20)
        self.assertTrue(any("hook_dense" in point["sampling_reasons"] for point in points))
        self.assertTrue(any("cut_boundary" in point["sampling_reasons"] for point in points))
        self.assertEqual(points, sorted(points, key=lambda point: point["timestamp_sec"]))

    def test_latency_profile_reduces_sampling_budget(self):
        latency = _apply_framebank_profile(
            profile="latency",
            hook_fps=8.0,
            transition_fps=6.0,
            body_fps=2.0,
            cta_fps=4.0,
            max_frames=180,
            cut_boundary_max_per_cut=3,
        )
        balanced = _apply_framebank_profile(
            profile="balanced",
            hook_fps=8.0,
            transition_fps=6.0,
            body_fps=2.0,
            cta_fps=4.0,
            max_frames=180,
            cut_boundary_max_per_cut=3,
        )

        self.assertLess(latency[0], balanced[0])
        self.assertLess(latency[2], balanced[2])
        self.assertLess(latency[4], balanced[4])
        self.assertEqual(latency[5], 2)

    def test_cut_boundary_sampling_is_capped_per_cut(self):
        self.assertEqual(
            _cut_boundary_sample_points(start_sec=10.0, end_sec=12.0, max_per_cut=2),
            [10.15, 11.8],
        )
        self.assertEqual(
            _cut_boundary_sample_points(start_sec=10.0, end_sec=12.0, max_per_cut=0),
            [],
        )

    def test_sample_points_preserve_hook_cta_and_cut_signals_under_latency_profile(self):
        config = FrameBankConfig(
            enabled=True,
            profile="latency",
            hook_fps=5.2,
            transition_fps=3.9,
            body_fps=1.0,
            cta_fps=2.6,
            max_frames=12,
            cut_boundary_max_per_cut=2,
            jpeg_quality=86,
            max_width=720,
        )

        points = build_sample_points(
            duration_sec=30.0,
            cuts=[{"start_time_sec": idx * 2.0, "end_time_sec": (idx + 1) * 2.0} for idx in range(12)],
            config=config,
        )
        reasons = {reason for point in points for reason in point["sampling_reasons"]}

        self.assertLessEqual(len(points), 12)
        self.assertIn("hook_dense", reasons)
        self.assertIn("cta_candidate", reasons)
        self.assertIn("cut_boundary", reasons)

    def test_summarize_frame_bank_for_payload_removes_local_paths(self):
        summary = summarize_frame_bank_for_payload(
            {
                "status": "ready",
                "enabled": True,
                "frame_count": 1,
                "requested_frame_count": 1,
                "duration_sec": 3.0,
                "source_fps": 30.0,
                "source_width": 1080,
                "source_height": 1920,
                "decode_ms": 12,
                "sampling": {"hook_fps": 8.0},
                "frames": [
                    {
                        "frame_id": "frame_000001",
                        "timestamp_sec": 0.0,
                        "scene_number": 1,
                        "sampling_reasons": ["hook_dense"],
                        "quality_score": 0.8123,
                        "quality_grade": "high",
                        "local_path": "/tmp/frame.jpg",
                    }
                ],
            }
        )

        self.assertEqual(summary["status"], "ready")
        self.assertEqual(summary["frame_count"], 1)
        self.assertEqual(summary["sample_frames"][0]["frame_id"], "frame_000001")
        self.assertEqual(summary["sample_frames"][0]["quality_grade"], "high")
        self.assertEqual(summary["quality_summary"]["avg_quality_score"], 0.8123)
        self.assertEqual(summary["quality_summary"]["high_quality_frame_count"], 1)
        self.assertNotIn("local_path", summary["sample_frames"][0])

    def test_compute_frame_quality_metrics_returns_normalized_scores(self):
        try:
            import numpy as np
        except ModuleNotFoundError:
            self.skipTest("numpy is not installed")
        try:
            import cv2  # noqa: F401
        except ModuleNotFoundError:
            self.skipTest("cv2 is not installed")

        frame = np.zeros((16, 16, 3), dtype=np.uint8)
        frame[:, :8] = 30
        frame[:, 8:] = 220

        metrics = _compute_frame_quality_metrics(frame)

        self.assertIn(metrics["quality_grade"], {"low", "medium", "high"})
        self.assertGreaterEqual(metrics["quality_score"], 0.0)
        self.assertLessEqual(metrics["quality_score"], 1.0)
        self.assertIn("sharpness_variance", metrics["metrics"])
        self.assertIn("contrast_score", metrics["metrics"])


if __name__ == "__main__":
    unittest.main()
