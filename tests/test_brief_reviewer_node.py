import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.agent.nodes.brief_reviewer_node import review_creative_brief_node
from src.agent.nodes.interviewer_node import _build_brief_review_question


class BriefReviewerNodeTest(unittest.TestCase):
    def test_review_creative_brief_node_returns_structured_review(self):
        state = {
            "job_id": "job-123",
            "video_type": "상품홍보",
            "creative_brief": {
                "video_type": "상품홍보",
                "target_audience": "20대 자취생",
                "core_message": "먼지 비움이 쉬운 청소기",
            },
            "candidate_angles": ["문제 제기 -> 해결"],
            "benchmark_dna": {"hook_model": "문제 제기형 훅"},
            "analysis_evidence_summary": {"headline": "빠른 컷과 강한 훅"},
            "filled_slots": {"target_duration_sec": 30},
            "open_decisions": [],
            "product_info": {"client_request": "청소기 홍보"},
        }

        with patch(
            "src.agent.nodes.brief_reviewer_node.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "confirmed_summary": "- 영상 유형: 상품홍보\n- 타겟 시청자: 20대 자취생",
                    "proposed_summary": "불편함을 먼저 던지고 해결책으로 수렴하는 방향",
                    "pending_summary": "CTA 한 줄만 마지막으로 확인하면 돼요.",
                    "final_angle": "불편함을 먼저 던지고 해결책으로 수렴",
                    "hook_line": "이거 아직도 이렇게 비우세요?",
                    "tone_direction": "빠르고 비교형",
                    "audience_frame": "20대 자취생",
                    "core_promise": "먼지 비움이 쉬운 청소 루틴",
                    "shot_focus": "제품 사용 장면과 먼지통 비움 클로즈업",
                    "differentiation_note": "레퍼런스보다 더 생활 밀착형 문제 상황을 강조",
                    "must_keep_signals": ["빠른 컷", "문제 제기형 훅"],
                    "risk_checks": ["제품명이 빠지지 않게", "CTA가 약해지지 않게"],
                }
            ),
        ):
            result = asyncio.run(review_creative_brief_node(state))

        self.assertTrue(result["brief_reviewer_done"])
        self.assertIn("confirmed_summary", result["creative_brief_review"])
        self.assertEqual(result["creative_brief_review"]["final_angle"], "불편함을 먼저 던지고 해결책으로 수렴")
        self.assertEqual(result["trace_log"][0]["event_type"], "BRIEF_REVIEWER_RESULT")

    def test_review_creative_brief_node_skips_without_brief(self):
        result = asyncio.run(review_creative_brief_node({"job_id": "job-123", "creative_brief": {}}))

        self.assertEqual(result["creative_brief_review"], {})
        self.assertFalse(result["brief_reviewer_done"])

    def test_build_brief_review_question_includes_product_facts_summary(self):
        question = _build_brief_review_question(
            creative_brief={"video_type": "상품홍보", "core_message": "자동 먼지 비움"},
            creative_brief_review={"confirmed_summary": "- 영상 유형: 상품홍보"},
            candidate_angles=["문제 제기 -> 해결"],
            decision_cards=[],
            open_decisions=[],
            product_facts={
                "product_name": "CleanBot R7 Pro",
                "primary_benefits": ["자동 먼지 비움"],
                "problem_statement": "배터리가 빨리 꺼지는 불편",
                "proof_points": ["20% 할인"],
                "cta_goal": "구매 유도",
            },
        )

        self.assertIn("- 상품: CleanBot R7 Pro", question)
        self.assertIn("- 핵심 장점: 자동 먼지 비움", question)
        self.assertIn("- 해결하는 문제: 배터리가 빨리 꺼지는 불편", question)


if __name__ == "__main__":
    unittest.main()
