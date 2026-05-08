import unittest

from src.platform.planning.pt2_detail_gap_engine import build_pt2_detail_gap_state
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
        self.assertIn("증명할 실제 장면", gaps[0]["question"])

    def test_keeps_asking_same_slot_when_repeated_answers_are_still_insufficient(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=[],
            blocking_slots={"proof_source"},
            weak_slots=set(),
            slot_readiness=_ready_slots({
                "proof_source": {"score": 1, "reason": "proof is still vague"},
            }),
            answer_counts={"proof_source": 2},
        )

        self.assertEqual(exhausted, [])
        self.assertEqual(gaps[0]["slot"], "proof_source")
        self.assertEqual(gaps[0]["answer_count"], 2)

    def test_does_not_reask_usable_proof_after_pt2_answer(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["proof_source"],
            blocking_slots=set(),
            weak_slots={"proof_source"},
            slot_readiness=_ready_slots({
                "proof_source": {"score": 3, "reason": "proof scene is usable but could be more directed"},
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

    def test_does_not_reask_usable_pt2_answer_even_when_marked_blocking(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["main_benefit"],
            blocking_slots={"main_benefit"},
            weak_slots=set(),
            slot_readiness=_ready_slots({
                "main_benefit": {
                    "score": 3,
                    "reason": "소파 아래처럼 손이 안 닿는 곳을 편하게 청소한다는 효익은 usable",
                },
            }),
            answer_counts={"main_benefit": 1},
            filled_slots={
                "proof_source": "소파 아래 먼지를 흡입하는 장면",
                "main_benefit": "손도 잘 안 닿는 곳이니까 아주 편하지",
            },
            max_questions_per_slot=2,
        )

        self.assertEqual(gaps, [])
        self.assertEqual(exhausted, [])

    def test_prioritizes_target_or_cta_after_core_scene_is_actionable(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["target_audience", "cta_goal"],
            blocking_slots={"target_audience", "cta_goal", "viewer_problem", "main_benefit"},
            weak_slots=set(),
            slot_readiness=_ready_slots({
                "proof_source": {"score": 3, "reason": "소파 아래 먼지 흡입 장면이 촬영 가능"},
                "viewer_problem": {"score": 3, "reason": "손이 안 닿는 곳의 먼지가 번거롭다는 문제"},
                "main_benefit": {"score": 3, "reason": "편하게 청소한다는 효익"},
                "target_audience": {"score": 1, "reason": "귀찮은 사람들은 너무 넓음"},
                "cta_goal": {"score": 0, "reason": "행동 유도 없음"},
            }),
            answer_counts={
                "proof_source": 1,
                "viewer_problem": 1,
                "main_benefit": 1,
            },
            filled_slots={
                "proof_source": "소파 아래 먼지를 흡입하는 장면",
                "viewer_problem": "손도 잘 안 닿는 곳이라 직접 청소하기 번거로움",
                "main_benefit": "아주 편함",
            },
            max_questions_per_slot=2,
        )

        self.assertEqual(exhausted, [])
        self.assertEqual(gaps[0]["slot"], "target_audience")
        self.assertIn("어떤 상황", gaps[0]["question"])

    def test_detail_gap_sufficient_when_filming_guide_ready_without_blockers(self):
        state = build_pt2_detail_gap_state(
            canonical_slot_state={
                "missing_slots": ["core_subject"],
                "filled_slots": {
                    "proof_source": "머리카락 흡입 데모",
                    "target_audience": "바쁜 직장인",
                },
            },
            slot_readiness=_ready_slots({
                "core_subject": {"score": 1, "reason": "상품군만 있음"},
            }),
            planning_readiness={
                "can_generate_filming_guide": True,
                "blocking_slots": [],
                "weak_slots": ["core_subject"],
            },
            pt2_answer_counts={
                "proof_source": 1,
                "main_benefit": 1,
                "viewer_problem": 1,
                "target_audience": 1,
                "cta_goal": 1,
                "benchmark_transfer_intent": 1,
            },
        )

        self.assertTrue(state["is_sufficient"])
        self.assertEqual(state["remaining_gap_count"], 0)
        self.assertIsNone(state["next_question"])
        self.assertEqual(state["completion_reason"], "filming_guide_ready_without_blocking_slots")

    def test_score_one_non_blocking_slot_is_not_promoted_to_blocking(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["core_subject"],
            blocking_slots=set(),
            weak_slots={"core_subject"},
            slot_readiness=_ready_slots({
                "core_subject": {"score": 1, "reason": "상품군만 있음"},
            }),
            answer_counts={},
            max_questions_per_slot=2,
        )

        self.assertEqual(exhausted, [])
        self.assertEqual(gaps[0]["slot"], "core_subject")
        self.assertEqual(gaps[0]["severity"], "weak")

    def test_does_not_ask_usable_benchmark_transfer_after_pt2_answer(self):
        gaps, exhausted = select_pt2_detail_questions(
            missing_slots=["benchmark_transfer_intent"],
            blocking_slots=set(),
            weak_slots={"benchmark_transfer_intent"},
            slot_readiness=_ready_slots({
                "benchmark_transfer_intent": {
                    "score": 3,
                    "reason": "정보전달 중심 스타일을 적용할 수 있음",
                },
            }),
            answer_counts={"benchmark_transfer_intent": 1},
            filled_slots={
                "benchmark_transfer_intent": "자막과 내레이션 중심의 정보 전달",
                "style_preference": "text_driven, dense_voiceover",
            },
            max_questions_per_slot=2,
        )

        self.assertEqual(gaps, [])
        self.assertEqual(exhausted, [])


if __name__ == "__main__":
    unittest.main()
