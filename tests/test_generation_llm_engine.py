import asyncio
import unittest
from unittest.mock import patch

from src.platform.generation.generation_llm_engine import maybe_run_generation_quality_loop


class GenerationLlmEngineTest(unittest.TestCase):
    def test_maybe_run_generation_quality_loop_returns_originals_when_unavailable(self):
        guide = {
            "meta": {"target_duration_sec": 20},
            "production_specs": {
                "target_cps": 5.0,
                "target_silence_ratio": 0.1,
                "recommended_cut_count": 3,
                "person_appears": False,
            },
            "camera_guide": {"primary_angle": "제품/손", "movement": "fast", "face_instruction": "얼굴 금지"},
            "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
            "differentiation": {
                "inspired_from_reference": "빠른 템포",
                "unique_to_creator": "proof를 앞당김",
                "target_audience": "1인가구",
                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                "cta": "상세페이지 클릭 유도",
            },
            "scenes": [
                {
                    "scene_number": 1,
                    "time_range": "00:00~00:06",
                    "duration_sec": 6,
                    "shot_type": "클로즈업",
                    "camera_action": "빠른 줌인",
                    "subject": "문제 장면",
                    "narration": "무거운 청소기, 아직도 참고 쓰시나요?",
                    "subtitle_text": "꺼내기부터 버겁다",
                    "transition": "hard_cut",
                    "director_note": "문제를 먼저 보여준다",
                },
                {
                    "scene_number": 2,
                    "time_range": "00:06~00:13",
                    "duration_sec": 7,
                    "shot_type": "클로즈업",
                    "camera_action": "고정샷 후 하드컷",
                    "subject": "proof 장면",
                    "narration": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                    "subtitle_text": "초경량 설계",
                    "transition": "hard_cut",
                    "director_note": "proof를 보여준다",
                },
                {
                    "scene_number": 3,
                    "time_range": "00:13~00:20",
                    "duration_sec": 7,
                    "shot_type": "미디엄 샷",
                    "camera_action": "고정샷",
                    "subject": "CTA 장면",
                    "narration": "상세페이지에서 지금 바로 확인해 보세요.",
                    "subtitle_text": "지금 바로 확인하기",
                    "transition": "hold",
                    "director_note": "CTA를 크게 보여준다",
                },
            ],
        }
        script = "| 타임라인 |\n| :--- |\n| 00:00~00:06 | 문제 장면 |"

        with patch("src.platform.generation.generation_llm_engine.is_generation_llm_available", return_value=False):
            result_guide, result_script, review = asyncio.run(
                maybe_run_generation_quality_loop(
                    job_id="gen-1",
                    filming_guide=guide,
                    script_markdown=script,
                    generation_strategy_context={},
                    validation_context={
                        "total_cuts": 3,
                        "cps": 5.0,
                        "silence_ratio": 0.1,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                )
            )

        self.assertEqual(result_guide, guide)
        self.assertEqual(result_script, script)
        self.assertIsNone(review)

    def test_maybe_run_generation_quality_loop_repairs_failed_review(self):
        review_call_count = {"count": 0}

        async def fake_generate_json(prompt_name, prompt, schema, route):
            if prompt_name == "generation_polish_prompt":
                return {
                    "filming_guide": {
                        "meta": {"target_duration_sec": 20},
                        "production_specs": {
                            "target_cps": 5.0,
                            "target_silence_ratio": 0.1,
                            "recommended_cut_count": 3,
                            "person_appears": False,
                        },
                        "camera_guide": {"primary_angle": "제품/손", "movement": "fast", "face_instruction": "얼굴 절대 금지"},
                        "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
                        "differentiation": {
                            "inspired_from_reference": "빠른 템포",
                            "unique_to_creator": "proof를 앞당김",
                            "target_audience": "1인가구",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta": "상세페이지 클릭 유도",
                        },
                        "delivery_strategy": {
                            "visual_motif": "문제 컷의 답답함과 proof 컷의 가벼움 대비",
                            "retention_devices": ["첫 1초 문제 자막", "문제 직후 proof"],
                            "message_ladder": {
                                "hook": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "proof": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "cta": "상세페이지에서 지금 바로 확인해 보세요.",
                            },
                        },
                        "scenes": [
                            {
                                "scene_number": 1,
                                "time_range": "00:00~00:06",
                                "duration_sec": 6,
                                "shot_type": "클로즈업",
                                "camera_action": "빠른 줌인",
                                "subject": "문제 장면",
                                "narration": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "subtitle_text": "꺼내기부터 버겁다",
                                "transition": "hard_cut",
                                "director_note": "문제를 먼저 보여준다",
                            },
                            {
                                "scene_number": 2,
                                "time_range": "00:06~00:13",
                                "duration_sec": 7,
                                "shot_type": "클로즈업",
                                "camera_action": "고정샷 후 하드컷",
                                "subject": "proof 장면",
                                "narration": "가볍게 들어 올리는 순간 초경량 설계를 바로 체감하게 합니다.",
                                "subtitle_text": "초경량 설계",
                                "transition": "hard_cut",
                                "director_note": "proof를 먼저 체감시킨다",
                            },
                            {
                                "scene_number": 3,
                                "time_range": "00:13~00:20",
                                "duration_sec": 7,
                                "shot_type": "미디엄 샷",
                                "camera_action": "고정샷",
                                "subject": "CTA 장면",
                                "narration": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_text": "지금 바로 확인하기",
                                "transition": "hold",
                                "director_note": "CTA를 크게 보여준다",
                            },
                        ],
                    },
                    "script_markdown": (
                        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |\n"
                        "| :--- | :--- | :--- | :--- | :--- |\n"
                        "| 00:00~00:06 | 문제 장면 | 꺼내기부터 버겁다 | 무거운 청소기, 아직도 참고 쓰시나요? | 문제를 먼저 보여준다 |\n"
                        "| 00:06~00:13 | proof 장면 | 초경량 설계 | 가볍게 들어 올리는 순간 초경량 설계를 바로 체감하게 합니다. | proof를 먼저 체감시킨다 |\n"
                        "| 00:13~00:20 | CTA 장면 | 지금 바로 확인하기 | 상세페이지에서 지금 바로 확인해 보세요. | CTA를 크게 보여준다 |"
                    ),
                    "polish_summary": "hook/proof/cta 연결을 더 직접적으로 sharpen했습니다.",
                }
            if prompt_name in {
                "generation_hook_polish_prompt",
                "generation_proof_polish_prompt",
                "generation_cta_polish_prompt",
                "generation_director_polish_prompt",
            }:
                step_summary = {
                    "generation_hook_polish_prompt": "hook 진입을 더 빠르게 정리했습니다.",
                    "generation_proof_polish_prompt": "proof 문장을 더 직접적으로 보강했습니다.",
                    "generation_cta_polish_prompt": "CTA 행동 문장을 더 선명하게 다듬었습니다.",
                    "generation_director_polish_prompt": "연출 지시를 더 현장형으로 정리했습니다.",
                }[prompt_name]
                return {
                    "filming_guide": {
                        "meta": {"target_duration_sec": 20},
                        "production_specs": {
                            "target_cps": 5.0,
                            "target_silence_ratio": 0.1,
                            "recommended_cut_count": 3,
                            "person_appears": False,
                        },
                        "camera_guide": {"primary_angle": "제품/손", "movement": "fast", "face_instruction": "얼굴 절대 금지"},
                        "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
                        "differentiation": {
                            "inspired_from_reference": "빠른 템포",
                            "unique_to_creator": "proof를 앞당김",
                            "target_audience": "1인가구",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta": "상세페이지 클릭 유도",
                        },
                        "delivery_strategy": {
                            "visual_motif": "문제 컷의 답답함과 proof 컷의 가벼움 대비",
                            "retention_devices": ["첫 1초 문제 자막", "문제 직후 proof"],
                            "message_ladder": {
                                "hook": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "proof": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "cta": "상세페이지에서 지금 바로 확인해 보세요.",
                            },
                        },
                        "scenes": [
                            {
                                "scene_number": 1,
                                "time_range": "00:00~00:06",
                                "duration_sec": 6,
                                "shot_type": "클로즈업",
                                "camera_action": "빠른 줌인",
                                "subject": "문제 장면",
                                "narration": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "subtitle_text": "꺼내기부터 버겁다",
                                "transition": "hard_cut",
                                "director_note": "문제를 먼저 보여준다",
                            },
                            {
                                "scene_number": 2,
                                "time_range": "00:06~00:13",
                                "duration_sec": 7,
                                "shot_type": "클로즈업",
                                "camera_action": "고정샷 후 하드컷",
                                "subject": "proof 장면",
                                "narration": "가볍게 들어 올리는 순간 초경량 설계를 바로 체감하게 합니다.",
                                "subtitle_text": "초경량 설계",
                                "transition": "hard_cut",
                                "director_note": "proof를 먼저 체감시킨다",
                            },
                            {
                                "scene_number": 3,
                                "time_range": "00:13~00:20",
                                "duration_sec": 7,
                                "shot_type": "미디엄 샷",
                                "camera_action": "고정샷",
                                "subject": "CTA 장면",
                                "narration": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_text": "지금 바로 확인하기",
                                "transition": "hold",
                                "director_note": "CTA를 크게 보여준다",
                            },
                        ],
                    },
                    "script_markdown": (
                        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |\n"
                        "| :--- | :--- | :--- | :--- | :--- |\n"
                        "| 00:00~00:06 | 문제 장면 | 꺼내기부터 버겁다 | 무거운 청소기, 아직도 참고 쓰시나요? | 문제를 먼저 보여준다 |\n"
                        "| 00:06~00:13 | proof 장면 | 초경량 설계 | 가볍게 들어 올리는 순간 초경량 설계를 바로 체감하게 합니다. | proof를 먼저 체감시킨다 |\n"
                        "| 00:13~00:20 | CTA 장면 | 지금 바로 확인하기 | 상세페이지에서 지금 바로 확인해 보세요. | CTA를 크게 보여준다 |"
                    ),
                    "polish_summary": step_summary,
                }
            if prompt_name == "output_reviewer_prompt":
                review_call_count["count"] += 1
                if review_call_count["count"] == 1:
                    return {
                        "approved": False,
                        "verdict": "proof와 CTA 반영이 약합니다.",
                        "benchmark_fit_score": 3,
                        "claim_safety_score": 5,
                        "shootability_score": 4,
                        "script_alignment_score": 2,
                        "cta_clarity_score": 2,
                        "corrective_actions": [
                            "proof 장면을 더 직접적으로 앞당기세요.",
                            "CTA 문장을 더 분명하게 쓰세요.",
                        ],
                        "risk_flags": ["proof_weak", "cta_weak"],
                    }
                return {
                    "approved": True,
                    "verdict": "proof와 CTA가 충분히 강화됐습니다.",
                    "benchmark_fit_score": 5,
                    "claim_safety_score": 5,
                    "shootability_score": 4,
                    "script_alignment_score": 5,
                    "cta_clarity_score": 5,
                    "corrective_actions": [],
                    "risk_flags": [],
                }
            if prompt_name == "generation_repair_prompt":
                return {
                    "filming_guide": {
                        "meta": {"target_duration_sec": 20},
                        "production_specs": {
                            "target_cps": 5.0,
                            "target_silence_ratio": 0.1,
                            "recommended_cut_count": 3,
                            "person_appears": False,
                        },
                        "camera_guide": {"primary_angle": "제품/손", "movement": "fast", "face_instruction": "얼굴 절대 금지"},
                        "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
                        "differentiation": {
                            "inspired_from_reference": "빠른 템포",
                            "unique_to_creator": "proof를 앞당김",
                            "target_audience": "1인가구",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta": "상세페이지 클릭 유도",
                        },
                        "scenes": [
                            {
                                "scene_number": 1,
                                "time_range": "00:00~00:06",
                                "duration_sec": 6,
                                "shot_type": "클로즈업",
                                "camera_action": "빠른 줌인",
                                "subject": "문제 장면",
                                "narration": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "subtitle_text": "꺼내기부터 버겁다",
                                "transition": "hard_cut",
                                "director_note": "문제를 먼저 보여준다",
                            },
                            {
                                "scene_number": 2,
                                "time_range": "00:06~00:13",
                                "duration_sec": 7,
                                "shot_type": "클로즈업",
                                "camera_action": "고정샷 후 하드컷",
                                "subject": "가볍게 들어 올리는 proof 장면",
                                "narration": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "subtitle_text": "초경량 설계",
                                "transition": "hard_cut",
                                "director_note": "proof를 바로 보여준다",
                            },
                            {
                                "scene_number": 3,
                                "time_range": "00:13~00:20",
                                "duration_sec": 7,
                                "shot_type": "미디엄 샷",
                                "camera_action": "고정샷",
                                "subject": "상세페이지 CTA 장면",
                                "narration": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_text": "지금 바로 확인하기",
                                "transition": "hold",
                                "director_note": "CTA를 크게 노출한다",
                            },
                        ],
                    },
                    "script_markdown": (
                        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |\n"
                        "| :--- | :--- | :--- | :--- | :--- |\n"
                        "| 00:00~00:06 | 문제 장면 | 꺼내기부터 버겁다 | 무거운 청소기, 아직도 참고 쓰시나요? | 문제를 먼저 보여준다 |\n"
                        "| 00:06~00:13 | 가볍게 들어 올리는 proof 장면 | 초경량 설계 | 초경량 설계라 바로 꺼내 쓰기 편합니다. | proof를 바로 보여준다 |\n"
                        "| 00:13~00:20 | 상세페이지 CTA 장면 | 지금 바로 확인하기 | 상세페이지에서 지금 바로 확인해 보세요. | CTA를 크게 노출한다 |"
                    ),
                    "repair_summary": "proof와 CTA를 강화했다.",
                }
            raise AssertionError(f"unexpected prompt name: {prompt_name}")

        with patch("src.platform.generation.generation_llm_engine.is_generation_llm_available", return_value=True):
            with patch("src.platform.generation.generation_llm_engine._generate_json", side_effect=fake_generate_json):
                guide, script, review = asyncio.run(
                    maybe_run_generation_quality_loop(
                        job_id="gen-2",
                        filming_guide={
                            "meta": {"target_duration_sec": 20},
                            "production_specs": {
                                "target_cps": 5.0,
                                "target_silence_ratio": 0.1,
                                "recommended_cut_count": 3,
                                "person_appears": False,
                            },
                            "camera_guide": {"primary_angle": "제품/손", "movement": "fast", "face_instruction": "얼굴 절대 금지"},
                            "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
                            "differentiation": {
                                "inspired_from_reference": "빠른 템포",
                                "unique_to_creator": "proof 반영 약함",
                                "target_audience": "1인가구",
                                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                                "cta": "상세페이지 클릭 유도",
                            },
                            "scenes": [
                                {
                                    "scene_number": 1,
                                    "time_range": "00:00~00:06",
                                    "duration_sec": 6,
                                    "shot_type": "클로즈업",
                                    "camera_action": "빠른 줌인",
                                    "subject": "문제 장면",
                                    "narration": "무거운 청소기, 아직도 참고 쓰시나요?",
                                    "subtitle_text": "꺼내기부터 버겁다",
                                    "transition": "hard_cut",
                                    "director_note": "문제를 먼저 보여준다",
                                },
                                {
                                    "scene_number": 2,
                                    "time_range": "00:06~00:13",
                                    "duration_sec": 7,
                                    "shot_type": "클로즈업",
                                    "camera_action": "고정샷 후 하드컷",
                                    "subject": "제품 장면",
                                    "narration": "가볍게 꺼내 바로 씁니다.",
                                    "subtitle_text": "바로 사용",
                                    "transition": "hard_cut",
                                    "director_note": "제품을 보여준다",
                                },
                                {
                                    "scene_number": 3,
                                    "time_range": "00:13~00:20",
                                    "duration_sec": 7,
                                    "shot_type": "미디엄 샷",
                                    "camera_action": "고정샷",
                                    "subject": "마무리 장면",
                                    "narration": "한 번 써보세요.",
                                    "subtitle_text": "한 번 써보세요",
                                    "transition": "hold",
                                    "director_note": "마무리한다",
                                },
                            ],
                        },
                        script_markdown=(
                            "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |\n"
                            "| :--- | :--- | :--- | :--- | :--- |\n"
                            "| 00:00~00:06 | 문제 장면 | 꺼내기부터 버겁다 | 무거운 청소기, 아직도 참고 쓰시나요? | 문제를 먼저 보여준다 |"
                        ),
                        generation_strategy_context={
                            "product_facts": {
                                "product_name": "테스트 청소기",
                                "primary_benefits": ["가볍다"],
                                "proof_points": ["초경량 설계"],
                            },
                            "shot_strategy": {},
                            "claim_safety_report": {},
                            "person_identity_hint": {},
                        },
                        validation_context={
                            "total_cuts": 3,
                            "cps": 5.0,
                            "silence_ratio": 0.1,
                            "face_appears_in_video": False,
                            "video_type": "상품홍보",
                        },
                    )
                )

        self.assertEqual(review_call_count["count"], 2)
        self.assertTrue(review["approved"])
        self.assertEqual(review["repair_count"], 1)
        self.assertEqual(len(review["polish_trace"]), 5)
        self.assertIn("hook 진입을 더 빠르게 정리했습니다.", review["polish_summary"])
        self.assertEqual(guide["scenes"][1]["subject"], "가볍게 들어 올리는 proof 장면")
        self.assertIn("상세페이지에서 지금 바로 확인해 보세요.", script)


if __name__ == "__main__":
    unittest.main()
