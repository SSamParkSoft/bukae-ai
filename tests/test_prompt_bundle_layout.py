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

    def test_category_prompt_registry_points_to_existing_prompt_files(self):
        prompt_files = {path.stem for path in PROMPTS_DIR.rglob("*.yaml")}

        for prompt_by_purpose in registered_category_prompt_names().values():
            for prompt_name in prompt_by_purpose.values():
                self.assertIn(prompt_name, prompt_files)

    def test_category_prompt_registry_only_supports_readiness(self):
        registered = registered_category_prompt_names()
        self.assertTrue(registered)
        for prompt_by_purpose in registered.values():
            self.assertEqual(list(prompt_by_purpose), ["slot_readiness_evaluator"])

        with self.assertRaises(KeyError):
            resolve_category_prompt_name(PRODUCT_PROMOTION, "pt1_fast_question")
        self.assertEqual(
            resolve_category_prompt_name(PRODUCT_PROMOTION, "slot_readiness_evaluator"),
            "product_promotion_slot_readiness_evaluator_prompt",
        )

    def test_readiness_prompts_exist_for_all_category_variants(self):
        expected_variants = {
            "challenge_meme",
            "daily_vlog",
            "information",
            "interview_talk",
            "product_promotion",
            "review",
            "self_narrative",
            "tutorial",
        }
        registered = registered_category_prompt_names()
        self.assertEqual(set(registered), expected_variants)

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
