import unittest

from src.platform.generation.generation_context_compactor import (
    build_generation_context_pack,
    compact_generation_filming_guide,
    compact_script_markdown,
)


class GenerationContextCompactorTest(unittest.TestCase):
    def test_build_generation_context_pack_preserves_contracts_and_grounded_facts(self):
        strategy_context = {
            "video_type": "상품홍보",
            "target_audience_hint": "보관 공간이 좁은 1인 가구",
            "core_message_hint": "3초 폴딩과 초경량",
            "cta_hint": "상세페이지에서 가격 확인",
            "product_facts": {
                "product_name": "레스포 에피소드 20",
                "primary_benefits": ["초경량", "접이식 프레임"],
                "proof_points": ["3초 폴딩 시연"],
                "reference_url": "https://example.com/product",
            },
            "grounded_fact_pack": {
                "facts": [{"claim": "2026년형 모델", "source_url": "https://example.com"}],
            },
            "benchmark_breakdown": {
                "scenes": [
                    {"role": "hook", "visual_summary": "빠른 폴딩", "subtitle_summary": "3초 컷"},
                    {"role": "cta", "visual_summary": "상세페이지", "subtitle_summary": "가격 확인"},
                ]
            },
            "claim_safety_report": {"risk_level": "low"},
            "reference_transfer": {
                "reference_usage_mode": "structure_transfer",
                "reference_scene_count": 2,
                "silent_gap_beats": [{"beat_id": "silent_gap_after_scene_1"}],
            },
        }
        validation_context = {
            "total_cuts": 8,
            "cps": 4.5,
            "silence_ratio": 0.1,
            "face_appears_in_video": True,
            "face_exposure_plan": "얼굴 포함 직접 출연",
            "video_type": "상품홍보",
            "reference_transfer": {
                "reference_usage_mode": "structure_transfer",
                "reference_scene_count": 2,
            },
        }
        filming_guide = {
            "production_specs": {"recommended_cut_count": 8},
            "planning_blueprint": {
                "storyboard_rewrite_plan": [
                    {"beat_id": "beat_01_hook", "spoken_intent": "놀라움", "subtitle_intent": "3초 컷"}
                ],
                "script_blueprint": {"cta_variants": ["상세페이지에서 확인"]},
                "filming_guide_blueprint": {"must_capture_shots": ["폴딩 클로즈업"]},
            },
            "scenes": [{"scene_number": 1, "scene_role": "hook"}],
        }

        pack = build_generation_context_pack(
            generation_strategy_context=strategy_context,
            validation_context=validation_context,
            filming_guide=filming_guide,
            script_markdown="| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |",
        )

        self.assertEqual(pack["benchmark_contract"]["total_cuts"], 8)
        self.assertFalse(pack["benchmark_contract"]["face_restricted"])
        self.assertEqual(pack["user_intent_pack"]["target_audience"], "보관 공간이 좁은 1인 가구")
        self.assertEqual(pack["grounded_fact_pack"]["status"], "available")
        self.assertEqual(pack["user_intent_pack"]["reference_usage_mode"], "structure_transfer")
        self.assertEqual(
            pack["benchmark_contract"]["reference_transfer"]["reference_usage_mode"],
            "structure_transfer",
        )
        self.assertEqual(
            pack["benchmark_story_pattern"]["reference_transfer"]["reference_scene_count"],
            2,
        )
        self.assertEqual(pack["planning_contract"]["storyboard_rewrite_plan"][0]["beat_id"], "beat_01_hook")
        self.assertGreater(pack["meta"]["final_pack_chars"], 0)
        self.assertLess(pack["meta"]["final_pack_chars"], 20000)

    def test_build_generation_context_pack_strips_silent_gap_strategy_without_structure_transfer_gaps(self):
        base_strategy_context = {
            "filled_slots": {"silent_gap_strategy": "무음 유지"},
            "reference_transfer": {
                "reference_usage_mode": "structure_transfer",
                "reference_scene_count": 2,
                "silent_gap_beats": [],
                "has_meaningful_silent_gaps": False,
            },
        }
        validation_context = {"video_type": "상품홍보"}
        filming_guide = {
            "production_specs": {},
            "planning_blueprint": {},
            "scenes": [{"scene_number": 1, "subject": "제품"}],
        }

        no_gap_pack = build_generation_context_pack(
            generation_strategy_context=base_strategy_context,
            validation_context=validation_context,
            filming_guide=filming_guide,
            script_markdown="| 타임라인 |",
        )
        gap_pack = build_generation_context_pack(
            generation_strategy_context={
                **base_strategy_context,
                "reference_transfer": {
                    "reference_usage_mode": "structure_transfer",
                    "reference_scene_count": 2,
                    "silent_gap_beats": [{"beat_id": "silent_gap_after_scene_1"}],
                    "has_meaningful_silent_gaps": True,
                },
            },
            validation_context=validation_context,
            filming_guide=filming_guide,
            script_markdown="| 타임라인 |",
        )
        inspiration_pack = build_generation_context_pack(
            generation_strategy_context={
                **base_strategy_context,
                "reference_transfer": {
                    "reference_usage_mode": "inspiration_only",
                    "silent_gap_beats": [{"beat_id": "silent_gap_after_scene_1"}],
                    "has_meaningful_silent_gaps": True,
                },
            },
            validation_context=validation_context,
            filming_guide=filming_guide,
            script_markdown="| 타임라인 |",
        )

        self.assertNotIn("silent_gap_strategy", no_gap_pack["user_intent_pack"])
        self.assertNotIn("silent_gap_strategy", inspiration_pack["user_intent_pack"])
        self.assertEqual(gap_pack["user_intent_pack"]["silent_gap_strategy"], "무음 유지")

    def test_compact_generation_filming_guide_keeps_scene_validation_fields(self):
        guide = {
            "meta": {"target_duration_sec": 30, "aspect_ratio": "9:16", "narration_type": "직접녹음"},
            "production_specs": {
                "target_cps": 4.5,
                "target_silence_ratio": 0.1,
                "recommended_cut_count": 2,
                "person_appears": True,
            },
            "camera_guide": {"primary_angle": "미디엄", "movement": "고정", "face_instruction": "얼굴 포함"},
            "differentiation": {"target_audience": "1인 가구", "core_message": "편리함", "cta": "확인"},
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "duration_sec": 15,
                    "subject": "폴딩 장면",
                    "camera_action": "줌인",
                    "director_note": "빠르게 보여준다",
                },
                {
                    "scene_number": 2,
                    "scene_role": "cta",
                    "duration_sec": 15,
                    "subject": "상세페이지",
                    "camera_action": "고정",
                    "director_note": "가격 확인 유도",
                },
            ],
        }

        compacted = compact_generation_filming_guide(guide)

        self.assertEqual(compacted["production_specs"]["recommended_cut_count"], 2)
        self.assertEqual(compacted["scenes"][0]["scene_number"], 1)
        self.assertEqual(compacted["scenes"][0]["camera_action"], "줌인")
        self.assertEqual(compacted["differentiation"]["cta"], "확인")

    def test_compact_script_markdown_keeps_table_header_and_edges(self):
        rows = [
            "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ] + [
            f"| 00:{index:02d} | 화면 {index} | 자막 {index} | 나레이션 {index} | 지시 {index} |"
            for index in range(20)
        ]
        compacted = compact_script_markdown("\n".join(rows), max_chars=700)

        self.assertIn("| 타임라인 |", compacted)
        self.assertIn("| ... | ... | ... | ... | ... |", compacted)
        self.assertIn("화면 0", compacted)
        self.assertIn("화면 19", compacted)
        self.assertLessEqual(len(compacted), 700)


if __name__ == "__main__":
    unittest.main()
