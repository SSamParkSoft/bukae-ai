import unittest

from src.agent.nodes.claim_safety_node import assess_claim_safety_node, resolve_claim_safety_answer


class ClaimSafetyNodeTest(unittest.TestCase):
    def test_assess_claim_safety_flags_impossible_claim(self):
        result = assess_claim_safety_node(
            {
                "job_id": "job-123",
                "filled_slots": {"core_message": "핵융합 발전으로 72시간 충전되는 청소기"},
                "product_info": {},
                "chat_history": [],
            }
        )

        report = result["claim_safety_report"]
        self.assertEqual(report["status"], "clarify")
        self.assertIn("핵융합", report["risky_claims"])
        self.assertEqual(report["claim_type"], "impossible_function")
        self.assertEqual(report["risk_level"], "high")

    def test_assess_claim_safety_keeps_resolved_report_for_same_claim(self):
        result = assess_claim_safety_node(
            {
                "job_id": "job-123",
                "filled_slots": {"core_message": "핵융합 발전으로 72시간 충전되는 청소기"},
                "product_info": {},
                "chat_history": [],
                "claim_safety_report": {
                    "status": "resolved",
                    "resolution": "concept_only",
                    "risky_claims": ["핵융합"],
                },
            }
        )

        report = result["claim_safety_report"]
        self.assertEqual(report["status"], "resolved")
        self.assertEqual(report["resolution"], "concept_only")

    def test_assess_claim_safety_flags_exaggerated_claim(self):
        result = assess_claim_safety_node(
            {
                "job_id": "job-123",
                "filled_slots": {"core_message": "평생 배터리 걱정 없는 청소기"},
                "product_info": {},
                "chat_history": [],
            }
        )

        report = result["claim_safety_report"]
        self.assertEqual(report["claim_type"], "exaggerated_marketing")
        self.assertEqual(report["risk_level"], "medium")

    def test_resolve_claim_safety_answer_marks_concept_only(self):
        report = resolve_claim_safety_answer(
            {"status": "clarify", "risky_claims": ["핵융합"]},
            "그건 실제 기능이 아니라 콘셉트 과장 표현이야",
        )

        self.assertEqual(report["status"], "resolved")
        self.assertEqual(report["resolution"], "concept_only")
        self.assertEqual(report["risk_level"], "low")

    def test_resolve_claim_safety_answer_blocks_unverified_real_claim(self):
        report = resolve_claim_safety_answer(
            {"status": "clarify", "risky_claims": ["핵융합"]},
            "실제로 되는 진짜 기능이야",
        )

        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["resolution"], "unsupported_real_claim")
        self.assertEqual(report["risk_level"], "high")


if __name__ == "__main__":
    unittest.main()
