import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.analyzer_node import analyze_gap_node, delta_plan_node


class AnalyzerNodeTest(unittest.TestCase):
    def test_analyzer_normalizes_video_type_and_limits_duplicate_gaps(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.0},
                "content_classification": {"voice_type": "human_voice"},
                "benchmark_profile": {},
            },
            "product_info": {"client_request": "상품 소개"},
            "chat_history": [],
            "filled_slots": {},
            "trace_log": [],
            "is_final_confirm_done": True,
        }

        with patch(
            "src.agent.nodes.analyzer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "reasoning": "테스트",
                    "video_analysis_summary": "요약",
                    "missing_gaps": ["타겟", "타겟", "길이", "CTA", "스타일", "추가"],
                    "is_final_confirm_done": False,
                    "video_type": "알수없음",
                    "required_slots": ["target_audience", "target_duration_sec", "cta_intent"],
                    "interview_strategy": "짧게 묻기",
                }
            ),
        ), patch("src.utils.status_logger.status_logger.push_log"):
            result = asyncio.run(analyze_gap_node(state))

        self.assertEqual(result["video_type"], "미분류")
        self.assertGreaterEqual(len(result["missing_gaps"]), 1)
        self.assertTrue(result["is_final_confirm_done"])
        self.assertIn("benchmark_dna", result)
        self.assertIn("creative_brief", result)
        self.assertIn("candidate_angles", result)
        self.assertIn("planning_input_payload", result)
        self.assertIn("planning_output_payload", result)
        self.assertEqual(result["planning_status"], "WAITING_FOR_USER")
        self.assertIsInstance(result["open_decisions"], list)
        self.assertIsInstance(result["decision_cards"], list)
        open_decision_slots = [decision["slot"] for decision in result["open_decisions"]]
        self.assertGreaterEqual(len(open_decision_slots), 1)

    def test_analyzer_infers_delegated_target_audience_into_brief(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {"pacing_cluster": "fast_hook", "subtitle_cluster": "text_driven"},
                "gemini_vision_analysis": {"estimated_audience": "20~30대 자취 가구", "hook_strategy": "문제 제기형 훅"},
            },
            "product_info": {"client_request": "청소기 홍보"},
            "chat_history": [{"role": "user", "content": "타겟은 네가 정해줘"}],
            "filled_slots": {"target_duration_sec": 30},
            "slot_preferences": {"target_audience": {"decision_mode": "agent_suggested", "raw_answer": "네가 정해줘"}},
            "trace_log": [],
            "is_final_confirm_done": False,
        }

        with patch(
            "src.agent.nodes.analyzer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "reasoning": "테스트",
                    "video_analysis_summary": "요약",
                    "missing_gaps": ["타겟", "CTA"],
                    "is_final_confirm_done": False,
                    "video_type": "상품홍보",
                    "required_slots": ["target_audience", "target_duration_sec", "cta_intent"],
                    "interview_strategy": "짧게 묻기",
                }
            ),
        ), patch("src.utils.status_logger.status_logger.push_log"):
            result = asyncio.run(analyze_gap_node(state))

        self.assertEqual(result["filled_slots"]["target_audience"], "20~30대 자취 가구")
        self.assertIn("target_audience", result["creative_brief"])
        self.assertGreaterEqual(len(result["candidate_angles"]), 1)
        self.assertEqual(result["benchmark_dna"]["hook_model"], "문제 제기형 훅")

    def test_analyzer_does_not_leak_placeholder_product_text_into_brief(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {},
                "gemini_vision_analysis": {"hook_strategy": "청소기 먼지통의 불편함을 보여주는 문제 제기"},
            },
            "product_info": {"client_request": "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다."},
            "chat_history": [],
            "filled_slots": {},
            "trace_log": [],
            "is_final_confirm_done": False,
        }

        with patch(
            "src.agent.nodes.analyzer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "reasoning": "테스트",
                    "video_analysis_summary": "요약",
                    "missing_gaps": ["상품명", "핵심 장점"],
                    "is_final_confirm_done": False,
                    "video_type": "상품홍보",
                    "required_slots": ["product_name", "core_message", "target_audience"],
                    "interview_strategy": "짧게 묻기",
                }
            ),
        ), patch("src.utils.status_logger.status_logger.push_log"):
            result = asyncio.run(analyze_gap_node(state))

        self.assertNotIn("아직 상품/서비스", result["creative_brief"]["core_message"])
        self.assertEqual(result["benchmark_dna"]["hook_model"], "문제 제기형 훅")

    def test_analyzer_drops_optional_product_url_when_product_name_exists(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {},
                "gemini_vision_analysis": {"hook_strategy": "문제 제기형 훅"},
            },
            "product_info": {"client_request": "청소기 홍보"},
            "chat_history": [],
            "filled_slots": {"product_name": "무선 로봇청소기"},
            "trace_log": [],
            "is_final_confirm_done": False,
        }

        with patch(
            "src.agent.nodes.analyzer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "reasoning": "테스트",
                    "video_analysis_summary": "요약",
                    "missing_gaps": ["상품명", "핵심 장점"],
                    "is_final_confirm_done": False,
                    "video_type": "상품홍보",
                    "required_slots": ["product_name", "product_url", "core_message", "target_audience"],
                    "interview_strategy": "짧게 묻기",
                }
            ),
        ), patch("src.utils.status_logger.status_logger.push_log"):
            result = asyncio.run(analyze_gap_node(state))

        self.assertIn("product_name", result["required_slots"])
        self.assertIn("core_message", result["required_slots"])
        self.assertNotIn("product_url", result["required_slots"])

    def test_analyzer_preserves_existing_product_name_in_returned_filled_slots(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {},
                "gemini_vision_analysis": {"hook_strategy": "문제 제기형 훅"},
            },
            "product_info": {"client_request": "청소기 홍보"},
            "chat_history": [],
            "filled_slots": {"product_name": "최강 로봇청소기"},
            "trace_log": [],
            "is_final_confirm_done": False,
        }

        with patch(
            "src.agent.nodes.analyzer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "reasoning": "테스트",
                    "video_analysis_summary": "요약",
                    "missing_gaps": ["핵심 장점"],
                    "is_final_confirm_done": False,
                    "video_type": "상품홍보",
                    "required_slots": ["product_name", "core_message", "target_audience"],
                    "interview_strategy": "짧게 묻기",
                }
            ),
        ), patch("src.utils.status_logger.status_logger.push_log"):
            result = asyncio.run(analyze_gap_node(state))

        self.assertEqual(result["filled_slots"]["product_name"], "최강 로봇청소기")

    def test_delta_planner_preserves_existing_product_name_in_returned_filled_slots(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {},
                "gemini_vision_analysis": {"hook_strategy": "문제 제기형 훅"},
            },
            "product_info": {"client_request": "청소기 홍보"},
            "chat_history": [{"role": "assistant", "content": "상품 이름을 알려주세요."}],
            "filled_slots": {"product_name": "최강 로봇청소기"},
            "slot_preferences": {},
            "trace_log": [],
            "video_type": "상품홍보",
            "required_slots": ["product_name", "core_message", "target_audience"],
        }

        result = delta_plan_node(state)

        self.assertEqual(result["filled_slots"]["product_name"], "최강 로봇청소기")
        self.assertNotEqual(result["video_type"], "미분류")

    def test_delta_planner_reopens_slots_requested_in_brief_review_feedback(self):
        state = {
            "job_id": "job-123",
            "skeleton_data": {
                "vision_metrics": {"person_ratio": 0.2},
                "content_classification": {"voice_type": "tts"},
                "benchmark_profile": {},
                "gemini_vision_analysis": {"hook_strategy": "문제 제기형 훅"},
            },
            "product_info": {"client_request": "청소기 홍보"},
            "chat_history": [{"role": "assistant", "content": "브리프 확인"}],
            "filled_slots": {
                "product_name": "클린봇 로봇청소기",
                "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
                "product_problem": "먼지통 비울 때 손이 더 간다",
                "target_audience": "40-50대 주부",
                "target_duration_sec": 30,
            },
            "slot_preferences": {},
            "trace_log": [],
            "video_type": "상품홍보",
            "required_slots": [
                "product_name",
                "core_message",
                "product_problem",
                "target_audience",
                "target_duration_sec",
            ],
            "brief_review_feedback": "타겟은 30대 맞벌이 부부로 바꿔줘",
            "brief_review_feedback_analysis": {
                "normalized_feedback": "타겟은 30대 맞벌이 부부로 바꿔줘",
                "reopened_slots": ["target_audience"],
                "requested_values": {"target_audience": "30대 맞벌이 부부"},
                "resolved_slots": [],
            },
        }

        result = delta_plan_node(state)

        open_decisions_by_slot = {decision["slot"]: decision for decision in result["open_decisions"]}
        decision_cards_by_slot = {card["slot"]: card for card in result["decision_cards"]}

        self.assertIn("target_audience", open_decisions_by_slot)
        self.assertTrue(open_decisions_by_slot["target_audience"]["reopened"])
        self.assertEqual(open_decisions_by_slot["target_audience"]["requested_value"], "30대 맞벌이 부부")
        self.assertIn("30대 맞벌이 부부", open_decisions_by_slot["target_audience"]["reason"])
        self.assertEqual(decision_cards_by_slot["target_audience"]["status"], "open")
        self.assertEqual(result["filled_slots"]["target_audience"], "40-50대 주부")


if __name__ == "__main__":
    unittest.main()
