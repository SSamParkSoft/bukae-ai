import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.shot_strategist_node import build_shot_strategy_node


class ShotStrategistNodeTest(unittest.TestCase):
    def test_build_shot_strategy_node_returns_strategy(self):
        state = {
            "job_id": "job-123",
            "video_type": "상품홍보",
            "creative_brief": {"core_message": "먼지 비움이 쉬운 청소기"},
            "creative_brief_review": {"final_angle": "문제 제기 후 해결"},
            "benchmark_dna": {"hook_model": "문제 제기형 훅"},
            "candidate_angles": ["문제 제기 -> 해결"],
            "analysis_evidence_summary": {"headline": "빠른 컷과 강한 훅"},
            "claim_safety_report": {"status": "ok"},
        }

        with patch(
            "src.agent.nodes.shot_strategist_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "opening_hook": "먼지통 비울 때 손 더러워지죠?",
                    "scene_flow": ["문제", "해결", "근거", "CTA"],
                    "product_focus": "",
                    "proof_points_to_surface": [],
                    "visual_priority": "먼지통 비움과 제품 클로즈업",
                    "proof_insertion": "중반에 핵심 기능과 후기 자막",
                    "cta_timing": "장점 직후 1회",
                    "pacing_note": "빠른 컷과 짧은 자막 유지",
                }
            ),
        ):
            result = asyncio.run(build_shot_strategy_node(state))

        self.assertEqual(result["shot_strategy"]["opening_hook"], "먼지통 비울 때 손 더러워지죠?")
        self.assertIn("먼지 비움이 쉬운 청소기", result["shot_strategy"]["product_focus"])
        self.assertEqual(result["trace_log"][0]["event_type"], "SHOT_STRATEGY_RESULT")


if __name__ == "__main__":
    unittest.main()
