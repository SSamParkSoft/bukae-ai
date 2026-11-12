from __future__ import annotations

import asyncio
import hashlib
import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from src.platform.reference_ideation.runtime import (
    IDEATION_TYPES,
    REFERENCE_IDEATION_RESULT_VERSION,
    build_reference_ideation_input,
    build_reference_ideation_prompt,
    build_reference_ideation_result,
    generate_reference_ideation,
    reference_ideation_response_schema,
)
from src.agent.openai_client import OpenAIEmptyResponseError, OpenAIReferenceIdeationClient
from src.platform.reference_ideation.activities import analyze_reference_ideation


SOURCE_A = "11111111-1111-4111-8111-111111111111"
SOURCE_B = "22222222-2222-4222-8222-222222222222"
ANALYSIS_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ANALYSIS_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
IDEATION_ID = "33333333-3333-4333-8333-333333333333"
FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "reference-ideation-internal-v1"


def _summary(label: str) -> dict:
    return {
        "content": f"{label}의 주제를 설명한다.",
        "flow": f"{label}의 문제를 제시하고 해결 과정을 보여준다.",
        "threeLineSummary": [f"{label}의 핵심 주장 하나다.", f"{label}의 핵심 주장 둘이다.", f"{label}의 핵심 주장 셋이다."],
    }


def _input() -> dict:
    return {
        "schemaVersion": "reference-ideation-input.v1",
        "contractVersion": "reference-ideation.v1",
        "referenceIdeationId": IDEATION_ID,
        "sourceIds": [SOURCE_A, SOURCE_B],
        "sources": [
            {"sourceId": SOURCE_A, "referenceAnalysisId": ANALYSIS_A, "videoSummary": _summary("A영상")},
            {"sourceId": SOURCE_B, "referenceAnalysisId": ANALYSIS_B, "videoSummary": _summary("B영상")},
        ],
        "workflowId": "workflow-1",
        "runId": "run-1",
    }


def _topic(index: int) -> dict:
    return {
        "type": "TOPIC_STYLE_TRANSFER",
        "title": f"주제 전환 {index}",
        "direction": "한 레퍼런스의 주제를 다른 레퍼런스의 표현 방식으로 풀어낸다.",
        "explanation": "문제와 증거를 순서대로 배치해 구체적인 영상 흐름을 만든다.",
        "productionExample": "예를 들어 실제 장면에서 문제를 먼저 보여준 뒤 해결 과정을 증명한다.",
        "hookExample": "왜 이런 결과가 나오는지 지금 바로 보여드리겠습니다.",
        "derivationSummary": "A의 주제에 B의 표현 방식을 적용한 기획이다.",
    }


def _framework() -> dict:
    return {
        "type": "FRAMEWORK_APPLICATION",
        "title": "공통 구조를 새 문제에 적용하기",
        "direction": "두 영상의 공통 구조를 새로운 소재에 적용한다.",
        "frameworkExplanation": "두 영상 모두 문제를 제시하고 행동과 결과를 연결해 설득한다.",
        "sourceApplications": {"a": "A영상에서는 문제 뒤에 해결 방법을 보여준다.", "b": "B영상에서는 대결 뒤에 능력을 증명한다."},
        "expansionExplanation": "이 구조는 원래 소재를 벗어나 다른 문제에도 적용할 수 있다.",
        "expansionExample": "예를 들어 공부 습관의 실수를 보여주고 개선 결과를 증명한다.",
        "contentExample": {"title": "공부법의 겉모양과 실제 효과 비교", "developmentExplanation": "실수 장면과 개선 과정을 번갈아 보여준다."},
        "derivationSummary": "공통 프레임워크를 제3의 소재로 확장한 기획이다.",
    }


