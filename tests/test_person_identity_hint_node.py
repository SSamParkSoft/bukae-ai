import unittest

from src.agent.nodes.person_identity_hint_node import infer_person_identity_hint_node


class PersonIdentityHintNodeTest(unittest.TestCase):
    def test_infers_public_figure_hint_from_ocr_and_summary(self):
        result = infer_person_identity_hint_node(
            {
                "job_id": "job-1",
                "skeleton_data": {
                    "gemini_vision_analysis": {
                        "core_summary": "윤석열 대통령 연설 장면을 재구성한 영상입니다.",
                    },
                    "text_metrics": {"detected_texts": ["윤석열 대통령 다시 출마할까요?"]},
                },
                "product_info": {},
            }
        )

        report = result["person_identity_hint"]
        self.assertIn(report["status"], {"medium", "high"})
        self.assertEqual(report["candidate_name"], "윤석열")
        self.assertEqual(report["role"], "대통령")
        self.assertIn("관련 장면으로 보일 가능성", report["safe_phrase"])

    def test_returns_none_when_no_public_figure_signal_exists(self):
        result = infer_person_identity_hint_node(
            {
                "job_id": "job-2",
                "skeleton_data": {
                    "gemini_vision_analysis": {"core_summary": "일상 브이로그입니다."},
                    "text_metrics": {"detected_texts": ["오늘의 청소 루틴"]},
                },
                "product_info": {},
            }
        )

        self.assertEqual(result["person_identity_hint"]["status"], "none")


if __name__ == "__main__":
    unittest.main()
