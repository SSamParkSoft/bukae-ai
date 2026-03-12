import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.generator_node import (
    GenerationReviewRejectedError,
    _apply_claim_safety_guardrail,
    _apply_product_fact_guardrail,
    _build_generator_prompt_payload,
    _generate_with_validation_retry,
    generate_guide_node,
)
from src.utils.artifact_validation import build_generation_strategy_context


class GeneratorNodeTest(unittest.TestCase):
    def test_build_generation_strategy_context_includes_benchmark_breakdown(self):
        context = build_generation_strategy_context(
            video_type="상품홍보",
            benchmark_profile={"benchmark_cluster": "promo"},
            analysis_evidence_summary={"headline": "fast cuts"},
            filled_slots={"core_message": "자동 먼지 비움"},
            benchmark_breakdown={
                "overview": {"core_summary": "요약"},
                "scenes": [{"scene_role": "hook", "why_it_works": "질문형 훅"}],
            },
        )

        self.assertIn("benchmark_breakdown", context)
        self.assertEqual(context["benchmark_scene_focus"]["scenes"][0]["scene_role"], "hook")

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

        with patch("src.agent.nodes.generator_node.llm_client.generate_json_structured_async", new=llm_mock), patch(
            "src.agent.nodes.generator_node._review_generated_output",
            new=AsyncMock(return_value={"approved": True, "verdict": "ok", "corrective_actions": [], "risk_flags": []}),
        ):
            guide, script, review = asyncio.run(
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
                    generation_strategy_context={"video_type": "상품홍보"},
                    job_id="job-123",
                )
            )

        self.assertEqual(guide["scenes"][0]["subject"], "제품 클로즈업")
        self.assertIn("00:00~00:30", script)
        self.assertTrue(review["approved"])
        self.assertEqual(llm_mock.await_count, 2)

    def test_generate_with_validation_retry_retries_once_on_reviewer_feedback(self):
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
                        "camera_guide": {"face_instruction": "얼굴 노출 가능"},
                        "differentiation": {"cta": "지금 구매", "core_message": "먼지 비움이 쉬움"},
                        "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "제품 클로즈업", "camera_action": "고정", "director_note": "연출이 다소 추상적"}],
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
                        "camera_guide": {"face_instruction": "얼굴 노출 가능"},
                        "differentiation": {"cta": "지금 구매", "core_message": "먼지 비움이 쉬움"},
                        "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "제품 클로즈업", "camera_action": "고정", "director_note": "먼지통 비우는 장면을 상단 구도로 짧게 보여주기"}],
                    },
                    "script_markdown": "| 타임라인 |\n| :--- |\n| 00:00~00:30 | 장면 | 대사 | 지시 |",
                },
            ]
        )

        reviewer_mock = AsyncMock(
            side_effect=[
                {
                    "approved": False,
                    "verdict": "장면 지시가 조금 더 구체적이어야 합니다.",
                    "corrective_actions": ["director_note를 더 구체적으로 쓰세요."],
                    "risk_flags": ["추상적인 연출 문구"],
                },
                {
                    "approved": True,
                    "verdict": "ok",
                    "corrective_actions": [],
                    "risk_flags": [],
                },
            ]
        )

        with patch("src.agent.nodes.generator_node.llm_client.generate_json_structured_async", new=llm_mock), patch(
            "src.agent.nodes.generator_node._review_generated_output",
            new=reviewer_mock,
        ):
            guide, script, review = asyncio.run(
                _generate_with_validation_retry(
                    system_instruction="system",
                    prompt="prompt",
                    schema={},
                    validation_context={
                        "total_cuts": 1,
                        "cps": 4.0,
                        "silence_ratio": 0.2,
                        "face_appears_in_video": True,
                        "video_type": "상품홍보",
                    },
                    generation_strategy_context={"video_type": "상품홍보"},
                    job_id="job-123",
                )
            )

        self.assertIn("먼지통 비우는 장면", guide["scenes"][0]["director_note"])
        self.assertIn("00:00~00:30", script)
        self.assertTrue(review["approved"])
        self.assertEqual(llm_mock.await_count, 2)
        self.assertEqual(reviewer_mock.await_count, 2)

    def test_generate_with_validation_retry_raises_when_reviewer_keeps_rejecting(self):
        llm_mock = AsyncMock(
            return_value={
                "filming_guide": {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 4.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 1,
                    },
                    "camera_guide": {"face_instruction": "얼굴 노출 가능"},
                    "differentiation": {"cta": "지금 구매", "core_message": "먼지 비움이 쉬움"},
                    "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "제품 클로즈업", "camera_action": "고정", "director_note": "연출"}],
                },
                "script_markdown": "| 타임라인 |\n| :--- |\n| 00:00~00:30 | 장면 | 대사 | 지시 |",
            }
        )

        reviewer_mock = AsyncMock(
            return_value={
                "approved": False,
                "verdict": "촬영 불가",
                "corrective_actions": ["핵심 정보 보강"],
                "risk_flags": ["placeholder"],
            }
        )

        with patch("src.agent.nodes.generator_node.llm_client.generate_json_structured_async", new=llm_mock), patch(
            "src.agent.nodes.generator_node._review_generated_output",
            new=reviewer_mock,
        ), patch("src.agent.nodes.generator_node.settings.reviewer_repair_loop_max", 0):
            with self.assertRaises(GenerationReviewRejectedError) as context:
                asyncio.run(
                    _generate_with_validation_retry(
                        system_instruction="system",
                        prompt="prompt",
                        schema={},
                        validation_context={
                            "total_cuts": 1,
                            "cps": 4.0,
                            "silence_ratio": 0.2,
                            "face_appears_in_video": True,
                            "video_type": "상품홍보",
                        },
                        generation_strategy_context={"video_type": "상품홍보"},
                        job_id="job-123",
                    )
                )

        self.assertEqual(str(context.exception), "촬영 불가")
        self.assertFalse(context.exception.review_result["approved"])

    def test_generate_guide_node_returns_failed_state_when_reviewer_keeps_rejecting(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "audio_metrics": {"cps_speed": 4.0, "silence_ratio": 0.2},
                "total_cuts": 1,
            },
            "face_appears_in_video": True,
            "video_type": "상품홍보",
            "filled_slots": {"core_message": "핵심"},
        }

        with patch(
            "src.agent.nodes.generator_node._generate_with_validation_retry",
            new=AsyncMock(
                side_effect=GenerationReviewRejectedError(
                    "촬영 불가",
                    review_result={"approved": False, "verdict": "촬영 불가"},
                )
            ),
        ), patch(
            "src.agent.nodes.generator_node.llm_client.load_prompt",
            return_value={"system_instruction": "system", "prompt_template": "{benchmark_stats_text}"},
        ), patch("src.agent.nodes.generator_node.status_logger.push_log"):
            result = asyncio.run(generate_guide_node(state))

        self.assertTrue(result["has_error"])
        self.assertEqual(result["error_message"], "촬영 불가")
        self.assertIsNone(result["final_filming_guide"])
        self.assertFalse(result["final_output_review"]["approved"])

    def test_claim_safety_guardrail_rejects_leaked_risky_claim(self):
        normalized = {
            "approved": True,
            "verdict": "",
            "benchmark_fit_score": 5,
            "claim_safety_score": 5,
            "shootability_score": 5,
            "script_alignment_score": 5,
            "cta_clarity_score": 5,
            "corrective_actions": [],
            "risk_flags": [],
        }

        _apply_claim_safety_guardrail(
            normalized,
            generation_strategy_context={
                "claim_safety_report": {
                    "status": "blocked",
                    "risky_claims": ["핵융합"],
                    "resolution": "unsupported_real_claim",
                }
            },
            filming_guide={"hook_strategy": "핵융합 발전으로 72시간 충전"},
            script="핵융합 발전 로봇청소기",
        )

        self.assertFalse(normalized["approved"])
        self.assertEqual(normalized["claim_safety_score"], 2)
        self.assertIn("claim_safety_risk", normalized["risk_flags"])

    def test_product_fact_guardrail_rejects_outputs_without_product_facts(self):
        normalized = {
            "approved": True,
            "verdict": "",
            "benchmark_fit_score": 5,
            "claim_safety_score": 5,
            "shootability_score": 5,
            "script_alignment_score": 5,
            "cta_clarity_score": 5,
            "corrective_actions": [],
            "risk_flags": [],
        }

        _apply_product_fact_guardrail(
            normalized,
            generation_strategy_context={
                "product_facts": {
                    "product_name": "CleanBot R7 Pro",
                    "primary_benefits": ["자동 먼지 비움"],
                    "proof_points": ["6000Pa 흡입력"],
                },
                "shot_strategy": {
                    "product_focus": "자동 먼지 비움",
                    "proof_points_to_surface": ["6000Pa 흡입력"],
                },
            },
            filming_guide={"hook_strategy": "혁신적인 청소기"},
            script="새로운 청소 경험을 소개합니다.",
        )

        self.assertFalse(normalized["approved"])
        self.assertIn("product_fact_missing", normalized["risk_flags"])
        self.assertIn("상품명/핵심 장점/근거가 결과물에 충분히 드러나지 않습니다.", normalized["corrective_actions"])


if __name__ == "__main__":
    unittest.main()
