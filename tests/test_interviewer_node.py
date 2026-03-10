import unittest

from src.agent.nodes.interviewer_node import (
    _PHASE3_CONFIRM_QUESTION,
    _build_brief_review_question,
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
        )

        self.assertIn("① 얼굴을 직접 보여주실 건가요?", question)
        self.assertIn("② 목표 길이는 몇 초로 할까요? (15~60초)", question)
        self.assertIn("③ 이 영상은 어떤 분들에게 가장 잘 맞을까요?", question)
        self.assertNotIn("나레이션은 직접 녹음할까요", question)

    def test_build_phase1_batch_question_uses_product_aware_opening_for_first_turn(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=True,
            target_slots=["target_duration_sec"],
        )

        self.assertTrue(question.startswith("상품 정보 확인했어요."))
        self.assertIn("① 목표 길이는 몇 초로 할까요? (15~60초)", question)

    def test_phase3_confirm_question_is_exact_fixed_text(self):
        self.assertEqual(
            _PHASE3_CONFIRM_QUESTION,
            "거의 다 왔어요. 마지막으로 꼭 넣고 싶은 내용이 있나요? "
            "없으면 '없어요'나 '충분해요'라고 답해 주세요.",
        )

    def test_build_phase1_product_question_requests_product_foundation(self):
        question = _build_phase1_product_question()

        self.assertIn("상품홍보로 방향을 잡았어요.", question)
        self.assertIn("상품이나 서비스 이름", question)
        self.assertIn("상세페이지나 참고 링크", question)
        self.assertIn("핵심 장점", question)

    def test_build_phase2_product_detail_question_requests_problem_and_proof(self):
        question = _build_phase2_product_detail_question()

        self.assertIn("해결하는 가장 큰 불편", question)
        self.assertIn("믿을 만한 근거", question)
        self.assertIn("유도하고 싶은 행동", question)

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
            open_decisions=[],
            creative_brief={"video_type": "상품홍보", "core_message": "먼지 비움이 쉬움"},
            brief_review_done=False,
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
            open_decisions=[{"slot": "product_name"}, {"slot": "core_message"}],
            creative_brief={"video_type": "상품홍보"},
            brief_review_done=False,
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["product_name", "core_message"])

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
            open_decisions=[{"slot": "product_problem"}, {"slot": "product_proof"}],
            creative_brief={"video_type": "상품홍보", "core_message": "72시간 자동 충전"},
            brief_review_done=False,
        )

        self.assertEqual(mode, "phase2_product_detail")
        self.assertEqual(slots, ["product_problem", "product_proof"])

    def test_build_brief_review_question_includes_summary_and_confirmation(self):
        question = _build_brief_review_question(
            creative_brief={
                "video_type": "상품홍보",
                "lead_angle": "문제 제기 -> 해결",
                "target_audience": "20대 자취생",
            },
            candidate_angles=["문제 제기 -> 해결", "전/후 비교"],
            open_decisions=[{"slot": "cta_intent"}],
        )

        self.assertIn("이렇게 이해했어요", question)
        self.assertIn("추천 기획 각도", question)
        self.assertIn("이대로 진행", question)


if __name__ == "__main__":
    unittest.main()
