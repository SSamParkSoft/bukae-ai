import unittest

from src.platform.planning.pt2_question_selector import select_pt2_detail_questions


def _ready_slots(overrides=None):
    slots = {
        slot: {"score": 3, "reason": "ok"}
        for slot in (
            "core_subject",
            "target_audience",
            "viewer_problem",
            "main_benefit",
            "proof_source",
            "cta_goal",
            "benchmark_transfer_intent",
            "production_constraints",
        )
    }
    slots.update(overrides or {})
    return slots


class Pt2QuestionSelectorTest(unittest.TestCase):
    def test_selects_highest_priority_blocking_gap(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=[],
            blocking_slots={"main_benefit", "proof_source"},
            weak_slots=set(),
            slot_readiness=_ready_slots({
                "proof_source": {"score": 1, "reason": "proof is missing"},
                "main_benefit": {"score": 1, "reason": "benefit is generic"},
            }),
            answer_counts={},
            max_questions_per_slot=2,
        )

        self.assertEqual(exhausted, [])
        self.assertEqual(gaps[0]["slot"], "proof_source")
        self.assertEqual(gaps[0]["severity"], "blocking")
        self.assertIn("믿게 만들", gaps[0]["question"])

    def test_exhausts_slot_after_two_pt2_answers(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=[],
            blocking_slots={"proof_source"},
            weak_slots=set(),
            slot_readiness=_ready_slots({
                "proof_source": {"score": 1, "reason": "proof is still vague"},
            }),
            answer_counts={"proof_source": 2},
            max_questions_per_slot=2,
        )

        self.assertEqual(gaps, [])
        self.assertEqual(exhausted, ["proof_source"])


if __name__ == "__main__":
    unittest.main()
