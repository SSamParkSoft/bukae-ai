import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.planning import slot_readiness as slot_readiness_module
from src.platform.planning.pt1_question_engine import (
    FastPt1QuestionGenerationError,
    FastPt1TextClassificationError,
    build_benchmark_compact_context,
    build_fast_pt1_question_result,
    build_product_promotion_slot_state,
    classify_direct_text_fields_once,
    generate_pt1_questions_once,
)
from src.platform.planning.slot_readiness import SlotReadinessEvaluationError, evaluate_product_promotion_readiness
from src.platform.planning.category_context import resolve_planning_category_context
from src.utils.settings import settings


def fake_readiness_result(*, core_score=2, can_generate_concept=False, can_generate_filming_guide=False):
    slots = {}
    default_score = 4 if can_generate_filming_guide else 3 if can_generate_concept else 2
    for slot in (
        "core_subject",
        "target_audience",
        "viewer_problem",
        "main_benefit",
        "proof_source",
        "cta_goal",
        "benchmark_transfer_intent",
        "production_constraints",
    ):
        score = core_score if slot == "core_subject" else default_score
        slots[slot] = {
            "slot": slot,
            "label": slot,
            "score": score,
            "level": (
                "sufficient"
                if score == 5
                else "strong"
                if score == 4
                else "usable"
                if score == 3
                else "weak"
                if score == 2
                else "vague"
                if score == 1
                else "missing"
            ),
            "value_preview": "",
            "reason": "test readiness",
            "needs_follow_up": score < 3,
            "follow_up_goal": "",
        }
    hard_blockers = [] if can_generate_concept else ["core_subject"]
    soft_gaps = [] if can_generate_filming_guide else ([] if hard_blockers else ["proof_source"])
    next_action = "proceed" if can_generate_filming_guide else "blocked" if hard_blockers else "ask_one"
    next_question_slot = hard_blockers[0] if hard_blockers else soft_gaps[0] if soft_gaps else ""
    return {
        "slot_readiness": slots,
        "planning_readiness": {
            "level": "guide_ready" if can_generate_filming_guide else "concept_ready" if can_generate_concept else "needs_more_info",
            "overall_score": 70,
            "can_generate_concept": can_generate_concept,
            "can_generate_filming_guide": can_generate_filming_guide,
            "concept_ready": can_generate_concept,
            "guide_ready": can_generate_filming_guide,
            "finalize_ready": can_generate_filming_guide,
            "next_action": next_action,
            "blocking_slots": hard_blockers,
            "weak_slots": soft_gaps,
            "hard_blockers": hard_blockers,
            "soft_gaps": soft_gaps,
            "strong_slots": [],
            "highest_value_question_slot": next_question_slot,
            "next_question": _fake_next_question(next_question_slot) if next_question_slot else {},
            "reason": "test planning readiness",
        },
    }


def _fake_next_question(slot: str):
    return {
        "slot": slot,
        "slot_key": slot,
        "question_id": f"pt2_q_{slot}",
        "question_axis": "proof" if slot == "proof_source" else "subject",
        "title": "추가 확인",
        "question": (
            "이 레퍼런스의 성공 구조는 실제 단서를 먼저 보여줘 판단 기준을 만드는 방식입니다. "
            "이걸 테스트 홍보 대상에 적용하려면, 어떤 방향이 가장 가까운가요?"
        ),
        "reference_insight": "레퍼런스는 선택 기준을 먼저 보여줍니다.",
        "reference_application": "사용자 아이디어에 맞는 선택형 보완 질문으로 변환합니다.",
        "reason_why_asked": "이 답변은 후속 기획 품질을 높이는 데 쓰입니다.",
        "response_type": "single_select_with_custom",
        "options": [
            {"id": "a", "label": "실제 사용 장면", "value": "실제 사용 장면", "description": "실제 화면 근거를 바로 보여준다."},
            {"id": "b", "label": "전후 비교", "value": "전후 비교", "description": "변화를 한눈에 비교하게 한다."},
            {"id": "c", "label": "핵심 기능 클로즈업", "value": "핵심 기능 클로즈업", "description": "주요 증거를 가까이 보여준다."},
        ],
        "allow_custom": True,
        "custom_placeholder": "직접 입력",
        "required": True,
    }


def fake_question(*, slot="target_audience", response_type="single_select_with_custom", fields=None, options=None):
    payload = {
        "questionId": f"q_{slot}",
        "slotKey": slot,
        "title": slot,
        "question": f"{slot} 질문입니다.",
        "referenceInsight": "테스트용 reference insight",
        "reasonWhyAsked": "테스트용 질문 이유",
        "responseType": response_type,
        "fields": list(fields or []),
        "options": list(options or []),
        "allowCustom": response_type != "form",
        "required": True,
        "priority": 1,
        "source": "llm",
    }
    return payload


