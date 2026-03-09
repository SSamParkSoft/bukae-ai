import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.generator_node import _build_generator_prompt_payload, _generate_with_validation_retry


class GeneratorNodeTest(unittest.TestCase):
    def test_build_generator_prompt_payload_compacts_skeleton(self):
        payload = _build_generator_prompt_payload(
            {
                "total_cuts": 8,
                "vision_metrics": {"person_ratio": 0.2, "product_ratio": 0.5, "scenes": ["big"]},
                "audio_metrics": {"cps_speed": 4.7, "silence_ratio": 0.18, "transcript_preview": "hello", "speech_intervals": [1, 2]},
                "content_classification": {"content_category": "상품홍보"},
                "benchmark_profile": {"benchmark_cluster": "promo"},
                "gemini_vision_analysis": {"core_summary": "summary"},
                "grounding_insight": "trend",
                "scene_pacing_metrics": {"pace": "fast"},
                "sequence_pattern_metrics": {"pattern": "hook"},
                "text_rhythm_metrics": {"density": "high"},
                "voice_style_metrics": {"speech_rhythm_type": "dense"},
                "windowed_hook_metrics": {"first_3_sec": 0.8},
                "face_presence": {"face_appears_in_video": True},
            }
        )

        self.assertEqual(payload["total_cuts"], 8)
        self.assertEqual(payload["vision_metrics"]["person_ratio"], 0.2)
        self.assertNotIn("scenes", payload["vision_metrics"])
        self.assertEqual(payload["audio_metrics"]["transcript_preview"], "hello")
        self.assertNotIn("speech_intervals", payload["audio_metrics"])

    def test_generate_with_validation_retry_retries_once_on_validation_error(self):
        llm_mock = AsyncMock(
            side_effect=[
                {
                    "filming_guide": {
                        "meta": {"target_duration_sec": 30},
                        "production_specs": {
                            "target_cps": 4.0,
                            "target_silence_ratio": 0.2,
                            "recommended_cut_count": 1,
                        },
                        "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                        "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                        "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "얼굴 클로즈업", "camera_action": "고정", "director_note": "표정"}],
                    },
                    "script_markdown": "| 타임라인 |\n| :--- |\n| 00:00~00:30 | 장면 | 대사 | 지시 |",
                },
                {
                    "filming_guide": {
                        "meta": {"target_duration_sec": 30},
                        "production_specs": {
                            "target_cps": 4.0,
                            "target_silence_ratio": 0.2,
                            "recommended_cut_count": 1,
                        },
                        "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                        "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                        "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "제품 클로즈업", "camera_action": "고정", "director_note": "강조"}],
                    },
                    "script_markdown": "| 타임라인 |\n| :--- |\n| 00:00~00:30 | 장면 | 대사 | 지시 |",
                },
            ]
        )

        with patch("src.agent.nodes.generator_node.llm_client.generate_json_structured_async", new=llm_mock):
            guide, script = asyncio.run(
                _generate_with_validation_retry(
                    system_instruction="system",
                    prompt="prompt",
                    schema={},
                    validation_context={
                        "total_cuts": 1,
                        "cps": 4.0,
                        "silence_ratio": 0.2,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                    job_id="job-123",
                )
            )

        self.assertEqual(guide["scenes"][0]["subject"], "제품 클로즈업")
        self.assertIn("00:00~00:30", script)
        self.assertEqual(llm_mock.await_count, 2)


if __name__ == "__main__":
    unittest.main()