def _format() -> dict:
    return {
        "type": "FORMAT_CREATION",
        "title": "새는 자원을 추적하는 콘텐츠",
        "direction": "두 영상의 공통 원리를 자원이 새는 지점을 찾는 포맷으로 발전시킨다.",
        "sourcePrincipleExplanation": "A영상은 낭비 원인을 찾고 B영상은 능력의 증거를 반복해 원리를 드러낸다.",
        "newFormatExplanation": "매회 투입한 자원이 어디에서 줄어드는지 추적하고 화면 근거로 확인하는 포맷이다.",
        "applicationExamples": ["앱 사용 시간에서 집중력이 새는 순간 찾기", "식비에서 낭비가 생기는 장면 찾기", "운동 루틴에서 힘이 새는 구간 찾기", "업무 과정에서 시간이 새는 단계 찾기"],
        "sharedDevelopmentExplanation": "모든 사례를 투입 자원 제시, 누수 구간 관찰, 개선 결과 확인의 같은 순서로 전개한다.",
        "hookExample": "내 자원은 대체 어디에서 새고 있을까요?",
        "derivationSummary": "두 영상의 공통 원리를 새 콘텐츠 포맷으로 발전시킨 기획이다.",
    }


def _llm_response() -> dict:
    return {"ideas": [_topic(1), _topic(2), _framework(), _format()]}


