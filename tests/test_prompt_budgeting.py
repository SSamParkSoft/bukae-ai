import json
import unittest

from src.platform.prompt_budgeting import budgeted_json_dump, estimate_json_size


class PromptBudgetingTest(unittest.TestCase):
    def test_estimate_json_size_returns_positive_length(self):
        size = estimate_json_size({"hello": "world"})
        self.assertGreater(size, 0)

    def test_budgeted_json_dump_keeps_small_payload_unchanged(self):
        dumped = budgeted_json_dump(
            prompt_name="planning_reference_forensics_prompt",
            section_name="benchmark_dna_dump",
            payload={"hook_model": "problem_first"},
        )
        self.assertEqual(json.loads(dumped), {"hook_model": "problem_first"})

    def test_budgeted_json_dump_shrinks_large_payload(self):
        payload = {
            "items": [
                {
                    "title": f"title-{index}",
                    "summary": "x" * 1200,
                    "details": ["y" * 500 for _ in range(10)],
                }
                for index in range(12)
            ]
        }
        dumped = budgeted_json_dump(
            prompt_name="planning_blueprint_prompt",
            section_name="latest_generation_feedback_dump",
            payload=payload,
        )

        self.assertLessEqual(len(dumped), 900)
        self.assertIsInstance(json.loads(dumped), dict)

    def test_budgeted_json_dump_uses_explicit_quality_critic_budget(self):
        payload = {"summary": "x" * 5000}
        dumped = budgeted_json_dump(
            prompt_name="planning_quality_critic",
            section_name="revision_focus_dump",
            payload=payload,
        )

        self.assertLessEqual(len(dumped), 700)
        self.assertIsInstance(json.loads(dumped), dict)


if __name__ == "__main__":
    unittest.main()