class FastPt1QuestionEngineTest(unittest.TestCase):
    def test_slot_state_does_not_treat_product_benefit_as_core_message(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {
                    "product_name": "제로소다",
                    "core_problem": "단 음료는 마시고 싶지만 당이 걱정됨",
                    "core_benefits": ["무설탕 탄산음료"],
                    "target_customer": "단 음료를 좋아하는 사람",
                    "cta_goal": "구매 링크 확인",
                    "proof_points": ["얼음컵에 따르는 장면"],
                    "target_duration_sec": 30,
                },
                "messages": [],
            }
        )

        self.assertEqual(state["filled_slots"].get("main_benefit"), "무설탕 탄산음료")
        self.assertNotIn("core_message", state["filled_slots"])
        self.assertIn("core_message", state["missing_slots"])

    def test_structure_transfer_with_silent_gap_adds_pt1_strategy_question(self):
        context = {
            "category": "PRODUCT_PROMOTION",
            "referenceUsageMode": "structure_transfer",
            "productFactSheet": {
                "product_name": "제로소다",
                "core_problem": "단 음료는 마시고 싶지만 당이 걱정됨",
                "core_benefits": ["무설탕 탄산음료"],
                "target_customer": "단 음료를 좋아하는 사람",
                "cta_goal": "구매 링크 확인",
                "proof_points": ["얼음컵에 따르는 장면"],
                "target_duration_sec": 30,
            },
            "analysisRawPayload": {
                "benchmark_scene_transcripts": {
                    "scenes": [
                        {"sceneNumber": 1, "startSec": 0, "endSec": 2, "role": "hook"},
                        {"sceneNumber": 2, "startSec": 3.7, "endSec": 6, "role": "proof"},
                    ]
                }
            },
            "messages": [
                {
                    "message_type": "slot_answer",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "core_subject",
                        "selected_option_value": "제로소다를 마시는 상황",
                    },
                },
                {
                    "message_type": "slot_answer",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "story_direction",
                        "selected_option_value": "레퍼런스의 들킨 듯한 정적을 제품 상황으로 바꾼다",
                    },
                },
                {
                    "message_type": "slot_answer",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "core_message",
                        "selected_option_value": "단맛은 유지하고 당 걱정은 줄인다는 메시지",
                    },
                },
                {
                    "message_type": "slot_answer",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "target_reaction",
                        "selected_option_value": "먹어보고 싶다는 반응",
                    },
                },
                {
                    "message_type": "slot_answer",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "production_constraints",
                        "selected_option_value": "30초 안에 실내에서 촬영",
                    },
                },
            ],
        }

        with patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=5, can_generate_filming_guide=True)),
        ):
            result = asyncio.run(build_fast_pt1_question_result(context, allow_llm=False))

        questions = result["clarifyingQuestions"]
        self.assertIn("silent_gap_strategy", [question["slotKey"] for question in questions])
        self.assertEqual(result["canonicalSlotState"]["reference_usage_mode"], "structure_transfer")
        self.assertTrue(result["canonicalSlotState"]["reference_transfer"]["has_meaningful_silent_gaps"])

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
        self.assertIn("hook_point", state["priority_slots"])
        self.assertIn("story_direction", state["priority_slots"])
        self.assertIn("core_message", state["priority_slots"])
        self.assertIn("target_audience", state["priority_slots"])
        self.assertIn("proof_source", state["priority_slots"])
        self.assertIn("cta_goal", state["blocking_slots"])
        self.assertEqual(state["slot_status"]["core_subject"], "usable")

    def test_benchmark_compact_context_includes_proof_question_seed(self):
        compact = build_benchmark_compact_context(
            {
                "analysisRawPayload": {
                    "analysis_evidence_summary": {
                        "proof_summary": "과일을 얇게 써는 장면으로 절삭력을 증명합니다.",
                    }
                },
                "benchmarkProfile": {},
                "benchmarkDna": {},
            }
        )

        by_axis = {item["axis"]: item for item in compact["reference_question_seed"]}
        self.assertIn("proof", by_axis)
        self.assertIn("증명", by_axis["proof"]["product_promotion_application"])
        self.assertIn("과일", compact["proof_pattern"])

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
                        "message_type": "planning_workspace_entered",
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

    def test_slot_state_maps_reference_axis_answers_to_canonical_slots(self):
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
                        "content": "좁은 집에서 청소기가 공간을 차지하는 문제를 먼저 보여준다.",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "reference_hook_application",
                            "question_axis": "hook",
                            "custom_value": "좁은 집에서 청소기가 공간을 차지하는 문제를 먼저 보여준다.",
                        },
                    },
                    {
                        "message_type": "slot_answer",
                        "content": "전후 비교 구조를 가져온다.",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "story",
                            "selected_option_value": "전후 비교 구조를 가져온다.",
                        },
                    },
                ],
            }
        )

        self.assertEqual(
            state["filled_slots"]["viewer_problem"],
            "좁은 집에서 청소기가 공간을 차지하는 문제를 먼저 보여준다.",
        )
        self.assertEqual(state["filled_slots"]["benchmark_transfer_intent"], "전후 비교 구조를 가져온다.")

    def test_generate_pt1_questions_raises_when_llm_unavailable(self):
        with self.assertRaises(FastPt1QuestionGenerationError):
            asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {},
                        "missing_slots": ["core_subject", "target_audience", "viewer_problem"],
                        "priority_slots": ["core_subject", "target_audience", "viewer_problem"],
                        "blocking_slots": ["core_subject", "target_audience", "viewer_problem"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={},
                    allow_llm=False,
                )
            )

    def test_generic_product_category_requires_core_subject_detail_question(self):
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(
                return_value=[
                    {
                        **fake_question(
                            slot="core_subject",
                            response_type="form",
                            fields=[
                                {"fieldKey": "product_name", "label": "상품명 / 모델명", "required": True, "inputType": "text", "value": ""},
                                {"fieldKey": "product_url", "label": "상품 URL", "required": False, "inputType": "url", "value": ""},
                                {"fieldKey": "price_point", "label": "가격대", "required": False, "inputType": "text", "value": ""},
                            ],
                        ),
                        "question": "로봇청소기 정보를 기획에 바로 쓸 수 있게 구체적으로 적어 주세요.",
                    }
                ]
            ),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-generic-product",
                        "planningSessionId": "planning-generic-product",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {
                            "one_line_intro": "로봇청소기",
                            "target_duration_sec": 30,
                        },
                        "messages": [],
                    },
                    allow_llm=True,
                )
            )

        self.assertEqual(result["canonicalSlotState"]["slot_status"]["core_subject"], "vague")
        self.assertEqual(result["canonicalSlotState"]["slot_readiness"]["core_subject"]["score"], 1)
        self.assertFalse(result["canonicalSlotState"]["planning_readiness"]["can_generate_concept"])
        self.assertIn("core_subject", result["canonicalSlotState"]["blocking_slots"])
        self.assertEqual(result["clarifyingQuestions"][0]["slotKey"], "core_subject")
        self.assertEqual(result["clarifyingQuestions"][0]["responseType"], "form")
        self.assertIn("product_name", [field["fieldKey"] for field in result["clarifyingQuestions"][0]["fields"]])
        self.assertIn("product_url", [field["fieldKey"] for field in result["clarifyingQuestions"][0]["fields"]])
        self.assertIn("price_point", [field["fieldKey"] for field in result["clarifyingQuestions"][0]["fields"]])
        self.assertIn("로봇청소기", result["clarifyingQuestions"][0]["question"])

    def test_generate_pt1_questions_normalizes_single_llm_call(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_target_reaction",
                        "slot_key": "target_reaction",
                        "title": "누구에게 먼저 팔까요?",
                        "question": "이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
                        "reference_insight": "레퍼런스는 특정 선택 실수를 찌릅니다.",
                        "question_axis": "reaction",
                        "reference_application": "레퍼런스의 반응 유도 구조를 상품홍보 타겟으로 변환합니다.",
                        "reason_why_asked": "훅 문장에 쓰입니다.",
                        "options": [
                            {"id": "a", "label": "청소 시간이 부족한 1인가구", "value": "청소 시간이 부족한 1인가구"},
                            {"id": "b", "label": "반려동물 털이 고민인 사람", "value": "반려동물 털이 고민인 사람"},
                        ],
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=3)),
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {"core_subject": "로봇청소기"},
                        "missing_slots": ["target_reaction"],
                        "priority_slots": ["target_reaction"],
                        "blocking_slots": ["target_reaction"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )

        self.assertEqual(questions[0]["slotKey"], "target_reaction")
        self.assertEqual(questions[0]["questionAxis"], "reaction")
        self.assertIn("상품홍보 타겟", questions[0]["referenceApplication"])
        self.assertEqual(questions[0]["source"], "llm")
        self.assertEqual(async_mock.await_count, 1)

    def test_generate_pt1_questions_retries_omitted_target_slots_before_fallback(self):
        async_mock = AsyncMock(
            side_effect=[
                {
                    "questions": [
                        {
                            "question_id": "q_target_reaction",
                            "slot_key": "target_reaction",
                            "title": "누구에게 먼저 팔까요?",
                            "question": "이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
                            "options": [
                                {"id": "a", "label": "청소 시간이 부족한 1인가구", "value": "청소 시간이 부족한 1인가구"},
                                {"id": "b", "label": "반려동물 털이 고민인 사람", "value": "반려동물 털이 고민인 사람"},
                            ],
                        }
                    ]
                },
                {
                    "questions": [
                        {
                            "question_id": "q_cta_goal",
                            "slot_key": "cta_goal",
                            "title": "마지막 행동 유도",
                            "question": "레퍼런스처럼 마지막에 어떤 행동을 유도할까요?",
                            "reference_insight": "레퍼런스는 한 가지 판단 기준을 반복합니다.",
                            "options": [
                                {"id": "a", "label": "저장 유도", "value": "저장 유도"},
                                {"id": "b", "label": "구매 유도", "value": "구매 유도"},
                            ],
                        }
                    ]
                },
            ]
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {"core_subject": "로봇청소기"},
                        "missing_slots": ["target_reaction", "cta_goal"],
                        "priority_slots": ["target_reaction", "cta_goal"],
                        "blocking_slots": ["target_reaction"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )

        by_slot = {item["slotKey"]: item for item in questions}
        self.assertEqual(by_slot["target_reaction"]["source"], "llm")
        self.assertEqual(by_slot["cta_goal"]["source"], "llm")
        self.assertIn("행동", by_slot["cta_goal"]["title"])
        self.assertEqual(async_mock.await_count, 2)
        self.assertEqual(
            async_mock.await_args_list[0].kwargs["prompt_name"],
            "product_promotion_pt1_fast_question_prompt",
        )
        self.assertEqual(
            async_mock.await_args_list[1].kwargs["prompt_name"],
            "product_promotion_pt1_missing_slot_repair_prompt",
        )
        self.assertIn('"cta_goal"', async_mock.await_args_list[1].kwargs["prompt"])

    def test_generate_information_pt1_questions_uses_shared_repair_for_omitted_target_slots(self):
        async_mock = AsyncMock(
            side_effect=[
                {
                    "questions": [
                        {
                            "question_id": "q_proof_source",
                            "slot_key": "proof_source",
                            "title": "보여줄 근거",
                            "question": "이미 허용되지 않은 슬롯 질문입니다.",
                            "options": [
                                {"id": "a", "label": "자료", "value": "자료"},
                                {"id": "b", "label": "사례", "value": "사례"},
                            ],
                        }
                    ]
                },
                {
                    "questions": [
                        {
                            "question_id": "q_core_subject",
                            "slot_key": "core_subject",
                            "title": "정보 주제 구체화",
                            "question": "이 레퍼런스의 성공 구조는 판단 기준을 먼저 세우는 방식입니다. 이걸 정보 주제에 적용하려면 어떤 내용을 다룰까요?",
                            "response_type": "form",
                            "question_axis": "product_fact",
                            "reference_insight": "레퍼런스는 초반에 판단 기준을 제시합니다.",
                            "reference_application": "정보형 주제의 범위와 근거를 먼저 고정합니다.",
                            "reason_why_asked": "이 답변은 정보 구조의 핵심 주제를 정합니다.",
                            "fields": [
                                {"field_key": "topic", "label": "정보 주제", "required": True},
                                {"field_key": "key_points", "label": "다룰 포인트", "required": True},
                            ],
                        },
                        {
                            "question_id": "q_target_audience",
                            "slot_key": "target_audience",
                            "title": "대상 지식 수준",
                            "question": "이 레퍼런스의 성공 구조는 누구에게 필요한지 빠르게 좁히는 방식입니다. 이걸 정보 주제에 적용하려면 누구에게 먼저 설명할까요?",
                            "question_axis": "audience",
                            "reference_insight": "레퍼런스는 대상의 필요를 빠르게 지정합니다.",
                            "reference_application": "정보형 주제의 설명 난이도를 정합니다.",
                            "reason_why_asked": "이 답변은 자막과 설명 깊이를 결정합니다.",
                            "options": [
                                {"id": "a", "label": "완전 초보", "value": "완전 초보"},
                                {"id": "b", "label": "문제 경험자", "value": "문제 경험자"},
                                {"id": "c", "label": "비교 중인 사람", "value": "비교 중인 사람"},
                            ],
                        },
                        {
                            "question_id": "q_cta_goal",
                            "slot_key": "cta_goal",
                            "title": "마지막 행동 목표",
                            "question": "이 레퍼런스의 성공 구조는 저장할 이유를 마지막에 남기는 방식입니다. 이걸 정보 주제에 적용하려면 어떤 행동을 유도할까요?",
                            "question_axis": "cta",
                            "reference_insight": "레퍼런스는 마지막 행동을 단순하게 남깁니다.",
                            "reference_application": "정보형 콘텐츠의 저장/공유 목표를 고릅니다.",
                            "reason_why_asked": "이 답변은 마지막 CTA를 결정합니다.",
                            "options": [
                                {"id": "a", "label": "저장", "value": "저장"},
                                {"id": "b", "label": "공유", "value": "공유"},
                                {"id": "c", "label": "댓글 질문", "value": "댓글 질문"},
                            ],
                        },
                    ]
                },
            ]
        )
        category_context = resolve_planning_category_context({
            "category": "INFORMATION",
            "intakeContext": {"category": "INFORMATION"},
        })
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "퇴사 후 실업급여 기준"},
                    slot_state={
                        "filled_slots": {"viewer_problem": "자격 기준을 모름"},
                        "missing_slots": ["core_subject", "target_audience", "cta_goal"],
                        "priority_slots": ["core_subject", "target_audience", "cta_goal"],
                        "blocking_slots": ["core_subject"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "저장형 체크리스트"},
                    category_context=category_context,
                    allow_llm=True,
                )
            )

        by_slot = {item["slotKey"]: item for item in questions}
        self.assertEqual(sorted(by_slot), ["core_subject", "cta_goal", "target_audience"])
        self.assertEqual(by_slot["core_subject"]["responseType"], "form")
        self.assertEqual(by_slot["target_audience"]["responseType"], "single_select_with_custom")
        self.assertEqual(async_mock.await_count, 2)
        self.assertEqual(
            async_mock.await_args_list[0].kwargs["prompt_name"],
            "information_pt1_fast_question_prompt",
        )
        self.assertEqual(
            async_mock.await_args_list[1].kwargs["prompt_name"],
            "pt1_missing_slot_repair_prompt",
        )
        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertIn("category_profile", repair_prompt)
        self.assertIn('"cta_goal"', repair_prompt)
        self.assertIn("정보 전달형", repair_prompt)

    def test_generate_pt1_questions_falls_back_for_slots_omitted_after_repair(self):
        async_mock = AsyncMock(
            side_effect=[
                {
                    "questions": [
                        {
                            "question_id": "q_target_audience",
                            "slot_key": "target_audience",
                            "title": "타겟 시청자",
                            "question": "이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
                            "options": [
                                {"id": "a", "label": "문제를 이미 느끼는 사람", "value": "문제를 이미 느끼는 사람"},
                                {"id": "b", "label": "비교하고 있는 사람", "value": "비교하고 있는 사람"},
                            ],
                        }
                    ]
                },
                {"questions": []},
            ]
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {"core_subject": "로봇청소기"},
                        "missing_slots": ["target_audience", "core_message", "proof_source", "cta_goal"],
                        "priority_slots": ["target_audience", "core_message", "proof_source", "cta_goal"],
                        "blocking_slots": ["target_audience", "core_message"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )

        by_slot = {item["slotKey"]: item for item in questions}
        self.assertEqual(
            sorted(by_slot),
            ["core_message", "cta_goal", "proof_source", "target_audience"],
        )
        self.assertEqual(by_slot["target_audience"]["source"], "llm")
        self.assertEqual(by_slot["core_message"]["source"], "deterministic_pt1_fallback")
        self.assertEqual(by_slot["proof_source"]["source"], "deterministic_pt1_fallback")
        self.assertEqual(by_slot["cta_goal"]["source"], "deterministic_pt1_fallback")
        self.assertGreaterEqual(len(by_slot["cta_goal"]["options"]), 2)
        self.assertEqual(async_mock.await_count, 2)

    def test_generate_pt1_questions_accepts_proof_source_question(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_proof_source",
                        "slot_key": "proof_source",
                        "title": "보여줄 증명 장면",
                        "question": "레퍼런스처럼 화면 근거로 설득하려면, 실제로 보여줄 수 있는 근거는 무엇인가요?",
                        "reference_insight": "레퍼런스는 설명보다 화면 근거를 먼저 보여줍니다.",
                        "question_axis": "proof",
                        "reference_application": "레퍼런스의 화면 근거 구조를 실제 사용 장면이나 전후 비교로 변환합니다.",
                        "reason_why_asked": "이 답변은 중반 데모 컷과 촬영가이드의 필수 장면으로 쓰입니다.",
                        "response_type": "single_select_with_custom",
                        "options": [
                            {"id": "a", "label": "실제 사용 장면", "value": "실제 사용 장면"},
                            {"id": "b", "label": "전후 비교 장면", "value": "전후 비교 장면"},
                            {"id": "c", "label": "후기나 수치 근거", "value": "후기나 수치 근거"},
                        ],
                        "allow_custom": True,
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "식칼"},
                    slot_state={
                        "filled_slots": {"core_subject": "식칼"},
                        "missing_slots": ["proof_source"],
                        "priority_slots": ["proof_source"],
                        "blocking_slots": [],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"proof_pattern": "화면 근거 중심 전개"},
                    allow_llm=True,
                )
            )

        self.assertEqual(questions[0]["slotKey"], "proof_source")
        self.assertEqual(questions[0]["questionAxis"], "proof")
        self.assertEqual(async_mock.await_count, 1)

    def test_non_core_pt1_form_question_uses_fallback_after_rejection(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_hook_point",
                        "slot_key": "hook_point",
                        "title": "초반 시선 고정 소재",
                        "question": "초반에 찌를 불편 상황을 적어 주세요.",
                        "response_type": "form",
                        "fields": [
                            {
                                "field_key": "hook_point",
                                "label": "초반에 찌를 불편 상황",
                                "required": True,
                                "input_type": "textarea",
                            }
                        ],
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "식칼"},
                    slot_state={
                        "filled_slots": {"core_subject": "식칼"},
                        "missing_slots": ["hook_point"],
                        "priority_slots": ["hook_point"],
                        "blocking_slots": ["hook_point"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "초반 문제 제기형"},
                    allow_llm=True,
                )
            )
        self.assertEqual(questions[0]["slotKey"], "hook_point")
        self.assertEqual(questions[0]["source"], "deterministic_pt1_fallback")
        self.assertEqual(async_mock.await_count, 2)

    def test_generate_pt1_questions_falls_back_when_retry_still_omits_target_slots(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_target_reaction",
                        "slot_key": "target_reaction",
                        "title": "누구에게 먼저 팔까요?",
                        "question": "이 상품을 가장 먼저 설득해야 할 사람은 누구인가요?",
                        "options": [
                            {"id": "a", "label": "청소 시간이 부족한 1인가구", "value": "청소 시간이 부족한 1인가구"},
                            {"id": "b", "label": "반려동물 털이 고민인 사람", "value": "반려동물 털이 고민인 사람"},
                        ],
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {"core_subject": "로봇청소기"},
                        "missing_slots": ["target_reaction", "cta_goal"],
                        "priority_slots": ["target_reaction", "cta_goal"],
                        "blocking_slots": ["target_reaction"],
                        "slot_status": {},
                        "readiness_level": "INSUFFICIENT",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )
        by_slot = {item["slotKey"]: item for item in questions}
        self.assertEqual(by_slot["target_reaction"]["source"], "llm")
        self.assertEqual(by_slot["cta_goal"]["source"], "deterministic_pt1_fallback")
        self.assertEqual(async_mock.await_count, 2)

    def test_generate_pt1_questions_normalizes_llm_form_question(self):
        async_mock = AsyncMock(
            return_value={
                "questions": [
                    {
                        "question_id": "q_core_subject",
                        "slot_key": "core_subject",
                        "title": "홍보할 상품 정보",
                        "question": "어떤 상품인지 기획에 바로 쓸 수 있게 구체 정보를 적어 주세요.",
                        "reference_insight": "레퍼런스는 판단 기준을 초반에 고정합니다.",
                        "reason_why_asked": "상품 정보가 있어야 훅과 데모 장면을 구체화할 수 있습니다.",
                        "response_type": "form",
                        "fields": [
                            {"field_key": "product_name", "label": "상품명 / 모델명", "required": True},
                            {"field_key": "product_url", "label": "상품 URL", "required": False, "input_type": "url"},
                            {"field_key": "key_features", "label": "핵심 기능", "required": True, "input_type": "textarea"},
                        ],
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ):
            questions = asyncio.run(
                generate_pt1_questions_once(
                    user_intake={"core_material": "로봇청소기"},
                    slot_state={
                        "filled_slots": {},
                        "missing_slots": ["core_subject"],
                        "priority_slots": ["core_subject"],
                        "blocking_slots": ["core_subject"],
                        "slot_status": {},
                        "readiness_level": "BLOCKED",
                    },
                    benchmark_compact={"hook_pattern": "문제 지적형"},
                    allow_llm=True,
                )
            )

        self.assertEqual(questions[0]["slotKey"], "core_subject")
        self.assertEqual(questions[0]["responseType"], "form")
        self.assertEqual([field["fieldKey"] for field in questions[0]["fields"]], ["product_name", "product_url", "key_features"])

    def test_slot_state_summarizes_pt1_form_answers(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {},
                "messages": [
                    {
                        "message_type": "slot_answer",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "core_subject",
                            "answer_type": "form",
                            "field_values": {
                                "product_name": "로보락 Q Revo S",
                                "price_point": "30만원대",
                                "key_features": "물걸레 자동세척, 자동 먼지비움",
                            },
                        },
                    }
                ],
            }
        )

        self.assertEqual(state["slot_status"]["core_subject"], "usable")
        self.assertIn("로보락 Q Revo S", state["filled_slots"]["core_subject"])
        self.assertIn("30만원대", state["filled_slots"]["core_subject"])

    def test_core_subject_form_splits_target_and_proof_into_adjacent_slots(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {},
                "messages": [
                    {
                        "message_type": "slot_answer",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "core_subject",
                            "answer_type": "form",
                            "field_values": {
                                "product_name": "에리카 장미식칼",
                                "target_customer": "무뎌진 칼 때문에 조리가 느린 사람",
                                "key_features": "굉장히 날카로움",
                                "differentiator": "가격이 저렴",
                                "proof_material": "과일 썰기 시연",
                            },
                        },
                    }
                ],
            }
        )

        self.assertIn("에리카 장미식칼", state["filled_slots"]["core_subject"])
        self.assertNotIn("주요 타겟", state["filled_slots"]["core_subject"])
        self.assertNotIn("근거/장면", state["filled_slots"]["core_subject"])
        self.assertEqual(state["filled_slots"]["target_audience"], "무뎌진 칼 때문에 조리가 느린 사람")
        self.assertEqual(state["filled_slots"]["proof_source"], "과일 썰기 시연")
        self.assertNotIn("target_audience", state["missing_slots"])
        self.assertNotIn("proof_source", state["missing_slots"])

    def test_product_promotion_readiness_uses_llm_scores(self):
        async_mock = AsyncMock(return_value=fake_readiness_result(core_score=3, can_generate_concept=True, can_generate_filming_guide=True))
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {
                        "core_subject": "상품명: 로보락 Q Revo S / 가격대: 30만원대 / 핵심 기능: 자동 먼지비움",
                        "target_audience": "반려동물 털 때문에 매일 청소하는 1~2인 가구",
                        "viewer_problem": "퇴근 후 매일 털 청소가 반복돼 스트레스가 큼",
                        "main_benefit": "자동 먼지비움으로 청소 후 먼지통을 직접 비우지 않아도 됨",
                        "proof_source": "털 뿌린 거실 바닥 흡입 전후와 먼지통 자동 비움 장면 촬영",
                        "cta_goal": "특가 기간 내 프로필 링크에서 상세페이지 확인",
                        "production_constraints": "거실 바닥에서 제품과 충전독 클로즈업 촬영 가능",
                    }
                )
            )

        self.assertEqual(async_mock.await_count, 1)
        self.assertEqual(readiness["evaluation_source"], "llm")
        self.assertTrue(readiness["planning_readiness"]["can_generate_concept"])
        self.assertTrue(readiness["planning_readiness"]["can_generate_filming_guide"])
        self.assertEqual(readiness["slot_readiness"]["core_subject"]["score"], 3)

    def test_product_promotion_readiness_uses_budgeted_llm_call(self):
        async_mock = AsyncMock(return_value=fake_readiness_result(core_score=3, can_generate_concept=True))
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ), patch.object(settings, "slot_readiness_max_output_tokens", 2048), patch.object(
            settings, "slot_readiness_timeout_seconds", 17.5
        ), patch.object(settings, "slot_readiness_retry_max_attempts", 1):
            readiness = asyncio.run(evaluate_product_promotion_readiness({"core_subject": "로봇청소기"}))

        self.assertEqual(readiness["attempt_count"], 1)
        kwargs = async_mock.await_args.kwargs
        self.assertEqual(kwargs["max_output_tokens"], 2048)
        self.assertEqual(kwargs["timeout_seconds"], 17.5)

    def test_readiness_schema_constrains_renderable_next_question_cards(self):
        schema = slot_readiness_module._readiness_schema()
        planning_schema = schema["properties"]["planning_readiness"]["properties"]
        next_question_schema = planning_schema["next_question"]
        option_schema = next_question_schema["properties"]["options"]

        self.assertEqual(
            next_question_schema.get("required"),
            ["slot", "question", "response_type", "options", "allow_custom"],
        )
        self.assertEqual(
            next_question_schema["properties"]["response_type"].get("enum"),
            ["single_select_with_custom"],
        )
        self.assertEqual(option_schema.get("minItems"), 3)
        self.assertEqual(option_schema.get("maxItems"), 5)

    def test_readiness_schema_bounds_high_risk_text_fields(self):
        schema = slot_readiness_module._readiness_schema()
        slot_item_schema = schema["properties"]["slot_readiness"]["properties"]["core_subject"]["properties"]
        planning_schema = schema["properties"]["planning_readiness"]["properties"]
        next_question_schema = planning_schema["next_question"]["properties"]
        option_schema = planning_schema["next_question"]["properties"]["options"]["items"]["properties"]
        high_risk_fields = {
            "slot_readiness.core_subject.reason": slot_item_schema["reason"],
            "slot_readiness.core_subject.follow_up_goal": slot_item_schema["follow_up_goal"],
            "planning_readiness.reason": planning_schema["reason"],
            "planning_readiness.next_question.question": next_question_schema["question"],
            "planning_readiness.next_question.reference_insight": next_question_schema["reference_insight"],
            "planning_readiness.next_question.reference_application": next_question_schema["reference_application"],
            "planning_readiness.next_question.reason_why_asked": next_question_schema["reason_why_asked"],
            "planning_readiness.next_question.options[].value": option_schema["value"],
            "planning_readiness.next_question.options[].description": option_schema["description"],
        }

        missing_bounds = [
            path
            for path, field_schema in high_risk_fields.items()
            if not isinstance(field_schema.get("maxLength"), int) or field_schema.get("maxLength", 0) <= 0
        ]

        self.assertEqual(missing_bounds, [])
        self.assertEqual(slot_item_schema["reason"]["maxLength"], 240)
        self.assertEqual(planning_schema["reason"]["maxLength"], 240)
        self.assertEqual(next_question_schema["reference_insight"]["maxLength"], 240)
        self.assertEqual(option_schema["description"]["maxLength"], 80)

    def test_product_promotion_readiness_allows_operational_reason_length(self):
        valid = fake_readiness_result(core_score=1)
        valid["planning_readiness"]["reason"] = "가" * 240
        valid["slot_readiness"]["core_subject"]["reason"] = "나" * 240
        valid["slot_readiness"]["core_subject"]["follow_up_goal"] = "다" * 240
        valid["planning_readiness"]["next_question"]["reference_insight"] = "라" * 240

        async_mock = AsyncMock(return_value=valid)
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(evaluate_product_promotion_readiness({"core_subject": "로봇청소기"}))

        self.assertEqual(readiness["planning_readiness"]["reason"], "가" * 240)
        self.assertEqual(readiness["slot_readiness"]["core_subject"]["reason"], "나" * 240)

    def test_product_promotion_readiness_retries_invalid_llm_response(self):
        invalid = {"slot_readiness": {}, "planning_readiness": {"level": "blocked", "overall_score": 0}}
        valid = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[invalid, valid])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(evaluate_product_promotion_readiness({"core_subject": "로봇청소기"}))

        self.assertEqual(async_mock.await_count, 2)
        self.assertEqual(readiness["attempt_count"], 2)
        self.assertEqual(readiness["slot_readiness"]["core_subject"]["level"], "vague")

    def test_product_promotion_readiness_repair_prompt_uses_structured_contract_errors_for_invalid_next_question(self):
        invalid = fake_readiness_result(core_score=1)
        invalid["planning_readiness"]["next_question"]["options"] = invalid["planning_readiness"]["next_question"][
            "options"
        ][:2]
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[invalid, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "권고사직 경험담"},
                    raw_category="SELF_NARRATIVE",
                    raw_variant="self_narrative",
                    max_attempts=2,
                )
            )

        self.assertEqual(len(readiness["planning_readiness"]["next_question"]["options"]), 3)
        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertEqual(async_mock.await_args_list[1].kwargs["prompt_name"], "slot_readiness_repair_prompt")
        self.assertIn("<PREVIOUS_RESPONSE>", repair_prompt)
        self.assertIn("<REQUIRED_CONTRACT>", repair_prompt)
        self.assertIn("contract_errors", repair_prompt)
        self.assertIn('"path": "planning_readiness.next_question.options"', repair_prompt)

    def test_product_promotion_readiness_repair_prompt_rejects_options_without_descriptions(self):
        invalid = fake_readiness_result(core_score=1)
        for option in invalid["planning_readiness"]["next_question"]["options"]:
            option.pop("description", None)
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[invalid, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "권고사직 경험담"},
                    raw_category="SELF_NARRATIVE",
                    raw_variant="self_narrative",
                    max_attempts=2,
                )
            )

        self.assertEqual(len(readiness["planning_readiness"]["next_question"]["options"]), 3)
        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertEqual(async_mock.await_args_list[1].kwargs["prompt_name"], "slot_readiness_repair_prompt")
        self.assertIn('"path": "planning_readiness.next_question.options"', repair_prompt)

    def test_product_promotion_readiness_repair_prompt_rejects_missing_response_type(self):
        invalid = fake_readiness_result(core_score=1)
        invalid["planning_readiness"]["next_question"].pop("response_type", None)
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[invalid, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "권고사직 경험담"},
                    raw_category="SELF_NARRATIVE",
                    raw_variant="self_narrative",
                    max_attempts=2,
                )
            )

        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertIn('"path": "planning_readiness.next_question.response_type"', repair_prompt)

    def test_product_promotion_readiness_repair_prompt_rejects_missing_allow_custom(self):
        invalid = fake_readiness_result(core_score=1)
        invalid["planning_readiness"]["next_question"].pop("allow_custom", None)
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[invalid, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "권고사직 경험담"},
                    raw_category="SELF_NARRATIVE",
                    raw_variant="self_narrative",
                    max_attempts=2,
                )
            )

        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertIn('"path": "planning_readiness.next_question.allow_custom"', repair_prompt)

    def test_product_promotion_readiness_repair_prompt_uses_structured_contract_errors_for_missing_root_objects(self):
        partial = {"slot_readiness": fake_readiness_result(core_score=1)["slot_readiness"]}
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[partial, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "로봇청소기"},
                    max_attempts=2,
                )
            )

        self.assertEqual(readiness["planning_readiness"]["next_action"], "blocked")
        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertEqual(async_mock.await_args_list[1].kwargs["prompt_name"], "slot_readiness_repair_prompt")
        self.assertIn("<PREVIOUS_RESPONSE>", repair_prompt)
        self.assertIn("<REQUIRED_CONTRACT>", repair_prompt)
        self.assertIn("contract_errors", repair_prompt)
        self.assertIn('"path": "planning_readiness"', repair_prompt)

    def test_product_promotion_readiness_repair_prompt_points_to_specific_omitted_slot_path(self):
        partial = fake_readiness_result(core_score=1)
        del partial["slot_readiness"]["proof_source"]
        repaired = fake_readiness_result(core_score=1)
        async_mock = AsyncMock(side_effect=[partial, repaired])
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "로봇청소기"},
                    max_attempts=2,
                )
            )

        self.assertEqual(readiness["planning_readiness"]["next_action"], "blocked")
        repair_prompt = async_mock.await_args_list[1].kwargs["prompt"]
        self.assertIn("contract_errors", repair_prompt)
        self.assertIn('"path": "slot_readiness.proof_source"', repair_prompt)

    def test_slot_readiness_prompt_includes_next_question_contract_for_all_categories(self):
        async_mock = AsyncMock(return_value=fake_readiness_result(core_score=1))
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            asyncio.run(
                evaluate_product_promotion_readiness(
                    {"core_subject": "권고사직 경험담"},
                    raw_category="SELF_NARRATIVE",
                    raw_variant="self_narrative",
                )
            )

        prompt = async_mock.await_args.kwargs["prompt"]
        self.assertIn("next_question은 자유 서술형 질문이 아니다", prompt)
        self.assertIn("next_question.slot은 readiness_slots 중 하나", prompt)
        self.assertIn("single_select_with_custom", prompt)
        self.assertIn("이 레퍼런스의 성공 구조는", prompt)
        self.assertIn("이걸", prompt)

    def test_product_promotion_readiness_raises_after_retries(self):
        async_mock = AsyncMock(return_value={"slot_readiness": {}, "planning_readiness": {}})
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            with self.assertRaises(SlotReadinessEvaluationError):
                asyncio.run(evaluate_product_promotion_readiness({"core_subject": "로봇청소기"}, max_attempts=2))

        self.assertEqual(async_mock.await_count, 2)

    def test_build_fast_pt1_uses_llm_readiness_evaluator(self):
        evaluator = AsyncMock(return_value=fake_readiness_result(core_score=1))
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            evaluator,
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(
                return_value=[
                    fake_question(
                        slot="core_subject",
                        response_type="form",
                        fields=[{"fieldKey": "product_name", "label": "상품명", "required": True, "inputType": "text", "value": ""}],
                    )
                ]
            ),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-evaluator",
                        "planningSessionId": "planning-evaluator",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {"one_line_intro": "로봇청소기"},
                    },
                    allow_llm=True,
                )
            )

        self.assertEqual(evaluator.await_count, 1)
        self.assertEqual(result["canonicalSlotState"]["slot_readiness"]["core_subject"]["score"], 1)

    def test_product_promotion_readiness_blocks_generic_product_only(self):
        async_mock = AsyncMock(return_value=fake_readiness_result(core_score=1))
        with patch("src.platform.planning.slot_readiness.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.slot_readiness.llm_client.generate_json_structured_async",
            async_mock,
        ):
            readiness = asyncio.run(
                evaluate_product_promotion_readiness(
                    {
                        "core_subject": "로봇청소기",
                        "target_audience": "일반 고객",
                        "proof_source": "성능 좋음",
                    }
                )
            )

        self.assertFalse(readiness["planning_readiness"]["can_generate_concept"])
        self.assertIn("core_subject", readiness["planning_readiness"]["blocking_slots"])
        self.assertEqual(readiness["slot_readiness"]["core_subject"]["level"], "vague")

    def test_direct_text_classifier_marks_generic_product_as_vague(self):
        async_mock = AsyncMock(
            return_value={
                "fields": [
                    {
                        "field_key": "intake.core_material",
                        "text_kind": "generic_product_category",
                        "concreteness": "generic",
                        "confidence": 0.92,
                        "mapped_slots": {"core_subject": "로봇청소기"},
                        "extracted_product": {"product_category": "로봇청소기"},
                        "needs_detail_form": True,
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=3)),
        ):
            classification = asyncio.run(
                classify_direct_text_fields_once(
                    {
                        "productFactSheet": {"one_line_intro": "로봇청소기"},
                        "intakeContext": {"fixed_inputs": {"core_material": "로봇청소기"}},
                    },
                    allow_llm=True,
                )
            )

        state = build_product_promotion_slot_state(
            {
                "productFactSheet": {"one_line_intro": "로봇청소기"},
                "intakeContext": {"fixed_inputs": {"core_material": "로봇청소기"}},
                "messages": [],
            },
            text_classification=classification,
        )

        self.assertEqual(classification["source"], "llm")
        self.assertEqual(state["slot_status"]["core_subject"], "vague")
        self.assertIn("core_subject", state["blocking_slots"])

    def test_core_subject_form_answer_overrides_generic_text_classifier(self):
        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {"one_line_intro": "로봇청소기"},
                "messages": [
                    {
                        "message_type": "slot_answer",
                        "content": "상품명 / 모델명: 에리카로봇청소기 / 핵심 기능: 자동청소 자동세척 / 경쟁 제품 대비 차별점: 저렴한 가격",
                        "payload": {
                            "answer_source": "planning_pt1",
                            "slot_key": "core_subject",
                            "answer_type": "form",
                            "field_values": {
                                "product_name": "에리카로봇청소기",
                                "key_features": "자동청소 자동세척",
                                "differentiator": "저렴한 가격",
                            },
                        },
                    }
                ],
            },
            text_classification={
                "source": "llm",
                "fields": [
                    {
                        "field_key": "slot_answer.0.core_subject.product_name",
                        "text_kind": "generic_product_category",
                        "concreteness": "generic",
                        "mapped_slots": {"core_subject": "로봇청소기"},
                        "needs_detail_form": True,
                    }
                ],
            },
        )

        self.assertEqual(state["slot_status"]["core_subject"], "usable")
        self.assertNotIn("core_subject", state["blocking_slots"])

    def test_direct_text_classifier_raises_without_llm(self):
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=False):
            with self.assertRaises(FastPt1TextClassificationError):
                asyncio.run(
                    classify_direct_text_fields_once(
                        {
                            "productFactSheet": {"one_line_intro": "로봇청소기"},
                            "intakeContext": {"fixed_inputs": {"core_material": "로봇청소기"}},
                        },
                        allow_llm=True,
                    )
                )

    def test_direct_text_classifier_allows_concrete_product_info(self):
        async_mock = AsyncMock(
            return_value={
                "fields": [
                    {
                        "field_key": "intake.core_material",
                        "text_kind": "concrete_product_info",
                        "concreteness": "concrete",
                        "confidence": 0.91,
                        "mapped_slots": {"core_subject": "로보락 Q Revo S 30만원대 물걸레 자동세척 로봇청소기"},
                        "extracted_product": {
                            "product_category": "로봇청소기",
                            "product_name": "로보락 Q Revo S",
                            "price_point": "30만원대",
                            "key_features": ["물걸레 자동세척"],
                        },
                        "needs_detail_form": False,
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(return_value=[fake_question(slot="target_audience", options=[{"optionId": "a", "label": "1인가구", "value": "1인가구"}, {"optionId": "b", "label": "맞벌이", "value": "맞벌이"}])]),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-concrete-product",
                        "planningSessionId": "planning-concrete-product",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {"one_line_intro": "로보락 Q Revo S 30만원대 물걸레 자동세척 로봇청소기"},
                        "intakeContext": {"fixed_inputs": {"core_material": "로보락 Q Revo S 30만원대 물걸레 자동세척 로봇청소기"}},
                        "messages": [],
                    },
                    allow_llm=True,
                    allow_text_classification=True,
                )
            )

        self.assertEqual(result["canonicalSlotState"]["slot_status"]["core_subject"], "usable")
        self.assertNotEqual(result["clarifyingQuestions"][0]["slotKey"], "core_subject")

    def test_core_subject_form_prefills_extracted_product_fields(self):
        async_mock = AsyncMock(
            return_value={
                "fields": [
                    {
                        "field_key": "intake.core_material",
                        "text_kind": "generic_product_category",
                        "concreteness": "generic",
                        "confidence": 0.9,
                        "mapped_slots": {"core_subject": "로봇청소기"},
                        "extracted_product": {
                            "product_category": "로봇청소기",
                            "product_name": "로보락 Q Revo S",
                            "product_url": "https://example.com/roborock",
                            "price_point": "30만원대",
                            "key_features": ["물걸레 자동세척", "자동 먼지비움"],
                            "differentiator": "좁은 집에서 걸림이 적음",
                            "proof_material": "머리카락 청소 전후 장면",
                        },
                        "needs_detail_form": True,
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(
                return_value=[
                    fake_question(
                        slot="core_subject",
                        response_type="form",
                        fields=[
                            {"fieldKey": "product_name", "label": "상품명 / 모델명", "required": True, "inputType": "text", "value": ""},
                            {"fieldKey": "product_url", "label": "상품 URL", "required": False, "inputType": "url", "value": ""},
                            {"fieldKey": "price_point", "label": "가격대", "required": False, "inputType": "text", "value": ""},
                            {"fieldKey": "key_features", "label": "핵심 기능", "required": False, "inputType": "textarea", "value": ""},
                        ],
                    )
                ]
            ),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-prefill-product",
                        "planningSessionId": "planning-prefill-product",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {"one_line_intro": "로봇청소기"},
                        "intakeContext": {"fixed_inputs": {"core_material": "로봇청소기"}},
                        "messages": [],
                    },
                    allow_llm=True,
                    allow_text_classification=True,
                )
            )

        question = result["clarifyingQuestions"][0]
        fields = {field["fieldKey"]: field for field in question["fields"]}
        self.assertEqual(question["slotKey"], "core_subject")
        self.assertEqual(fields["product_name"]["value"], "로보락 Q Revo S")
        self.assertEqual(fields["product_url"]["value"], "https://example.com/roborock")
        self.assertIn("물걸레 자동세척", fields["key_features"]["value"])
        self.assertEqual(question["prefilledFields"]["price_point"], "30만원대")

    def test_recipe_title_only_text_still_requires_core_subject_detail_form(self):
        text_classification = {
            "source": "llm",
            "fields": [
                {
                    "fieldKey": "intake.core_material",
                    "textKind": "concrete_product_info",
                    "concreteness": "concrete",
                    "confidence": 0.92,
                    "mappedSlots": {"core_subject": "3분안에 만드는 돈코츠라멘 레시피"},
                    "extractedProduct": {
                        "product_name": "돈코츠라멘 레시피",
                        "key_features": ["3분 완성"],
                    },
                    "needsDetailForm": True,
                }
            ],
        }

        state = build_product_promotion_slot_state(
            {
                "category": "PRODUCT_PROMOTION",
                "productFactSheet": {"one_line_intro": "3분안에 만드는 돈코츠라멘 레시피"},
                "intakeContext": {"fixed_inputs": {"core_material": "3분안에 만드는 돈코츠라멘 레시피"}},
                "messages": [],
            },
            text_classification=text_classification,
        )

        self.assertEqual(state["slot_status"]["core_subject"], "vague")
        self.assertIn("core_subject", state["priority_slots"])

    def test_promotion_subject_type_is_preserved_for_adaptive_core_subject_form(self):
        async_mock = AsyncMock(
            return_value={
                "fields": [
                    {
                        "field_key": "intake.core_material",
                        "text_kind": "concrete_product_info",
                        "concreteness": "partial",
                        "confidence": 0.93,
                        "mapped_slots": {"core_subject": "quick tonkotsu ramen in 3 minutes"},
                        "extracted_product": {
                            "product_category": "recipe",
                            "product_name": "quick tonkotsu ramen",
                            "key_features": ["3 minutes"],
                        },
                        "promotion_subject_type": "recipe",
                        "promotion_subject_reason": "영어지만 빠른 조리 레시피를 홍보하는 입력이다.",
                        "missing_detail_axes": ["composition_or_features", "execution_or_usage", "visual_proof"],
                        "needs_detail_form": True,
                    }
                ]
            }
        )
        with patch("src.platform.planning.pt1_question_engine.is_planning_llm_available", return_value=True), patch(
            "src.platform.planning.pt1_question_engine.llm_client.generate_json_structured_async",
            async_mock,
        ), patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(return_value=[fake_question(slot="core_subject", response_type="form")]),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-recipe-subject-type",
                        "planningSessionId": "planning-recipe-subject-type",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {"one_line_intro": "quick tonkotsu ramen in 3 minutes"},
                        "intakeContext": {"fixed_inputs": {"core_material": "quick tonkotsu ramen in 3 minutes"}},
                        "messages": [],
                    },
                    allow_llm=True,
                    allow_text_classification=True,
                )
            )

        subject_card = result["canonicalSlotState"]["source_prefill"]["subject_card"]
        prompt_classification = result["planningArtifacts"]["pt1_question_context"]["slot_state"][
            "text_field_classification"
        ]
        self.assertEqual(subject_card["promotion_subject_type"], "recipe")
        self.assertEqual(subject_card["product_name"], "quick tonkotsu ramen")
        self.assertIn("composition_or_features", subject_card["missing_detail_axes"])
        self.assertEqual(prompt_classification["fields"][0]["promotionSubjectType"], "recipe")

    def test_build_fast_pt1_question_result_returns_planning_contract(self):
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=1)),
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ), patch(
            "src.platform.planning.pt1_question_engine.generate_pt1_questions_once",
            new=AsyncMock(
                return_value=[
                    fake_question(
                        slot="target_audience",
                        options=[
                            {"optionId": "a", "label": "청소 시간이 부족한 1인가구", "value": "청소 시간이 부족한 1인가구"},
                            {"optionId": "b", "label": "반려동물 털이 고민인 사람", "value": "반려동물 털이 고민인 사람"},
                        ],
                    )
                ]
            ),
        ):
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
                    allow_llm=True,
                )
            )

        self.assertEqual(result["planningMode"], "pt1_fast")
        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertFalse(result["readyForApproval"])
        self.assertTrue(result["clarifyingQuestions"])
        self.assertIn("readiness_level", result["canonicalSlotState"])
        self.assertEqual(result["sourceType"], "fast_pt1_questions")

    def test_fast_pt1_surfaces_readiness_soft_gap_question_when_draftable(self):
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=3, can_generate_concept=True)),
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ):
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
                                    "slot_key": "target_reaction",
                                    "selected_option_value": "구매 욕구",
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
        self.assertEqual(len(result["clarifyingQuestions"]), 1)
        self.assertEqual(result["clarifyingQuestions"][0]["slotKey"], "proof_source")
        self.assertFalse(result["planningArtifacts"]["pt1_question_context"]["ready_to_finalize"])

    def test_fast_pt1_marks_ready_to_finalize_when_filming_guide_is_possible(self):
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=fake_readiness_result(core_score=3, can_generate_concept=True, can_generate_filming_guide=True)),
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-3",
                        "planningSessionId": "planning-3",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {
                            "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                            "target_duration_sec": 30,
                            "shoot_environment": "거실 사용 장면 촬영 가능",
                            "target_customer": "청소 시간이 부족한 1인가구",
                            "core_problem": "청소를 자주 미루는 불편",
                            "cta_goal": "제품 상세페이지 방문",
                            "core_benefits": ["자동으로 먼지를 관리하는 편리함"],
                            "proof_points": ["실제 사용 장면"],
                        },
                        "messages": [
                            {
                                "message_type": "slot_answer",
                                "payload": {
                                    "answer_source": "planning_pt1",
                                    "slot_key": "target_reaction",
                                    "selected_option_value": "신뢰",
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
                                    "slot_key": "core_message",
                                    "selected_option_value": "청소를 맡기면 생활 시간이 다시 생긴다는 메시지",
                                },
                            },
                        ],
                    },
                    allow_llm=False,
                )
            )

        self.assertFalse(result["readyForApproval"])
        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertTrue(result["planningArtifacts"]["pt1_question_context"]["ready_to_finalize"])

    def test_fast_pt1_does_not_skip_questions_when_canonical_slots_are_missing(self):
        generator = AsyncMock(
            return_value=[
                fake_question(
                    slot="story_direction",
                    options=[
                        {"optionId": "a", "label": "결과 먼저", "value": "결과 먼저"},
                        {"optionId": "b", "label": "문제 후 해결", "value": "문제 후 해결"},
                    ],
                )
            ]
        )
        with patch(
            "src.platform.planning.pt1_question_engine.evaluate_product_promotion_readiness",
            new=AsyncMock(
                return_value=fake_readiness_result(
                    core_score=3,
                    can_generate_concept=True,
                    can_generate_filming_guide=True,
                )
            ),
        ), patch(
            "src.platform.planning.pt1_question_engine.classify_direct_text_fields_once",
            new=AsyncMock(return_value={"source": "none", "fields": []}),
        ), patch("src.platform.planning.pt1_question_engine.generate_pt1_questions_once", generator):
            result = asyncio.run(
                build_fast_pt1_question_result(
                    {
                        "projectId": "project-missing-story",
                        "planningSessionId": "planning-missing-story",
                        "category": "PRODUCT_PROMOTION",
                        "productFactSheet": {
                            "one_line_intro": "작은 집에서도 쉽게 쓰는 로봇청소기",
                            "target_duration_sec": 30,
                            "shoot_environment": "거실 사용 장면 촬영 가능",
                            "target_customer": "청소 시간이 부족한 1인가구",
                            "core_problem": "청소를 자주 미루는 불편",
                            "cta_goal": "제품 상세페이지 방문",
                            "core_benefits": ["자동으로 먼지를 관리하는 편리함"],
                            "proof_points": ["실제 사용 장면"],
                        },
                        "messages": [
                            {
                                "message_type": "slot_answer",
                                "payload": {
                                    "answer_source": "planning_pt1",
                                    "slot_key": "target_reaction",
                                    "selected_option_value": "신뢰",
                                },
                            }
                        ],
                    },
                    allow_llm=True,
                )
            )

        self.assertEqual(generator.await_count, 1)
        self.assertEqual(result["clarifyingQuestions"][0]["slotKey"], "story_direction")
        self.assertFalse(result["planningArtifacts"]["pt1_question_context"]["ready_to_finalize"])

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
        self.assertIn("cta_pattern", compact)
        self.assertIn("emotion_pattern", compact)
        self.assertIn("retention_pattern", compact)
        self.assertIn("proof_pattern", compact)
        self.assertEqual(
            [item["axis"] for item in compact["reference_question_seed"]],
            ["hook", "story", "message", "reaction", "proof", "cta"],
        )

    def test_benchmark_compact_builds_specific_reference_axis_observations(self):
        compact = build_benchmark_compact_context(
            {
                "benchmarkProfile": {
                    "hook_summary": "문제 제기 후 데모로 빠르게 진입",
                },
                "benchmarkDna": {
                    "proof_model": "caption_proof",
                    "cta_model": "저장 유도",
                },
                "analysisRawPayload": {
                    "normalized_analysis_tabs": {
                        "source": {
                            "metadata": {
                                "description": "맛있게 먹는 방법을 알려드립니다.\n꼭 저장하고 드셔보세유!!!",
                            }
                        }
                    },
                    "analysis_evidence_summary": {
                        "hook_summary": "초반 훅 컷 2개와 자막 이벤트 58개로 첫 메시지를 고정합니다.",
                        "proof_summary": "중반 설명/근거 자막 이벤트 30개와 dense 보이스 리듬으로 이해를 밀어줍니다.",
                        "cta_summary": "마지막 CTA 자막 이벤트 22개, 대표 문구는 '틈'입니다.",
                    },
                    "deep_dive_analysis": {
                        "final_deep_dive": (
                            "초반에는 시각적 충돌로 메시지를 고정합니다. "
                            "중반 이후에는 댓글창에서의 논쟁과 공감을 유도하고 저장 수를 높입니다."
                        ),
                        "intrinsic_analysis": {
                            "hook_breakdown": "첫 1.6초 동안 58개의 자막 이벤트가 집중적으로 쏟아지며 시각적 압박을 줍니다.",
                            "viral_point_breakdown": "시각적 혐오감과 미각적 만족감의 충돌로 저장 욕구를 만듭니다.",
                        }
                    },
                    "local_vlm_payload": {
                        "sceneVisualSummaries": [
                            {
                                "sceneNumber": 1,
                                "summary": "젓가락으로 면과 밥을 들어 올리는 클로즈업",
                                "hookContribution": "훅",
                                "evidence": ["'비주얼은 최악인데 맛은 최고' 자막", "음식 클로즈업"],
                            }
                        ]
                    },
                },
            }
        )

        observations = {item["axis"]: item["insight"] for item in compact["reference_axis_observations"]}
        self.assertIn("첫 1.6초", observations["hook"])
        self.assertIn("시각적 혐오감", observations["message"])
        self.assertIn("저장 욕구", observations["reaction"])
        self.assertIn("CTA 자막", observations["cta"])
        self.assertIn("첫 1.6초", compact["reference_question_seed"][0]["insight"])


if __name__ == "__main__":
    unittest.main()
