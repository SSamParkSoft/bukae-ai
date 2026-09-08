import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.planning import slot_readiness as slot_readiness_module
from src.platform.planning.slot_readiness import SlotReadinessEvaluationError, evaluate_product_promotion_readiness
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


class FastPt1QuestionEngineTest(unittest.TestCase):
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
        invalid["planning_readiness"]["next_question"]["options"] = invalid["planning_readiness"]["next_question"]["options"][:2]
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


if __name__ == "__main__":
    unittest.main()