class ReferenceIdeationContractTest(unittest.TestCase):
    def test_backend_bundle_digest_and_normal_fixture_are_consumed(self):
        manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text())
        self.assertEqual(manifest["bundleVersion"], "reference-ideation-internal-v1")
        expected_digest = "1a3fa92bfb8d7710a3308b4e10ff531bbf725aed9ab09586876f194add6117d4"
        self.assertEqual((FIXTURE_ROOT / "BUNDLE_DIGEST").read_text().strip(), expected_digest)
        sums_bytes = (FIXTURE_ROOT / "SHA256SUMS").read_bytes()
        self.assertEqual(hashlib.sha256(sums_bytes).hexdigest(), expected_digest)
        for line in sums_bytes.decode("utf-8").splitlines():
            digest, relative = line.split("  ", 1)
            self.assertEqual(hashlib.sha256((FIXTURE_ROOT / relative).read_bytes()).hexdigest(), digest)
        request = json.loads((FIXTURE_ROOT / "fixtures/request-valid.json").read_text())
        llm = json.loads((FIXTURE_ROOT / "fixtures/llm-result-valid.json").read_text())
        bound = json.loads((FIXTURE_ROOT / "fixtures/result-bound-valid.json").read_text())
        activity_result = json.loads((FIXTURE_ROOT / "fixtures/activity-result-valid.json").read_text())
        canonical = build_reference_ideation_input(request)
        self.assertEqual(build_reference_ideation_result(llm, source_ids=canonical["sourceIds"]), bound)
        self.assertEqual(activity_result["result"]["schemaVersion"], "reference-ideation.v1")
        self.assertEqual([idea["type"] for idea in activity_result["result"]["ideas"]], list(IDEATION_TYPES))
        self.assertEqual(activity_result["result"]["ideas"][0]["topicSourceId"], SOURCE_A)
        self.assertEqual(set(activity_result), {
            "schemaVersion", "contractVersion", "referenceIdeationId", "sourceIds",
            "workflowId", "runId", "applicationAttempt", "result",
        })

    def test_backend_bundle_schemas_execute_against_request_llm_bound_and_activity(self):
        load = lambda relative: json.loads((FIXTURE_ROOT / relative).read_text())
        request_schema = load("schemas/input.schema.json")
        activity_schema = load("schemas/activity-result.schema.json")
        request = load("fixtures/request-valid.json")
        llm = load("fixtures/llm-result-valid.json")
        bound = load("fixtures/result-bound-valid.json")
        activity_result = load("fixtures/activity-result-valid.json")
        checker = FormatChecker()
        Draft202012Validator(request_schema, format_checker=checker).validate(request)
        Draft202012Validator(load("schemas/llm-result.schema.json"), format_checker=checker).validate(llm)
        Draft202012Validator(activity_schema, format_checker=checker).validate(activity_result)
        bound_envelope = dict(activity_result)
        bound_envelope["result"] = bound
        Draft202012Validator(activity_schema, format_checker=checker).validate(bound_envelope)

    def test_backend_bundle_rejection_inventory_executes_as_schema_failures(self):
        manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text())
        required_inventory = {
            "schemas/input.schema.json", "schemas/llm-result.schema.json", "schemas/result.schema.json",
            "schemas/activity-result.schema.json", "fixtures/request-valid.json", "fixtures/llm-result-valid.json",
            "fixtures/result-bound-valid.json", "fixtures/activity-result-valid.json",
            "fixtures/request-invalid-version.json", "fixtures/request-invalid-source-order.json",
            "fixtures/activity-result-invalid-envelope.json", "fixtures/llm-result-invalid-extra.json",
            "fixtures/llm-result-invalid-missing.json", "fixtures/llm-result-invalid-order.json",
            "fixtures/result-bound-invalid-role.json", "manifest.json", "SHA256SUMS", "BUNDLE_DIGEST",
        }
        self.assertTrue(required_inventory.issubset(set(manifest["inventory"])))
        rejection_fixtures = set(manifest["rejectionFixtures"])
        schema_rejections = set(manifest["schemaRejectionFixtures"])
        relational_rejections = set(manifest["relationalRejectionFixtures"])
        self.assertEqual(schema_rejections | relational_rejections, rejection_fixtures)
        self.assertFalse(schema_rejections & relational_rejections)
        self.assertEqual(rejection_fixtures, {
            "fixtures/request-invalid-version.json", "fixtures/request-invalid-source-order.json",
            "fixtures/activity-result-invalid-envelope.json", "fixtures/llm-result-invalid-extra.json",
            "fixtures/llm-result-invalid-missing.json", "fixtures/llm-result-invalid-order.json",
            "fixtures/result-bound-invalid-role.json",
        })
        schemas = {
            "request": Draft202012Validator(json.loads((FIXTURE_ROOT / "schemas/input.schema.json").read_text())),
            "llm": Draft202012Validator(json.loads((FIXTURE_ROOT / "schemas/llm-result.schema.json").read_text())),
            "activity": Draft202012Validator(json.loads((FIXTURE_ROOT / "schemas/activity-result.schema.json").read_text())),
            "bound": Draft202012Validator(json.loads((FIXTURE_ROOT / "schemas/result.schema.json").read_text())),
        }
        for relative in schema_rejections:
            if relative.startswith("fixtures/request"):
                validator = schemas["request"]
            elif relative.startswith("fixtures/llm"):
                validator = schemas["llm"]
            elif relative.startswith("fixtures/result-bound"):
                validator = schemas["bound"]
            else:
                validator = schemas["activity"]
            with self.subTest(relative=relative), self.assertRaises(ValidationError):
                validator.validate(json.loads((FIXTURE_ROOT / relative).read_text()))

        invalid_order = json.loads((FIXTURE_ROOT / "fixtures/request-invalid-source-order.json").read_text())
        with self.assertRaises(ValueError):
            build_reference_ideation_input(invalid_order)
        invalid_llm_order = json.loads((FIXTURE_ROOT / "fixtures/llm-result-invalid-order.json").read_text())
        with self.assertRaises(ValueError):
            build_reference_ideation_result(invalid_llm_order, source_ids=[SOURCE_A, SOURCE_B])
        invalid_bound_role = json.loads((FIXTURE_ROOT / "fixtures/result-bound-invalid-role.json").read_text())
        self.assertNotEqual(
            (invalid_bound_role["ideas"][0]["topicSourceId"], invalid_bound_role["ideas"][0]["styleSourceId"]),
            (SOURCE_A, SOURCE_B),
        )

    def test_input_keeps_only_two_ordered_summary_sources(self):
        value = build_reference_ideation_input(_input())
        self.assertEqual(value["sourceIds"], [SOURCE_A, SOURCE_B])
        self.assertEqual(value["sources"][0]["videoSummary"], _summary("A영상"))
        invalid = deepcopy(_input())
        invalid["sources"][0]["videoSummary"]["transcriptSegments"] = []
        with self.assertRaises(ValueError):
            build_reference_ideation_input(invalid)

    def test_relational_source_order_and_system_role_binding_are_contract_checks(self):
        invalid = deepcopy(_input())
        invalid["sources"][0], invalid["sources"][1] = invalid["sources"][1], invalid["sources"][0]
        with self.assertRaises(ValueError):
            build_reference_ideation_input(invalid)
        result = build_reference_ideation_result(_llm_response(), source_ids=[SOURCE_A, SOURCE_B])
        self.assertEqual((result["ideas"][0]["topicSourceId"], result["ideas"][0]["styleSourceId"]), (SOURCE_A, SOURCE_B))
        self.assertEqual((result["ideas"][1]["topicSourceId"], result["ideas"][1]["styleSourceId"]), (SOURCE_B, SOURCE_A))

    def test_result_binds_source_roles_and_exact_2_plus_1_plus_1_order(self):
        result = build_reference_ideation_result(_llm_response(), source_ids=[SOURCE_A, SOURCE_B])
        self.assertEqual(result["schemaVersion"], REFERENCE_IDEATION_RESULT_VERSION)
        self.assertEqual([idea["type"] for idea in result["ideas"]], [*IDEATION_TYPES])
        self.assertEqual(result["ideas"][0]["topicSourceId"], SOURCE_A)
        self.assertEqual(result["ideas"][0]["styleSourceId"], SOURCE_B)
        self.assertEqual(result["ideas"][1]["topicSourceId"], SOURCE_B)
        self.assertEqual(result["ideas"][1]["styleSourceId"], SOURCE_A)
        self.assertNotIn("topicSourceId", result["ideas"][2])

    def test_output_rejects_structure_and_unknown_keys(self):
        invalid = _llm_response()
        invalid["ideas"][3]["applicationExamples"] = invalid["ideas"][3]["applicationExamples"][:3]
        with self.assertRaises(ValueError):
            build_reference_ideation_result(invalid, source_ids=[SOURCE_A, SOURCE_B])
        invalid = _llm_response()
        invalid["ideas"][0]["topicSourceId"] = SOURCE_A
        with self.assertRaises(ValueError):
            build_reference_ideation_result(invalid, source_ids=[SOURCE_A, SOURCE_B])

    def test_prompt_contains_all_summary_fields_but_no_detail_or_identifiers(self):
        prompt = build_reference_ideation_prompt(_input())
        self.assertIn("videoSummary", prompt)
        self.assertIn("threeLineSummary", prompt)
        self.assertIn("A영상", prompt)
        self.assertIn("B영상", prompt)
        self.assertIn("음식 원가 분석 영상과 패션 리뷰 영상", prompt)
        self.assertIn("클로드 토큰 절약 영상과 바벨로우 자세 교정 영상", prompt)
        for field in ("title", "direction", "developmentExplanation", "derivationSummary", "sourcePrincipleExplanation", "sourceApplications.a", "sourceApplications.b"):
            self.assertIn(field, prompt)
        self.assertIn("A영상에서 추출한 원리", prompt)
        self.assertIn("B영상에서 추출한 원리", prompt)
        self.assertNotIn("transcriptSegments", prompt)
        self.assertNotIn("scenes", prompt)
        self.assertNotIn(SOURCE_A, prompt)
        self.assertNotIn("workflow-1", prompt)

    def test_prompt_prioritizes_ideas_over_shooting_details(self):
        prompt = build_reference_ideation_prompt(_input())
        self.assertIn("hookExample은 영상 첫 대사로 사용할 한 문장", prompt)
        self.assertIn("direction은 새로운 결합이나 발상을 한 문장", prompt)
        self.assertIn("연결에서 발견되는 의외성", prompt)
        self.assertIn("촬영 순서·화면 배치·라운드별 구성", prompt)
        self.assertNotIn("장면으로 말하는 hookExample", prompt)
        self.assertNotIn("설명은 구체적인 여러 문단을 허용", prompt)

    def test_schema_is_closed_and_excludes_system_source_role_fields(self):
        schema = reference_ideation_response_schema()
        self.assertEqual(schema["required"], ["ideas"])
        self.assertFalse(schema["additionalProperties"])
        serialized = json.dumps(schema, ensure_ascii=False)
        self.assertNotIn("topicSourceId", serialized)
        self.assertNotIn("styleSourceId", serialized)
        self.assertIn("anyOf", serialized)
        self.assertNotIn("oneOf", serialized)


