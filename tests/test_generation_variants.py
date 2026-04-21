import unittest

from src.platform.generation.generation_variants import (
    apply_generation_variant_profile,
    build_generation_variant_specs,
    generation_variant_default_score,
    generation_variant_score,
)


class GenerationVariantsTest(unittest.TestCase):
    def test_build_generation_variant_specs_prioritizes_requested_mode(self):
        specs = build_generation_variant_specs(
            {
                "generationMode": "proof_explore",
                "variantCount": 3,
            }
        )

        self.assertEqual(len(specs), 3)
        self.assertEqual(specs[0]["variant_id"], "proof_push")
        self.assertEqual(specs[0]["priority"], 1)

    def test_apply_generation_variant_profile_updates_proof_variant(self):
        context = {
            "projectBrief": {
                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                "storyboard_rewrite_plan": [
                    {
                        "beat_id": "beat_1_hook",
                        "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                        "subtitle_intent": "꺼내기도 버거운 청소기",
                        "reference_dimensions": ["hook_idea"],
                    },
                    {
                        "beat_id": "beat_2_demo",
                        "spoken_intent": "이제는 가볍게 꺼내 바로 씁니다.",
                        "subtitle_intent": "가볍게 꺼내 바로 사용",
                        "reference_dimensions": ["demo"],
                    },
                    {
                        "beat_id": "beat_3_proof",
                        "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                        "subtitle_intent": "초경량 설계",
                        "proof_insertion": "초경량 설계",
                        "reference_dimensions": ["proof"],
                    },
                ],
                "filming_guide_blueprint": {},
                "script_blueprint": {
                    "beat_script_outline": [
                        {"spoken_intent": "hook", "subtitle_intent": "hook"},
                        {"spoken_intent": "demo", "subtitle_intent": "demo"},
                        {"spoken_intent": "proof", "subtitle_intent": "proof"},
                    ]
                },
            },
            "productFactSheet": {
                "proof_points": ["초경량 설계"],
            },
            "adaptationRules": {
                "selection_policy": {"priority_dimensions": ["proof", "cta"]},
            },
        }

        updated = apply_generation_variant_profile(
            context,
            {"variant_id": "proof_push", "title": "근거 선행형", "focus": "proof-forward", "priority": 1},
        )

        storyboard = updated["projectBrief"]["storyboard_rewrite_plan"]
        self.assertEqual(updated["projectBrief"]["core_message"], "초경량 설계")
        self.assertEqual(storyboard[1]["proof_insertion"], "초경량 설계")
        self.assertIn("proof", storyboard[1]["reference_dimensions"])
        self.assertEqual(updated["adaptationRules"]["generation_variant_focus"]["variant_id"], "proof_push")

    def test_generation_variant_score_prefers_review_and_audit(self):
        score = generation_variant_score(
            {
                "benchmark_fit_score": 4,
                "claim_safety_score": 5,
                "shootability_score": 4,
                "script_alignment_score": 4,
                "cta_clarity_score": 5,
                "approved": True,
            },
            2,
            output_audit_report={"audit_score": 0.9},
        )

        self.assertGreater(score, generation_variant_default_score(2))


if __name__ == "__main__":
    unittest.main()
