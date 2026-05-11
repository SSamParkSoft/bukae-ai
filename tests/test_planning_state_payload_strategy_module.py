import unittest
from types import SimpleNamespace

from src.platform.planning.planning_state_payload_strategy import (
    _build_angle_scorecard,
    _build_reference_dimension_cards,
    _build_selection_policy,
)


def _card_factory(**kwargs):
    return SimpleNamespace(**kwargs)


def _angle_score_factory(**kwargs):
    return SimpleNamespace(**kwargs)


class PlanningStatePayloadStrategyModuleTest(unittest.TestCase):
    def setUp(self):
        self.state = {
            "product_facts": {
                "product_name": "에어슬림 무선 청소기",
                "proof_points": ["초경량 설계"],
            },
            "benchmark_dna": {
                "hook_model": "problem_first",
                "edit_rhythm": "fast",
                "subtitle_style": "keyword_punch",
                "subtitle_density": "high",
                "story_arc": ["hook", "problem", "proof", "cta"],
            },
            "reference_selection": {
                "selected_dimensions": ["hook_idea", "edit_pace", "proof", "cta"],
                "selection_notes": "훅과 proof는 강하게 참고하되 자막 문구는 그대로 따라하지 않기",
                "preferred_dimensions": ["hook_idea", "proof", "cta"],
                "avoided_dimensions": ["subtitle_style"],
                "dimension_priorities": {"hook_idea": 1, "proof": 2, "cta": 3, "edit_pace": 5},
                "dimension_strengths": {"hook_idea": "high", "proof": "high", "cta": "medium"},
            },
            "filled_slots": {
                "target_duration_sec": 25,
                "face_plan": "얼굴 노출",
                "narration_type": "AI_TTS",
            },
        }
        self.updated_brief = SimpleNamespace(
            target_audience="20~30대 1인가구",
            core_message="가볍게 꺼내 바로 쓰는 청소 경험",
            hook_direction="문제 제기형",
            tone_direction="생활 밀착형",
            cta_direction="상세페이지 클릭 유도",
            editing_direction="fast",
        )

    def test_build_reference_dimension_cards_orders_by_priority(self):
        cards = _build_reference_dimension_cards(
            self.state,
            updated_brief=self.updated_brief,
            reference_dimension_card_factory=_card_factory,
        )

        self.assertEqual(
            [card.dimension_id for card in cards],
            ["hook_idea", "proof", "cta", "edit_pace"],
        )
        proof_card = next(card for card in cards if card.dimension_id == "proof")
        self.assertIn("초경량 설계", proof_card.evidence)
        self.assertEqual(cards[0].label, "훅 아이디어")

    def test_build_selection_policy_uses_sorted_priority_dimensions(self):
        cards = _build_reference_dimension_cards(
            self.state,
            updated_brief=self.updated_brief,
            reference_dimension_card_factory=_card_factory,
        )

        policy = _build_selection_policy(
            self.state,
            updated_brief=self.updated_brief,
            reference_dimension_cards=cards,
        )

        self.assertEqual(policy["priority_dimensions"], ["hook_idea", "proof", "cta", "edit_pace"])
        self.assertTrue(policy["borrow_rules"])
        self.assertIn("가볍게 꺼내 바로 쓰는 청소 경험", policy["transfer_principle"])

    def test_build_angle_scorecard_picks_stronger_problem_proof_angle(self):
        cards = _build_reference_dimension_cards(
            self.state,
            updated_brief=self.updated_brief,
            reference_dimension_card_factory=_card_factory,
        )
        candidate_angles = [
            SimpleNamespace(angle_id="angle_1", title="문제 데모형", summary="문제 제기 후 proof 데모"),
            SimpleNamespace(angle_id="angle_2", title="감성 브랜딩형", summary="감성 중심 분위기 전달"),
        ]

        scorecard, winning_angle = _build_angle_scorecard(
            self.state,
            updated_brief=self.updated_brief,
            candidate_angles=candidate_angles,
            reference_dimension_cards=cards,
            angle_score_factory=_angle_score_factory,
        )

        self.assertEqual(winning_angle["angle_id"], "angle_1")
        self.assertGreaterEqual(scorecard[0].overall, scorecard[1].overall)
        self.assertEqual(scorecard[0].scores["selection_fidelity"], 0.88)


if __name__ == "__main__":
    unittest.main()
