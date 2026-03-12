import unittest

from src.agent.nodes.interviewer_node import (
    _PHASE3_CONFIRM_QUESTION,
    _build_brief_review_question,
    _build_claim_safety_question,
    _build_phase0_purpose_question,
    _build_phase1_batch_question,
    _build_phase1_product_question,
    _build_phase2_product_detail_question,
    _determine_dialogue_step,
)


class InterviewerNodeTest(unittest.TestCase):
    def test_build_phase1_batch_question_only_mentions_requested_slots(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["face_plan", "target_duration_sec", "target_audience"],
            decision_cards=[],
        )

        self.assertIn("얼굴 노출 여부부터 정할게요", question)
        self.assertNotIn("나레이션 방식", question)

    def test_build_phase1_batch_question_supports_core_message_first(self):
        question = _build_phase1_batch_question(
            video_type="미분류",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["core_message"],
            decision_cards=[],
        )

        self.assertIn("무엇을 말해야 하는지", question)
        self.assertIn("핵심 메시지", question)

    def test_build_phase1_batch_question_uses_product_aware_opening_for_first_turn(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=True,
            target_slots=["target_duration_sec"],
            decision_cards=[],
        )

        self.assertTrue(question.startswith("상품 정보는 확인했어요."))
        self.assertIn("영상 길이부터 정할게요", question)

    def test_phase3_confirm_question_is_exact_fixed_text(self):
        self.assertEqual(
            _PHASE3_CONFIRM_QUESTION,
            "거의 다 왔어요. 꼭 넣고 싶은 내용이 있으면 말해 주세요. "
            "없으면 '없어요'나 '충분해요'라고 답해 주세요.",
        )

    def test_build_phase1_product_question_requests_product_foundation(self):
        question = _build_phase1_product_question(["product_name", "core_message"], [])

        self.assertIn("어떤 상품인지 정확히 알아야 해요", question)
        self.assertIn("상품 이름이나 제품 종류", question)

    def test_build_phase1_product_question_only_mentions_requested_slots(self):
        question = _build_phase1_product_question(["core_message"], [])

        self.assertIn("한 줄 메시지를 잡을게요", question)
        self.assertIn("기억하게 만들 포인트", question)

    def test_build_phase2_product_detail_question_requests_problem_and_proof(self):
        question = _build_phase2_product_detail_question(["product_problem", "product_proof", "cta_intent"], [])

        self.assertIn("해결하는 불편부터 분명히 할게요", question)
        self.assertIn("가장 답답해하는 순간", question)

    def test_build_phase2_product_detail_question_only_mentions_requested_slots(self):
        question = _build_phase2_product_detail_question(["cta_intent"], [])

        self.assertNotIn("한 번에 알려주세요", question)
        self.assertIn("마지막 행동도 정할게요", question)

    def test_question_builders_use_decision_card_reason(self):
        question = _build_phase1_product_question(
            ["product_name"],
            [{"slot": "product_name", "why_needed": "상품명을 알아야 레퍼런스 문법을 실제 제품에 맞춰 이식할 수 있습니다."}],
        )

        self.assertIn("레퍼런스 문법", question)

    def test_build_claim_safety_question_prefers_report_question(self):
        question = _build_claim_safety_question(
            {"question": "실제 기능인지, 콘셉트 표현인지 먼저 알려주세요."}
        )

        self.assertEqual(question, "실제 기능인지, 콘셉트 표현인지 먼저 알려주세요.")

    def test_build_phase0_purpose_question_uses_conservative_reference_prompt(self):
        question = _build_phase0_purpose_question(
            benchmark_dna={"reference_risk_level": "high"},
            person_identity_hint={"status": "medium"},
        )

        self.assertIn("공인이나 연설형 문법", question)

    def test_determine_dialogue_step_prefers_brief_review_when_brief_ready(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem"],
            filled_slots={
                "product_name": "무선 청소기",
                "target_duration_sec": 30,
                "target_audience": "20대 자취생",
                "core_message": "먼지 비움이 쉬움",
                "product_problem": "먼지 비울 때 손이 더러워짐",
            },
            decision_cards=[],
            open_decisions=[],
            creative_brief={"video_type": "상품홍보", "core_message": "먼지 비움이 쉬움"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "brief_review")
        self.assertEqual(slots, [])

    def test_determine_dialogue_step_keeps_product_foundation_before_brief_review(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem"],
            filled_slots={
                "target_duration_sec": 30,
                "target_audience": "40~60대 주부",
            },
            decision_cards=[{"slot": "product_name", "goal": "상품 이름을 확정한다."}],
            open_decisions=[{"slot": "product_name"}, {"slot": "core_message"}],
            creative_brief={"video_type": "상품홍보"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["product_name"])

    def test_determine_dialogue_step_requires_product_detail_before_brief_review(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem", "product_proof"],
            filled_slots={
                "product_name": "태양열 청소기",
                "target_duration_sec": 40,
                "target_audience": "40~60대 주부",
                "core_message": "72시간 자동 충전",
            },
            decision_cards=[{"slot": "product_problem", "goal": "해결하는 문제를 확정한다."}],
            open_decisions=[{"slot": "product_problem"}, {"slot": "product_proof"}],
            creative_brief={"video_type": "상품홍보", "core_message": "72시간 자동 충전"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase2_product_detail")
        self.assertEqual(slots, ["product_problem"])

    def test_determine_dialogue_step_prioritizes_claim_safety(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "core_message"],
            filled_slots={"product_name": "로봇청소기"},
            decision_cards=[],
            open_decisions=[],
            creative_brief={"video_type": "상품홍보"},
            brief_review_done=False,
            claim_safety_report={"status": "clarify", "risky_claims": ["핵융합"]},
        )

        self.assertEqual(mode, "claim_safety")
        self.assertEqual(slots, [])

    def test_determine_dialogue_step_uses_style_preference_for_phase0(self):
        mode, slots = _determine_dialogue_step(
            video_type="미분류",
            required_slots=["target_duration_sec", "target_audience", "style_preference"],
            filled_slots={},
            decision_cards=[],
            open_decisions=[{"slot": "style_preference"}],
            creative_brief={},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase0_purpose")
        self.assertEqual(slots, ["style_preference"])

    def test_determine_dialogue_step_moves_past_phase0_when_style_preference_is_filled(self):
        mode, slots = _determine_dialogue_step(
            video_type="미분류",
            required_slots=["target_duration_sec", "target_audience", "core_message", "style_preference"],
            filled_slots={"style_preference": "편집 구조만 참고"},
            decision_cards=[],
            open_decisions=[{"slot": "core_message"}],
            creative_brief={},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase1_batch")
        self.assertEqual(slots, ["core_message"])

    def test_build_brief_review_question_includes_summary_and_confirmation(self):
        question = _build_brief_review_question(
            creative_brief={
                "video_type": "상품홍보",
                "lead_angle": "문제 제기 -> 해결",
                "target_audience": "20대 자취생",
            },
            creative_brief_review={
                "confirmed_summary": "- 영상 유형: 상품홍보\n- 타겟 시청자: 20대 자취생",
                "proposed_summary": "문제 제기 뒤 해결책으로 빠르게 수렴하는 방향",
                "pending_summary": "CTA 한 줄만 더 확인하면 돼요.",
            },
            candidate_angles=["문제 제기 -> 해결", "전/후 비교"],
            decision_cards=[{"slot": "cta_intent", "goal": "마지막 행동 유도를 확정한다."}],
            open_decisions=[{"slot": "cta_intent"}],
        )

        self.assertIn("이렇게 정리했어요", question)
        self.assertIn("제가 추천하는 방향", question)
        self.assertIn("CTA 한 줄만 더 확인", question)
        self.assertIn("이대로 진행", question)
        self.assertNotIn("cta_intent", question)


if __name__ == "__main__":
    unittest.main()
