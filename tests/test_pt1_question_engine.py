import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.pt1_question_engine import (
    build_benchmark_compact_context,
    build_fast_pt1_question_result,
    build_product_promotion_slot_state,
    generate_pt1_questions_once,
)


class FastPt1QuestionEngineTest(unittest.TestCase):
    def test_slot_state_prioritizes_product_promotion_missing_slots(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {
                    "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                    "target_duration_sec": 30,
                    "shoot_environment": "거실 사용 장면 촬영 가능",
                },
                "messages": [],
            }
        )

        self.assertEqual(state["readiness_level"], "INSUFFICIENT")
        self.assertIn("target_audience", state["priority_slots"])
        self.assertIn("viewer_problem", state["priority_slots"])
        self.assertIn("cta_goal", state["blocking_slots"])
        self.assertEqual(state["slot_status"]["core_subject"], "usable")

    def test_slot_state_applies_pt1_answers_without_control_messages(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {
                    "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                    "target_duration_sec": 30,
                },
                "messages": [
                    {
                        "message_type": "slot_answer",
                        "content": "타겟 시청자: 1인가구",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "target_audience",
                            "selected_option_value": "청소 시간이 부족한 1인가구",
                        },
                    },
                    {
                        "message_type": "workspace_entered",
                        "content": "잘못 흡수되면 안 됨",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "viewer_problem",
                            "selected_option_value": "잘못 흡수되면 안 됨",
                        },
                    },
                ],
            }
        )

        self.assertEqual(state["filled_slots"]["target_audience"], "청소 시간이 부족한 1인가구")
        self.assertNotEqual(state["filled_slots"].get("viewer_problem"), "잘못 흡수되면 안 됨")

    def test_generate_pt1_questions_uses_fallback_when_llm_unavailable(self):
        questions = asyncio.run(
            generate_pt1_questions_once(
                user_intake={"core_material": "로봇청소기"},
                slot_state={
                    "filled_slots": {"core_subject": "로봇청소기"},
                    "missing_slots": ["target_audience", "viewer_problem"],
                    "priority_slots": ["target_audience", "viewer_problem"],
                    "blocking_slots": ["target_audience", "viewer_problem"],
                    "slot_status": {},
                    "readiness_level": "INSUFFICIENT",
                },
                benchmark_compact={},
                allow_llm=False,
            )
        )

        self.assertEqual([item["slotKey"] for item in questions], ["target_audience", "viewer_problem"])
        self.assertTrue(questions[0]["options"])

    def test_generate_pt1_questions_normalizes_single_llm_call(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_target_audience",
                        "slot_key": "target_audience",
                        "title": "누구에게 먼저 팔까요?",
                        "question": "이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
                        "reference_insight": "레퍼런스는 특정 선택 실수를 찌릅니다.",
                        "reason_why_asked": "훅 문장에 쓰입니다.",
                        "options": [
                            {"id": "a", "label": "청소 시간이 부족한 1인가구", "value": "청소 시간이 부족한 1인가구"},
                            {"id": "b", "label": "반려동물 털이 고민인 사람", "value": "반려동물 털이 고민인 사람"},
                        ],
                    }
                ]
            }
        )
        with patch("src.platform.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {"core_subject": "로봇청소기"},
                        "missing_slots": ["target_audience"],
                        "priority_slots": ["target_audience"],
                        "blocking_slots": ["target_audience"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )

        self.assertEqual(questions[0]["slotKey"], "target_audience")
        self.assertEqual(questions[0]["source"], "llm")
        self.assertEqual(async_mock.await_count, 1)

    def test_build_fast_pt1_question_result_returns_planning_contract(self):
        result = asyncio.run(
            build_fast_pt1_question_result(
                {
                    "projectId": "project-1",
                    "planningSessionId": "planning-1",
                    "category": "PRODUCT_PROMOTION",
                    "productFactSheet": {
                        "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                        "target_duration_sec": 30,
                    },
                    "benchmarkProfile": {
                        "hook_summary": "TOP2 문제 지적형 훅",
                    },
                },
                allow_llm=False,
            )
        )

        self.assertEqual(result["planningMode"], "pt1_fast")
        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertFalse(result["readyForApproval"])
        self.assertTrue(result["clarifyingQuestions"])
        self.assertIn("readiness_level", result["canonicalSlotState"])
        self.assertEqual(result["sourceType"], "fast_pt1_questions")

    def test_fast_pt1_returns_no_more_priority_questions_when_draftable(self):
        result = asyncio.run(
            build_fast_pt1_question_result(
                {
                    "projectId": "project-2",
                    "planningSessionId": "planning-2",
                    "category": "PRODUCT_PROMOTION",
                    "productFactSheet": {
                        "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                        "target_duration_sec": 30,
                        "shoot_environment": "거실 사용 장면 촬영 가능",
                    },
                    "messages": [
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "target_audience",
                                "selected_option_value": "청소 시간이 부족한 1인가구",
                            },
                        },
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "viewer_problem",
                                "selected_option_value": "청소를 자주 미루는 불편",
                            },
                        },
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "main_benefit",
                                "selected_option_value": "자동으로 먼지를 관리하는 편리함",
                            },
                        },
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "cta_goal",
                                "selected_option_value": "제품 상세페이지 방문",
                            },
                        },
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "benchmark_transfer_intent",
                                "selected_option_value": "잘못된 선택을 지적하는 방식으로 시작",
                            },
                        },
                        {
                            "message_type": "slot_answer",
                            "payload": {
                                "answer_source": "planning_pt1",
                                "slot_key": "proof_source",
                                "selected_option_value": "실제 사용 장면",
                            },
                        },
                    ],
                },
                allow_llm=False,
            )
        )

        self.assertEqual(result["canonicalSlotState"]["readiness_level"], "ACTIONABLE")
        self.assertEqual(result["clarifyingQuestions"], [])

    def test_benchmark_compact_uses_existing_summary(self):
        compact = build_benchmark_compact_context(
            {
                "benchmarkProfile": {
                    "hook_summary": "TOP2로 문제를 먼저 지적",
                    "editing_summary": "빠른 컷과 큰 자막",
                },
                "analysisRawPayload": {
                    "normalized_analysis_tabs": {
                        "structure": {
                            "overview": "문제 제기 후 근거를 제시",
                        }
                    }
                },
            }
        )

        self.assertEqual(compact["hook_pattern"], "TOP2로 문제를 먼저 지적")
        self.assertEqual(compact["story_pattern"], "문제 제기 후 근거를 제시")
        self.assertEqual(compact["editing_pattern"], "빠른 컷과 큰 자막")


if __name__ == "__main__":
    unittest.main()
