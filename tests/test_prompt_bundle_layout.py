from __future__ import annotations

import unittest
from pathlib import Path

from src.agent.prompt_registry import registered_category_prompt_names, resolve_category_prompt_name
from src.domain.category_profiles import PRODUCT_PROMOTION


PROMPTS_DIR = Path("src/agent/prompts")


class PromptBundleLayoutTest(unittest.TestCase):
    def test_no_yaml_files_live_at_prompt_root(self):
        root_yaml_files = sorted(path.name for path in PROMPTS_DIR.glob("*.yaml"))

        self.assertEqual(root_yaml_files, [])

    def test_prompt_filenames_are_globally_unique(self):
        prompt_files = sorted(PROMPTS_DIR.rglob("*.yaml"))
        filenames = [path.name for path in prompt_files]

        self.assertEqual(len(filenames), len(set(filenames)))

    def test_product_promotion_prompts_are_category_scoped(self):
        prompt_files = sorted(
            path.name
            for path in (PROMPTS_DIR / "planning" / "categories" / "product_promotion").glob("*.yaml")
        )

        self.assertEqual(
            prompt_files,
            [
                "product_promotion_pt1_fast_question_prompt.yaml",
                "product_promotion_pt1_missing_slot_repair_prompt.yaml",
                "product_promotion_pt1_text_field_classifier_prompt.yaml",
                "product_promotion_pt2_micro_question_rewrite_prompt.yaml",
                "product_promotion_slot_readiness_evaluator_prompt.yaml",
            ],
        )

    def test_category_prompt_registry_points_to_existing_prompt_files(self):
        prompt_files = {path.stem for path in PROMPTS_DIR.rglob("*.yaml")}

        for prompt_by_purpose in registered_category_prompt_names().values():
            for prompt_name in prompt_by_purpose.values():
                self.assertIn(prompt_name, prompt_files)

    def test_product_promotion_prompt_purposes_are_explicit(self):
        self.assertEqual(
            resolve_category_prompt_name(PRODUCT_PROMOTION, "pt1_fast_question"),
            "product_promotion_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name(PRODUCT_PROMOTION, "pt1_fast_question", raw_variant="product-promo"),
            "product_promotion_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name(PRODUCT_PROMOTION, "pt1_missing_slot_repair"),
            "product_promotion_pt1_missing_slot_repair_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name(PRODUCT_PROMOTION, "slot_readiness_evaluator"),
            "product_promotion_slot_readiness_evaluator_prompt",
        )

    def test_frontend_category_variants_have_prompt_bundles_registered(self):
        registered = registered_category_prompt_names()
        self.assertEqual(
            sorted(registered),
            [
                "challenge_meme",
                "daily_vlog",
                "information",
                "interview_talk",
                "product_promotion",
                "review",
                "self_narrative",
                "tutorial",
            ],
        )
        base_purposes = [
            "pt1_fast_question",
            "pt1_text_field_classifier",
            "pt2_micro_question_rewrite",
            "slot_readiness_evaluator",
        ]
        for variant, prompt_by_purpose in registered.items():
            expected = list(base_purposes)
            if variant == "product_promotion":
                expected.append("pt1_missing_slot_repair")
            self.assertEqual(sorted(prompt_by_purpose), sorted(expected))

    def test_frontend_categories_resolve_distinct_prompt_variants(self):
        self.assertEqual(
            resolve_category_prompt_name("INFORMATION", "pt1_fast_question", raw_variant="information"),
            "information_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name("TUTORIAL", "pt1_fast_question", raw_variant="tutorial"),
            "tutorial_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name("SELF_NARRATIVE", "pt1_fast_question", raw_variant="self-narrative"),
            "self_narrative_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name("INTERVIEW_TALK", "pt1_fast_question", raw_variant="interview-talk"),
            "interview_talk_pt1_fast_question_prompt",
        )

    def test_shared_generation_prompt_is_not_category_scoped(self):
        self.assertTrue(
            (PROMPTS_DIR / "generation" / "shared" / "generation_filming_guide_prompt.yaml").exists()
        )


if __name__ == "__main__":
    unittest.main()
