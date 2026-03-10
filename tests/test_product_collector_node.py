import unittest

from src.agent.nodes.product_collector_node import collect_product_facts_node


class ProductCollectorNodeTest(unittest.TestCase):
    def test_collect_product_facts_for_product_promo(self):
        result = collect_product_facts_node(
            {
                "job_id": "job-123",
                "video_type": "상품홍보",
                "filled_slots": {
                    "product_name": "무선 로봇청소기",
                    "core_message": "자동 청소와 긴 배터리",
                    "product_problem": "청소 시간을 아껴줘요",
                    "product_proof": "후기가 좋고 72시간 사용 가능",
                    "cta_intent": "구매",
                    "target_audience": "맞벌이 가정",
                },
                "product_info": {},
            }
        )

        facts = result["product_facts"]
        self.assertEqual(facts["product_name"], "무선 로봇청소기")
        self.assertEqual(facts["category_hint"], "가전/청소")
        self.assertIn("자동 청소와 긴 배터리", facts["primary_benefits"])
        self.assertIn("후기가 좋고 72시간 사용 가능", facts["proof_points"])
        self.assertEqual(facts["cta_goal"], "구매")
        self.assertGreaterEqual(facts["completeness_score"], 0.8)
        self.assertEqual(result["trace_log"][0]["event_type"], "PRODUCT_FACTS_COLLECTED")

    def test_collect_product_facts_skips_non_product_video(self):
        result = collect_product_facts_node(
            {
                "job_id": "job-123",
                "video_type": "일상브이로그",
                "filled_slots": {"product_name": "청소기"},
                "product_info": {},
            }
        )

        self.assertEqual(result["product_facts"], {})


if __name__ == "__main__":
    unittest.main()
