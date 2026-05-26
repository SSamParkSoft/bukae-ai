import unittest

from src.platform.reference_transfer import (
    build_reference_timeline,
    build_silent_gap_beats,
    normalize_reference_transfer_request,
)


class ReferenceTransferTest(unittest.TestCase):
    def test_normalizes_camel_case_mode_and_focus(self):
        context = {
            "referenceUsageMode": "structure_transfer",
            "referenceFocusPoint": "초반 구조",
            "analysisRawPayload": {},
        }

        result = normalize_reference_transfer_request(context)

        self.assertEqual(result["reference_usage_mode"], "structure_transfer")
        self.assertEqual(result["reference_focus_point"], "초반 구조")

    def test_invalid_mode_defaults_to_inspiration_only(self):
        result = normalize_reference_transfer_request({"reference_usage_mode": "copy_exactly"})

        self.assertEqual(result["reference_usage_mode"], "inspiration_only")

    def test_build_reference_timeline_preserves_scene_fields(self):
        timeline = build_reference_timeline(
            {
                "benchmark_scene_transcripts": {
                    "scenes": [
                        {
                            "sceneNumber": 2,
                            "role": "proof",
                            "timeRange": "00:03-00:05",
                            "spokenTranscript": "이렇게 달라집니다",
                            "onScreenText": "전후 비교",
                            "displayScript": "화면 자막",
                            "visualSummary": "손으로 제품을 보여줌",
                            "sceneFunction": "근거 제시",
                        }
                    ]
                }
            }
        )

        self.assertEqual(timeline[0]["scene_number"], 2)
        self.assertEqual(timeline[0]["role"], "proof")
        self.assertEqual(timeline[0]["duration_sec"], 2.0)
        self.assertEqual(timeline[0]["spoken_transcript"], "이렇게 달라집니다")
        self.assertEqual(timeline[0]["scene_function"], "근거 제시")

    def test_build_silent_gap_beats_detects_meaningful_gaps(self):
        beats = build_silent_gap_beats(
            [
                {"scene_number": 1, "start_sec": 0.0, "end_sec": 2.0},
                {"scene_number": 2, "start_sec": 3.6, "end_sec": 5.0},
                {"scene_number": 3, "start_sec": 6.0, "end_sec": 8.0},
            ]
        )

        self.assertEqual(len(beats), 1)
        self.assertEqual(beats[0]["from_scene_number"], 1)
        self.assertEqual(beats[0]["to_scene_number"], 2)
        self.assertEqual(beats[0]["duration_sec"], 1.6)
        self.assertTrue(beats[0]["generation_rule"]["strict"])

    def test_build_reference_timeline_preserves_zero_start_sec_for_silent_gap_detection(self):
        timeline = build_reference_timeline(
            {
                "benchmark_scene_transcripts": {
                    "scenes": [
                        {"sceneNumber": 1, "startSec": 0, "endSec": 2},
                        {"sceneNumber": 2, "startSec": 3.6, "endSec": 5},
                    ]
                }
            }
        )

        beats = build_silent_gap_beats(timeline)

        self.assertEqual(timeline[0]["start_sec"], 0.0)
        self.assertEqual(timeline[0]["end_sec"], 2.0)
        self.assertEqual(len(beats), 1)
        self.assertEqual(beats[0]["duration_sec"], 1.6)
