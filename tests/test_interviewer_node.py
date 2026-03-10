import unittest

from src.agent.nodes.interviewer_node import _build_phase1_batch_question


class InterviewerNodeTest(unittest.TestCase):
    def test_build_phase1_batch_question_only_mentions_requested_slots(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["face_plan", "target_duration_sec", "target_audience"],
        )

        self.assertIn("① 벤치마킹 영상처럼 직접 얼굴을 보여주시면서 상품을 소개하실 계획이 있으신가요?", question)
        self.assertIn("② 몇 초짜리 숏츠를 목표로 하시나요? (15~60초)", question)
        self.assertIn("③ 이 영상은 주로 어떤 분들(타겟 시청자)에게 가장 잘 어필할까요?", question)
        self.assertNotIn("나레이션은 직접 녹음하시나요", question)

    def test_build_phase1_batch_question_uses_product_aware_opening_for_first_turn(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=True,
            target_slots=["target_duration_sec"],
        )

        self.assertTrue(question.startswith("전달해주신 상품 정보를 확인했습니다!"))
        self.assertIn("① 몇 초짜리 숏츠를 목표로 하시나요? (15~60초)", question)


if __name__ == "__main__":
    unittest.main()
