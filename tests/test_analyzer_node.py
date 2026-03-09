import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.analyzer_node import analyze_gap_node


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
        self.assertEqual(result["missing_gaps"], ["타겟", "길이", "CTA", "스타일"])
        self.assertTrue(result["is_final_confirm_done"])


if __name__ == "__main__":
    unittest.main()