class ReferenceIdeationRuntimeTest(unittest.IsolatedAsyncioTestCase):
    async def test_single_primary_call(self):
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(return_value=_llm_response()))
        with patch("src.platform.reference_ideation.runtime.settings.reference_ideation_model", "configured-model"), patch(
            "src.platform.reference_ideation.runtime.settings.reference_ideation_reasoning_effort", "low"
        ):
            result = await generate_reference_ideation(_input(), client=client)
        self.assertEqual(len(result["ideas"]), 4)
        self.assertEqual(client.generate_json_structured_async.await_count, 1)
        call = client.generate_json_structured_async.await_args.kwargs
        self.assertEqual(call["model_name"], "configured-model")
        self.assertEqual(call["reasoning_effort"], "low")

    async def test_empty_primary_retries_three_total(self):
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(side_effect=[None, None, _llm_response()]))
        with patch("src.platform.reference_ideation.runtime.asyncio.sleep", new=AsyncMock()) as sleep:
            await generate_reference_ideation(_input(), client=client)
        self.assertEqual(client.generate_json_structured_async.await_count, 3)
        self.assertEqual(sleep.await_count, 2)

    async def test_structurally_empty_object_is_terminal_without_retry(self):
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(return_value={}))
        with self.assertRaises(ValueError):
            await generate_reference_ideation(_input(), client=client)
        self.assertEqual(client.generate_json_structured_async.await_count, 1)

    async def test_activity_envelope_binds_transport_metadata_and_attempt(self):
        with patch(
            "src.platform.reference_ideation.activities.generate_reference_ideation",
            new=AsyncMock(return_value={"schemaVersion": "reference-ideation.v1", "ideas": []}),
        ), patch(
            "src.platform.activities.reference_intelligence_activities.activity.info",
            return_value=SimpleNamespace(attempt=2),
        ):
            result = await analyze_reference_ideation(_input())
        self.assertEqual(result["schemaVersion"], "reference-ideation-activity-result.v1")
        self.assertEqual(result["referenceIdeationId"], IDEATION_ID)
        self.assertEqual(result["sourceIds"], [SOURCE_A, SOURCE_B])
        self.assertEqual(result["applicationAttempt"], 2)

    async def test_malformed_or_refusal_is_terminal_without_retry(self):
        for failure in (ValueError("invalid JSON"), RuntimeError("refusal")):
            client = SimpleNamespace(generate_json_structured_async=AsyncMock(side_effect=failure))
            with self.subTest(failure=failure), self.assertRaises(type(failure)):
                await generate_reference_ideation(_input(), client=client)
            self.assertEqual(client.generate_json_structured_async.await_count, 1)

    async def test_korean_validation_repair_preserves_valid_ideas(self):
        first = _llm_response()
        first["ideas"][0]["title"] = "Title without Korean"
        repaired = _llm_response()
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(side_effect=[first, repaired]))
        result = await generate_reference_ideation(_input(), client=client)
        self.assertEqual(result["ideas"][0]["title"], repaired["ideas"][0]["title"])
        self.assertEqual(result["ideas"][1]["title"], first["ideas"][1]["title"])
        self.assertEqual(client.generate_json_structured_async.await_count, 2)
        repair_prompt = client.generate_json_structured_async.await_args_list[1].kwargs["prompt"]
        self.assertIn("ideas[0]", repair_prompt)
        self.assertIn("A영상 videoSummary", repair_prompt)
        self.assertIn("B영상 videoSummary", repair_prompt)
        self.assertIn("음식 원가 분석 영상과 패션 리뷰 영상", repair_prompt)

    async def test_korean_only_failure_is_terminal_after_three_repairs(self):
        from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError
        invalid = _llm_response()
        invalid["ideas"][0]["title"] = "Title without Korean"
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(return_value=invalid))
        with self.assertRaises(ReferenceIntelligenceContractError) as caught:
            await generate_reference_ideation(_input(), client=client)
        self.assertEqual(caught.exception.rule, "KOREAN_NARRATIVE_REQUIRED")
        self.assertEqual(client.generate_json_structured_async.await_count, 4)

    async def test_activity_failure_envelope_classifies_output_and_provider_only(self):
        from temporalio.exceptions import ApplicationError
        from src.agent.openai_client import OpenAIMalformedResponseError
        from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError
        transient = RuntimeError("secret provider message")
        transient.status_code = 503
        failures = [
            (ReferenceIntelligenceContractError("bad language", rule="KOREAN_NARRATIVE_REQUIRED"), "KOREAN_NARRATIVE_REQUIRED", "VALIDATION"),
            (ReferenceIntelligenceContractError("bad shape"), "MODEL_OUTPUT_INVALID", "VALIDATION"),
            (OpenAIMalformedResponseError("bad JSON"), "MODEL_OUTPUT_INVALID", "VALIDATION"),
            (transient, "PROVIDER_TEMPORARY_ERROR", "GEMINI"),
            (ValueError("internal serializer"), "INTERNAL", "INTERNAL"),
            (RuntimeError("429 timeout"), "INTERNAL", "INTERNAL"),
        ]
        for exc, code, stage in failures:
            with self.subTest(code=code), patch(
                "src.platform.reference_ideation.activities.generate_reference_ideation", new=AsyncMock(side_effect=exc),
            ), self.assertRaises(ApplicationError) as caught:
                await analyze_reference_ideation(_input())
            error = caught.exception
            self.assertEqual(error.type, "ReferenceIdeationFailure")
            self.assertTrue(error.non_retryable)
            self.assertEqual(error.details[0], {
                "schemaVersion": "reference-ideation.activity-error.v1", "code": code, "retryable": False,
                "referenceIdeationId": IDEATION_ID, "sourceIds": [SOURCE_A, SOURCE_B],
                "workflowId": "workflow-1", "runId": "run-1", "applicationAttempt": 1, "stage": stage,
            })
            self.assertNotIn(str(exc), str(error))

    async def test_repair_empty_response_has_its_own_three_call_budget(self):
        invalid = _llm_response()
        invalid["ideas"][0]["title"] = "Title without Korean"
        client = SimpleNamespace(generate_json_structured_async=AsyncMock(side_effect=[invalid, None, None, None]))
        with patch("src.platform.reference_ideation.runtime.asyncio.sleep", new=AsyncMock()), self.assertRaises(OpenAIEmptyResponseError):
            await generate_reference_ideation(_input(), client=client)
        self.assertEqual(client.generate_json_structured_async.await_count, 4)


