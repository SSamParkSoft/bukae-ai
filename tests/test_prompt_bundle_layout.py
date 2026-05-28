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

    def test_pt1_fast_question_prompts_include_target_slot_contract(self):
        for prompt_name in registered_category_prompt_names().values():
            fast_prompt_name = prompt_name["pt1_fast_question"]
            prompt_path = next(PROMPTS_DIR.rglob(f"{fast_prompt_name}.yaml"))
            text = prompt_path.read_text(encoding="utf-8")

            with self.subTest(prompt=fast_prompt_name):
                self.assertIn("target_slots:", text)
                self.assertIn("{target_slots_dump}", text)
                self.assertTrue(
                    "target_slots의 각 slot마다 정확히 1개 질문" in text
                    or "target_slots의 모든 슬롯을 각각 정확히 1개 질문" in text
                )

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
        expected_purposes = [
            "pt1_fast_question",
            "pt1_missing_slot_repair",
            "pt1_text_field_classifier",
            "pt2_micro_question_rewrite",
            "slot_readiness_evaluator",
        ]
        for variant, prompt_by_purpose in registered.items():
            self.assertEqual(sorted(prompt_by_purpose), sorted(expected_purposes))

    def test_non_product_categories_use_shared_pt1_missing_slot_repair_prompt(self):
        registered = registered_category_prompt_names()
        non_product_variants = sorted(set(registered) - {"product_promotion"})

        for variant in non_product_variants:
            with self.subTest(variant=variant):
                self.assertEqual(
                    registered[variant]["pt1_missing_slot_repair"],
                    "pt1_missing_slot_repair_prompt",
                )
                self.assertEqual(
                    resolve_category_prompt_name(variant.upper(), "pt1_missing_slot_repair", raw_variant=variant),
                    "pt1_missing_slot_repair_prompt",
                )

    def test_frontend_categories_resolve_distinct_prompt_variants(self):
        self.assertEqual(
            resolve_category_prompt_name("INFORMATION", "pt1_fast_question", raw_variant="information"),
            "information_pt1_fast_question_prompt",
        )
        self.assertEqual(
            resolve_category_prompt_name("INFORMATION", "pt1_missing_slot_repair", raw_variant="information"),
            "pt1_missing_slot_repair_prompt",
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
        self.assertTrue(
            (PROMPTS_DIR / "generation" / "shared" / "generation_filming_guide_duration_repair_prompt.yaml").exists()
        )
        self.assertTrue(
            (PROMPTS_DIR / "generation" / "shared" / "reference_template_preparation_prompt.yaml").exists()
        )


if __name__ == "__main__":
    unittest.main()
