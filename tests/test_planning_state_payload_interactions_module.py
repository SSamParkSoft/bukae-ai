import unittest
from types import SimpleNamespace

from src.platform.planning.planning_state_payload_interactions import (
    _build_candidate_angle_cards,
    _build_clarifying_questions,
    _build_planning_decision_cards,
    _build_planning_messages,
    _build_planning_summary,
)


def _factory(**kwargs):
    return SimpleNamespace(**kwargs)


class PlanningStatePayloadInteractionsModuleTest(unittest.TestCase):
    def test_build_candidate_angle_cards_produces_fallback_when_missing(self):
        cards = _build_candidate_angle_cards(
            {
                "benchmark_dna": {"hook_model": "problem_first"},
                "creative_brief": {"target_audience": "20대"},
                "candidate_angles": [],
            },
            candidate_angle_factory=_factory,
        )

        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].angle_id, "angle_1")
        self.assertTrue(cards[0].recommended)

    def test_build_decision_cards_and_questions_respect_slot_labels(self):
        state = {
            "filled_slots": {"cta_intent": "상세페이지 클릭 유도"},
            "category": "PRODUCT_PROMOTION",
            "decision_cards": [
                {
                    "decision_id": "decision:cta",
                    "slot": "cta_intent",
                    "goal": "CTA 확정",
                    "why_needed": "행동 유도 강도를 정해야 합니다.",
                    "status": "suggested",
                }
            ],
            "current_question": "CTA를 좀 더 직접적으로 갈지 결정해 주세요.",
            "current_target_slots": ["cta_intent"],
            "open_decisions": [
                {"slot": "tone", "question": "톤은 더 생활형으로 갈까요?", "reason": "말투 정리 필요"}
            ],
        }

        cards = _build_planning_decision_cards(
            state,
            decision_card_factory=_factory,
            decision_option_factory=_factory,
        )
        questions = _build_clarifying_questions(
            state,
            clarifying_question_factory=_factory,
        )

        self.assertEqual(cards[0].title, "마지막 행동 유도")
        self.assertEqual(cards[0].recommended_option_id, "cta_intent:keep")
        self.assertEqual(questions[0].question_id, "q_cta_intent")
        self.assertEqual(questions[0].question_type, "single_select_with_custom")
        self.assertGreaterEqual(len(questions[0].options), 4)
        self.assertEqual(questions[1].question_id, "q_tone")

    def test_build_messages_and_summary_fall_back_cleanly(self):
        messages = _build_planning_messages(
            {"product_info": {"client_request": "무선 청소기 홍보"}},
            message_factory=_factory,
        )
        summary = _build_planning_summary(
            {"creative_brief_review": {}},
            updated_brief=SimpleNamespace(
                target_audience="20~30대 1인가구",
                core_message="가볍게 꺼내 바로 쓰는 청소 경험",
                hook_direction="문제 제기형",
                cta_direction="상세페이지 클릭 유도",
            ),
            planning_artifacts=SimpleNamespace(
                winning_angle={"title": "문제 제기 후 해결 전환"},
                approval_blockers=["CTA 확정 필요"],
            ),
            ready_for_approval=False,
        )

        self.assertEqual(messages[0].content, "무선 청소기 홍보")
        self.assertIn("CTA 확정 필요", summary)


if __name__ == "__main__":
    unittest.main()
