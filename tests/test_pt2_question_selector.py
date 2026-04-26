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

    def test_does_not_reask_usable_proof_after_pt2_answer(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["proof_source"],
            blocking_slots=set(),
            weak_slots={"proof_source"},
            slot_readiness=_ready_slots({
                "proof_source": {"score": 2, "reason": "proof scene is usable but could be more directed"},
            }),
            answer_counts={"proof_source": 1},
            filled_slots={
                "proof_source": "식탁 아래 가루를 단 한 번 왕복으로 흡입해 완벽 제거하는 전후 비교",
            },
            max_questions_per_slot=2,
        )

        self.assertEqual(gaps, [])
        self.assertEqual(exhausted, [])

    def test_treats_shootable_proof_as_enough_for_production_constraints(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["production_constraints"],
            blocking_slots=set(),
            weak_slots={"production_constraints"},
            slot_readiness=_ready_slots({
                "proof_source": {"score": 3, "reason": "식탁 아래 가루 흡입 전후 비교 장면이 있음"},
                "production_constraints": {"score": 1, "reason": "촬영 구도 정보는 없음"},
            }),
            answer_counts={"proof_source": 1},
            filled_slots={
                "proof_source": "식탁 아래 가루를 단 한 번 왕복으로 흡입해 완벽 제거하는 장면",
            },
            max_questions_per_slot=2,
        )

        self.assertEqual(gaps, [])
        self.assertEqual(exhausted, [])


if __name__ == "__main__":
    unittest.main()
