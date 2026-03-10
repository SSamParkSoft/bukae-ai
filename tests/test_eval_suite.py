import unittest

from src.agent.eval_suite import EVAL_SCENARIOS, summarize_eval_inventory


class EvalSuiteTest(unittest.TestCase):
    def test_eval_suite_has_expected_inventory(self):
        summary = summarize_eval_inventory()
        self.assertEqual(summary["상품홍보"], 15)
        self.assertEqual(summary["브이로그"], 5)
        self.assertEqual(summary["정보/리뷰"], 5)
        self.assertEqual(summary["과장/허위 claim"], 5)
        self.assertEqual(len(EVAL_SCENARIOS), 30)

    def test_eval_suite_ids_are_unique(self):
        ids = [scenario["id"] for scenario in EVAL_SCENARIOS]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
