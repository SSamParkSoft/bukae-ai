from __future__ import annotations

import unittest

from src.platform.benchmark.normalizers.gemini_frontend_analysis import (
    validate_gemini_frontend_analysis_scene_contract,
)
from src.platform.benchmark.scene_timeline_builder import (
    BenchmarkSceneTimelineError,
    finalize_benchmark_scene_timeline,
)


def _analysis_payload_with_scenes(*ranges: tuple[float, float]) -> dict[str, object]:
    scenes = [
        {
            "scene_number": index,
            "scene_role": "hook" if index == 1 else "proof_or_demo",
            "scene_point": f"{index}번 장면의 관찰 가능한 전개입니다.",
            "why_it_works": f"{index}번 장면은 다음 정보 단계로 연결됩니다.",
            "transfer_note": f"{index}번 장면의 구조를 새 콘텐츠에 적용합니다.",
            "start_time_sec": start,
            "end_time_sec": end,
            "duration_sec": round(end - start, 3),
            "time_range": f"{start:.3f}-{end:.3f}",
            "scene_transcript": {
                "spoken_transcript": "",
                "on_screen_text": [],
                "display_script": "",
                "transcript_availability": "NO_SPEECH_OR_TEXT",
                "confidence": "UNAVAILABLE",
                "notes": "",
            },
        }
        for index, (start, end) in enumerate(ranges, 1)
    ]
    return {
        "normalized_analysis_tabs": {
            "source": {"metadata": {"duration_sec": ranges[-1][1]}},
            "structure": {
                "overview": "영상 흐름을 시간순으로 설명합니다.",
                "directorComment": "다음 기획에 적용할 구조와 관찰 근거를 정리합니다.",
                "storyStructure": "훅에서 증명으로 이어지는 구조입니다.",
                "targetAudience": "숏폼 시청자",
                "trendContext": "현재 형식과 연결되는 흐름입니다.",
                "ctaStrategy": "마지막 행동을 유도합니다.",
                "editingDirections": [{"title": "연출", "summary": "관찰 가능한 연출입니다."}] * 5,
                "viralPointCards": [{"title": "근거", "summary": "관찰 근거가 있는 포인트입니다."}] * 4,
                "scenes": scenes,
            },
        }
    }


class SceneTimelineBuilderTest(unittest.TestCase):
    def test_finalizer_closes_production_timeline_gaps(self):
        payload = _analysis_payload_with_scenes(
            (0.0, 5.2),
            (5.2, 19.15),
            (19.15, 23.5),
            (36.0, 42.5),
            (42.5, 56.0),
            (56.0, 70.5),
            (83.0, 95.621),
        )

        finalized = finalize_benchmark_scene_timeline(
            payload=payload,
            source_duration_sec=95.621,
        )
        scenes = finalized["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["start_time_sec"], 0.0)
        self.assertEqual(scenes[-1]["end_time_sec"], 95.621)
        self.assertTrue(
            all(
                left["end_time_sec"] == right["start_time_sec"]
                for left, right in zip(scenes, scenes[1:], strict=False)
            )
        )

    def test_finalizer_keeps_long_scene_as_quality_only(self):
        finalized = finalize_benchmark_scene_timeline(
            payload=_analysis_payload_with_scenes((0.0, 5.0), (36.0, 95.621)),
            source_duration_sec=95.621,
        )

        validation = validate_gemini_frontend_analysis_scene_contract(
            finalized,
            source_url="https://example.test/video",
            source_duration_sec=95.621,
            transcript_payload=None,
        )

        self.assertTrue(validation.passed)
        self.assertEqual(validation.issues, ())
        self.assertTrue(any(issue.kind == "scene_duration" for issue in validation.quality_issues))

    def test_finalizer_rejects_non_finite_scene_start(self):
        payload = _analysis_payload_with_scenes((0.0, 5.0), (float("nan"), 10.0))

        with self.assertRaisesRegex(BenchmarkSceneTimelineError, "scene 2 start must be finite"):
            finalize_benchmark_scene_timeline(payload=payload, source_duration_sec=10.0)

    def test_finalizer_rejects_non_increasing_scene_start(self):
        payload = _analysis_payload_with_scenes((0.0, 5.0), (5.0, 10.0), (5.0, 15.0))

        with self.assertRaisesRegex(BenchmarkSceneTimelineError, "scene 3 start is not strictly ordered"):
            finalize_benchmark_scene_timeline(payload=payload, source_duration_sec=15.0)

    def test_finalizer_rejects_scene_start_outside_source_duration(self):
        payload = _analysis_payload_with_scenes((0.0, 5.0), (16.0, 20.0))

        with self.assertRaisesRegex(BenchmarkSceneTimelineError, "scene 2 start is not strictly ordered"):
            finalize_benchmark_scene_timeline(payload=payload, source_duration_sec=15.0)


if __name__ == "__main__":
    unittest.main()