class OpenAIReferenceIdeationAdapterTest(unittest.IsolatedAsyncioTestCase):
    async def test_responses_request_uses_strict_schema_no_web_or_verbosity_override(self):
        captured = {}

        class FakeResponses:
            async def create(self, **kwargs):
                captured.update(kwargs)
                return SimpleNamespace(status="completed", output_text=json.dumps(_llm_response(), ensure_ascii=False))

        class FakeClient:
            def __init__(self, **kwargs):
                captured["client"] = kwargs
                self.responses = FakeResponses()

            async def close(self):
                captured["closed"] = True

        with patch("src.agent.openai_client.AsyncOpenAI", FakeClient), patch("src.agent.openai_client.settings.openai_api_key", "test-key"):
            response = await OpenAIReferenceIdeationClient().generate_json_structured_async(
                system_instruction="system", prompt="prompt", schema=reference_ideation_response_schema(),
                model_name="gpt-5.6-sol", reasoning_effort="low", max_output_tokens=16000,
            )
        self.assertEqual(response["ideas"][0]["type"], "TOPIC_STYLE_TRANSFER")
        self.assertEqual(captured["client"]["max_retries"], 0)
        self.assertEqual(captured["model"], "gpt-5.6-sol")
        self.assertEqual(captured["reasoning"], {"effort": "low"})
        self.assertEqual(captured["tools"], [])
        self.assertFalse(captured["store"])
        self.assertTrue(captured["text"]["format"]["strict"])
        self.assertNotIn("verbosity", captured["text"])
        self.assertTrue(captured["closed"])
