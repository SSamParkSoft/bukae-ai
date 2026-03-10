import unittest

from src.agent.nodes.interviewer_node import (
    _PHASE3_CONFIRM_QUESTION,
    _build_brief_review_question,
    _build_phase1_batch_question,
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

    def test_determine_dialogue_step_prefers_brief_review_when_brief_ready(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["target_duration_sec", "target_audience", "core_message"],
            filled_slots={
                "target_duration_sec": 30,
                "target_audience": "20대 자취생",
                "core_message": "먼지 비움이 쉬움",
            },
            open_decisions=[],
            creative_brief={"video_type": "상품홍보", "core_message": "먼지 비움이 쉬움"},
            brief_review_done=False,
        )

        self.assertEqual(mode, "brief_review")
        self.assertEqual(slots, [])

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
