import unittest

from src.platform.evaluation.evaluation_fixture_sets import (
    build_evaluation_fixture_contexts,
    evaluation_fixture_set_ids,
    get_evaluation_fixture_set,
)


class EvaluationFixtureSetsTest(unittest.TestCase):
    def test_get_default_evaluation_fixture_set_contains_all_three_core_fixtures(self):
        fixture_set = get_evaluation_fixture_set()

        self.assertEqual(fixture_set["set_id"], "core-regression")
        self.assertEqual(fixture_set["fixture_count"], 3)
        self.assertEqual(
            [item["fixture_id"] for item in fixture_set["fixtures"]],
            [
                "product-hook-proof-fastcut",
                "testimonial-demo-cta",
                "talking-head-problem-solution",
            ],
        )

    def test_build_evaluation_fixture_contexts_returns_fixture_requests(self):
        contexts = build_evaluation_fixture_contexts("planning-smoke", project_id_prefix="qa")

        self.assertEqual(len(contexts), 2)
        self.assertEqual(contexts[0]["projectId"], "qa-planning-smoke-1")
        self.assertTrue(contexts[0]["normalizedSourceUrl"].startswith("fixture://"))
        self.assertEqual(contexts[0]["platformType"], "FIXTURE")
        self.assertIn("evaluationSetId", contexts[0])
        self.assertIn("evaluationFocus", contexts[0])

    def test_unknown_evaluation_fixture_set_raises_clear_error(self):
        with self.assertRaises(ValueError):
            get_evaluation_fixture_set("missing-suite")

    def test_evaluation_fixture_set_ids_are_stable(self):
        self.assertEqual(evaluation_fixture_set_ids(), ["core-regression", "planning-smoke"])


if __name__ == "__main__":
    unittest.main()
