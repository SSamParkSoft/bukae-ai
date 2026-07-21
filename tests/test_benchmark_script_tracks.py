import unittest

from src.platform.benchmark.script_tracks import (
    BenchmarkScriptTrackValidationError,
    build_benchmark_script_tracks,
    validate_benchmark_script_tracks,
)


class BenchmarkScriptTracksTest(unittest.TestCase):
    def test_rejects_invalid_segments_before_script_track_canonicalization(self):
        with self.assertRaises(BenchmarkScriptTrackValidationError):
            build_benchmark_script_tracks(
                {"segments": [{"type": "ON_SCREEN_TEXT", "start_time_sec": 0, "text": "시간 없음"}]}
            )

        with self.assertRaises(BenchmarkScriptTrackValidationError):
            build_benchmark_script_tracks(
                {"segments": [{"type": "ON_SCREEN_TEXT", "start_time_sec": 2, "end_time_sec": 1, "text": "역전"}]}
            )

    def test_projects_speech_and_screen_text_with_exactly_once_source_ids(self):
        payload = {
            "pipeline_route": "mixed_narration_subtitle",
            "segments": [
                {"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 2, "text": "먼저 보여드릴게요", "confidence": "OBSERVED"},
                {"type": "ON_SCREEN_TEXT", "start_time_sec": 0.5, "end_time_sec": 1.5, "text": "오늘의 메뉴", "is_overlay": False, "overlay_type": "none"},
                {"type": "SPEECH", "start_time_sec": 2.2, "end_time_sec": 4, "text": "정말 간단합니다", "confidence": "OBSERVED"},
                {"type": "ON_SCREEN_TEXT", "start_time_sec": 4, "end_time_sec": 5, "text": "따라 해보세요", "is_overlay": False, "overlay_type": "none"},
            ],
        }

        tracks = build_benchmark_script_tracks(payload)

        self.assertEqual(tracks["version"], "benchmark_script_tracks.v1")
        self.assertEqual(tracks["transcript_mode"], "mixed_narration_subtitle")
        self.assertEqual(len(tracks["narration_segments"]), 1)
        self.assertEqual(
            [unit_id for item in tracks["narration_segments"] for unit_id in item["source_unit_ids"]],
            ["s_001", "s_002"],
        )
        self.assertEqual(
            {unit_id for item in tracks["screen_text_events"] for unit_id in item["source_unit_ids"]},
            {"d_001", "d_002"},
        )

    def test_deduplicates_global_overlay_and_preserves_all_appearances(self):
        tracks = build_benchmark_script_tracks(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "Bukae",
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 10,
                        "end_time_sec": 12,
                        "text": "Bukae",
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ],
            }
        )

        self.assertEqual(len(tracks["fixed_overlays"]), 1)
        overlay = tracks["fixed_overlays"][0]
        self.assertEqual(overlay["text"], "Bukae")
        self.assertEqual(overlay["source_unit_ids"], ["d_001", "d_002"])
        self.assertEqual(overlay["appearance_start_secs"], [0.0, 10.0])

    def test_collapses_cumulative_ocr_but_keeps_source_units(self):
        tracks = build_benchmark_script_tracks(
            {
                "segments": [
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 0, "end_time_sec": 1, "text": "기존", "is_overlay": False},
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 1.1, "end_time_sec": 2, "text": "기존 방식의", "is_overlay": False},
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 2.1, "end_time_sec": 3, "text": "기존 방식의 장점", "is_overlay": False},
                ],
            }
        )

        self.assertEqual(len(tracks["screen_text_events"]), 1)
        event = tracks["screen_text_events"][0]
        self.assertEqual(event["text"], "기존 방식의 장점")
        self.assertEqual(event["source_unit_ids"], ["d_001", "d_002", "d_003"])

    def test_reappearing_non_overlay_text_is_not_deduplicated(self):
        tracks = build_benchmark_script_tracks(
            {
                "segments": [
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 0, "end_time_sec": 1, "text": "주의", "is_overlay": False},
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 4, "end_time_sec": 5, "text": "주의", "is_overlay": False},
                ],
            }
        )

        self.assertEqual(len(tracks["screen_text_events"]), 2)
        self.assertEqual(
            [event["source_unit_ids"] for event in tracks["screen_text_events"]],
            [["d_001"], ["d_002"]],
        )

    def test_rejects_duplicate_or_unknown_source_ownership(self):
        tracks = {
            "version": "benchmark_script_tracks.v1",
            "transcript_mode": "subtitle_dominant",
            "fixed_overlays": [],
            "narration_segments": [
                {
                    "id": "narration_001",
                    "start_time_sec": 0,
                    "end_time_sec": 1,
                    "text": "안녕",
                    "source_unit_ids": ["s_001", "s_001"],
                    "confidence": "OBSERVED",
                }
            ],
            "screen_text_events": [],
        }

        with self.assertRaises(BenchmarkScriptTrackValidationError):
            validate_benchmark_script_tracks(tracks, {"segments": [{"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 1, "text": "안녕"}]})

    def test_rejects_uncovered_ranges_instead_of_partial_success(self):
        with self.assertRaises(BenchmarkScriptTrackValidationError):
            build_benchmark_script_tracks(
                {
                    "coverage_report": {
                        "uncovered_ranges": [{"start_time_sec": 8, "end_time_sec": 10, "reason": "failed"}]
                    },
                    "segments": [{"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 1, "text": "안녕"}],
                }
            )


if __name__ == "__main__":
    unittest.main()
