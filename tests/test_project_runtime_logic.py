import unittest

from src.platform.runtime_logic import build_generation_result, build_planning_result


class ProjectRuntimeLogicTest(unittest.TestCase):
    def test_build_planning_result_returns_boundary_payload(self):
        result = build_planning_result(
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "category": "PRODUCT_PROMOTION",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "core_benefits": ["가볍다"],
                    "target_customer": "1인가구",
                    "cta_goal": "상세페이지 클릭 유도",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "target_duration_sec": 20,
                },
                "benchmarkProfile": {
                    "profile_summary": "빠른 템포",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {
                    "hook_model": "problem_first",
                },
                "benchmarkRiskReport": {
                    "risk_items": [],
                },
                "intakeContext": {
                    "raw_input_summary": "상품 홍보 영상",
                },
                "latestBrief": {
                    "project_brief": {
                        "target_audience": "1인가구",
                        "core_message": "가볍게 꺼내 바로 쓰는 경험",
                        "cta_direction": "상세페이지 클릭 유도",
                    }
                },
                "messages": [],
            },
            planning_mode="initial",
            force_ready=False,
        )

        self.assertEqual(result["planningSessionId"], "session-1")
        self.assertTrue(result["candidateAngles"])
        self.assertIn(result["planningStatus"], {"WAITING_FOR_USER", "READY_FOR_APPROVAL"})
        self.assertIn("assistantMessage", result)
        self.assertIsInstance(result["readyForApproval"], bool)

    def test_build_generation_result_returns_guide_and_script(self):
        result = build_generation_result(
            {
                "projectId": "project-1",
                "category": "PRODUCT_PROMOTION",
                "projectBrief": {
                    "hook_direction": "문제 제기형",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "cta_direction": "상세페이지 클릭 유도",
                    "target_audience": "1인가구",
                },
                "adaptationRules": {},
                "riskReport": {
                    "risk_items": [],
                    "claim_risk_level": "low",
                },
                "benchmarkProfile": {
                    "edit_pace": "fast",
                    "narration_mode": "voiceover",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {},
                "analysisRawPayload": {},
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "cta_goal": "상세페이지 클릭 유도",
                    "target_duration_sec": 20,
                },
            }
        )

        self.assertIn("guideContent", result)
        self.assertIn("scriptContent", result)
        self.assertIn("filming_guide", result["guideContent"])
        self.assertTrue(result["scriptContent"].startswith("| 타임라인 |"))


if __name__ == "__main__":
    unittest.main()
