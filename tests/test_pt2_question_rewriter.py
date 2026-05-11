import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.planning.pt2_question_rewriter import rewrite_pt2_detail_question


class Pt2QuestionRewriterTest(unittest.TestCase):
    def test_rewrites_template_question_with_recent_answer_context(self):
        async_mock = AsyncMock(
            return_value={
                "question": (
                    "이 레퍼런스의 성공 구조는 실제 사용 장면으로 성능을 먼저 믿게 만드는 방식입니다. "
                    "이걸 테스트 로봇청소기에 적용하려면, 어떤 증명 장면이 가장 현실적인가요?"
                ),
                "title": "보여줄 증명 장면",
                "reference_insight": "근거 장면이 선명해야 광고처럼 보이지 않습니다.",
                "reference_application": "레퍼런스의 화면 근거 구조를 로봇청소기 사용 장면으로 변환합니다.",
                "reason_why_asked": "이 답변은 중반 proof 컷과 자막 근거로 쓰입니다.",
                "response_type": "single_select_with_custom",
                "options": [
                    {
                        "id": "a",
                        "label": "반려동물 털 흡입 전후",
                        "value": "반려동물 털 흡입 전후 비교",
                        "description": "레퍼런스처럼 눈에 보이는 변화로 성능을 믿게 만듭니다.",
                    },
                    {
                        "id": "b",
                        "label": "소파 아래 먼지 제거",
                        "value": "소파 아래 먼지를 제거하는 장면",
                        "description": "일상 문제를 실제 사용 장면으로 증명합니다.",
                    },
                    {
                        "id": "c",
                        "label": "자동 먼지 비움",
                        "value": "자동 먼지 비움 클로즈업",
                        "description": "가장 차별적인 기능을 시각적으로 확인시킵니다.",
                    },
                ],
                "allow_custom": True,
                "custom_placeholder": "직접 보여줄 수 있는 증명 장면을 입력하세요",
            }
        )

        with patch("src.platform.planning.pt2_question_rewriter.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt2_question_rewriter.llm_client.load_prompt",
            return_value={
                "system_instruction": "sys",
                "prompt_template": (
                    "selected_gap:{selected_gap_dump}\n"
                    "current_slot_value:{current_slot_value_dump}\n"
                    "slot_readiness:{slot_readiness_dump}\n"
                    "planning_readiness:{planning_readiness_dump}\n"
                    "recent_pt2_messages:{recent_pt2_messages_dump}\n"
                    "product_context:{product_context_dump}\n"
                    "benchmark_compact:{benchmark_compact_dump}"
                ),
            },
        ), patch(
            "src.platform.planning.pt2_question_rewriter.llm_client.generate_json_structured_async",
            async_mock,
        ):
            result = asyncio.run(
                rewrite_pt2_detail_question(
                    context={
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {"product_name": "테스트 로봇청소기"},
                        "messages": [
                            {
                                "role": "user",
                                "message_type": "free_text",
                                "content": "반려동물 털 흡입 장면은 찍을 수 있어요.",
                                "payload": {
                                    "event_type": "pt2_answer",
                                    "answer_source": "planning_pt2",
                                    "slot_key": "proof_source",
                                },
                            }
                        ],
                    },
                    state={
                        "filled_slots": {"proof_source": "실제 사용 장면"},
                        "slot_readiness": {"proof_source": {"score": 1, "reason": "too vague"}},
                        "planning_readiness": {"blocking_slots": ["proof_source"]},
                    },
                    detail_gap_state={"remaining_gap_count": 1},
                    next_question={
                        "slot": "proof_source",
                        "severity": "blocking",
                        "score": 1,
                        "question": "그 장점을 믿게 만들 실제 장면, 비교, 수치, 후기 중 무엇을 보여줄 수 있는지 구체적으로 알려주세요.",
                        "reference_insight": "근거 장면이 있어야 광고처럼 보이지 않습니다.",
                        "reason": "proof is missing concrete scene",
                    },
                )
            )

        self.assertEqual(result["slot"], "proof_source")
        self.assertIn("이 레퍼런스의 성공 구조는", result["question"])
        self.assertEqual(result["response_type"], "single_select_with_custom")
        self.assertEqual(len(result["options"]), 3)
        self.assertTrue(result["allow_custom"])
        self.assertEqual(result["question_source"], "llm_rewrite")
        self.assertEqual(result["reason_why_asked"], "이 답변은 중반 proof 컷과 자막 근거로 쓰입니다.")
        self.assertEqual(async_mock.await_count, 1)

    def test_fails_when_llm_unavailable(self):
        with patch("src.platform.planning.pt2_question_rewriter.is_planning_llm_available", return_value=False):
            with self.assertRaises(RuntimeError):
                asyncio.run(
                    rewrite_pt2_detail_question(
                        context={},
                        state={},
                        detail_gap_state={},
                        next_question={"slot": "proof_source", "question": "기본 질문입니다."},
                    )
                )


if __name__ == "__main__":
    unittest.main()
