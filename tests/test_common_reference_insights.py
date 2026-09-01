from __future__ import annotations

import hashlib
import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from google.genai import _common, models, types

from src.platform.reference_intelligence.common_insights import (
    _CANDIDATE_SCHEMA,
    _RESEARCH_SCHEMA,
    _SELECTION_SCHEMA,
    synthesize_common_reference_insights,
)
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    build_common_reference_result,
)


SOURCE_1 = "11111111-1111-4111-8111-111111111111"
SOURCE_2 = "22222222-2222-4222-8222-222222222222"
ANALYSIS_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ANALYSIS_2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def _mldev_wire_payload(schema: dict) -> dict:
    parameters = types._GenerateContentParameters(
        model="gemini-3.5-flash-lite",
        contents="offline schema regression",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=deepcopy(schema),
        ),
    )
    payload = models._GenerateContentParameters_to_mldev(
        SimpleNamespace(vertexai=False), parameters, None, parameters
    )
    payload.pop("_url", None)
    return _common.convert_to_dict(payload)


def _schema_keyword_paths(value: object, *, path: str = "$") -> list[str]:
    if isinstance(value, dict):
        paths = [
            f"{path}.{key}"
            for key in value
            if key in {"additionalProperties", "additional_properties"}
        ]
        for key, item in value.items():
            paths.extend(_schema_keyword_paths(item, path=f"{path}.{key}"))
        return paths
    if isinstance(value, list):
        return [
            child_path
            for index, item in enumerate(value)
            for child_path in _schema_keyword_paths(item, path=f"{path}[{index}]")
        ]
    return []


def _completed(source_id: str, analysis_id: str, *, end_sec: float = 5.0) -> dict:
    observation = f"{analysis_id}의 첫 장면에서 제품과 행동이 이어진다"
    return {
        "schemaVersion": "reference-analysis-activity-result.v3",
        "contractVersion": "reference_analysis.v3",
        "referenceAnalysisId": analysis_id,
        "sourceId": source_id,
        "result": {
            "schemaVersion": "reference_analysis.v3",
            "videoSummary": {"content": "내용", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
            "transcriptSegments": [{"id": "t-1", "startSec": 0.0, "endSec": end_sec, "text": "보이는 행동을 바로 말한다"}],
            "scenes": [{"id": "s-1", "startSec": 0.0, "endSec": end_sec, "subject": "제품", "action": "사용", "camera": "근접", "framing": "클로즈업", "composition": "중앙", "captionSignals": [], "audioSignals": [], "visibleContent": "제품 사용", "narrativeFunction": "관심 유도"}],
            "frameworkStages": [{
                "id": "stage-1", "name": "훅", "role": "hook", "contentSummary": "관찰", "integratedInterpretation": "관찰을 행동으로 연결한다",
                "videoEvidence": [{"referenceAnalysisId": analysis_id, "frameworkStageId": "stage-1", "startSec": 0.0, "endSec": end_sec, "observation": observation}],
            }],
        },
    }


def _evidence(analysis_id: str, *, role: str | None = None) -> dict:
    observation = f"{analysis_id}의 첫 장면에서 제품과 행동이 이어진다"
    value = {
        "evidenceRef": {
            "referenceAnalysisId": analysis_id,
            "frameworkStageId": "stage-1",
            "startSec": 0.0,
            "endSec": 5.0,
            "observationSha256": hashlib.sha256(observation.encode("utf-8")).hexdigest(),
        },
        "observation": observation,
    }
    if role is not None:
        value["structuralRole"] = role
    return value


def _insight(index: int) -> dict:
    evidence = [_evidence(ANALYSIS_1), _evidence(ANALYSIS_2)]
    return {
        "title": f"인사이트 {index}", "concept": f"개념 {index}", "abstraction": f"추상 구조 {index}", "transfer": f"제작 적용 {index}",
        "creativeRecombination": {
            "intent": "행동을 빠르게 이해시킨다",
            "elements": [_evidence(ANALYSIS_1, role="행동 시작 장치"), _evidence(ANALYSIS_2, role="효과 확인 장치")],
            "expectedEffect": "첫 시청에서 다음 행동을 기대하게 한다",
        },
        "evidence": evidence,
    }


class CommonReferenceInsightsTest(unittest.IsolatedAsyncioTestCase):
    def test_common_response_schemas_have_no_additional_properties_in_complete_mldev_payload(self):
        payloads = {
            "candidate": _mldev_wire_payload(_CANDIDATE_SCHEMA),
            "selection": _mldev_wire_payload(_SELECTION_SCHEMA),
            "research": _mldev_wire_payload(_RESEARCH_SCHEMA),
        }

        for name, payload in payloads.items():
            with self.subTest(schema=name):
                schema = payload["generationConfig"]["responseSchema"]
                self.assertEqual(_schema_keyword_paths(schema), [])

        research_request = payloads["candidate"]["generationConfig"]["responseSchema"]["properties"]["researchRequest"]
        self.assertEqual(research_request["type"], "STRING")
        self.assertTrue(research_request["nullable"])
        external_evidence = payloads["selection"]["generationConfig"]["responseSchema"]["properties"]["insights"]["items"]["properties"]["externalEvidence"]
        self.assertEqual(external_evidence["type"], "ARRAY")
        self.assertTrue(external_evidence["nullable"])
        self.assertIn("items", external_evidence)

    def test_canonical_v3_fixture_manifest_and_completed_common_shape(self):
        fixture_dir = Path(__file__).parent / "fixtures" / "reference-analysis-common-insights-20260828"
        expected_digest = (fixture_dir / "BUNDLE_DIGEST").read_text(encoding="utf-8").strip()
        sums = (fixture_dir / "SHA256SUMS").read_bytes()
        self.assertEqual(hashlib.sha256(sums).hexdigest(), expected_digest)
        for line in sums.decode("utf-8").splitlines():
            digest, filename = line.split("  ", 1)
            self.assertEqual(hashlib.sha256((fixture_dir / filename).read_bytes()).hexdigest(), digest)
        common = json.loads((fixture_dir / "fixtures" / "result-valid-3.json").read_text(encoding="utf-8"))
        self.assertEqual(build_common_reference_result([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], common)["schemaVersion"], "reference-common.v3")

    async def test_generates_four_grounded_v3_insights_and_uses_full_context(self):
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": None},
            {"insights": [_insight(index) for index in range(4)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock()
        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)
        self.assertEqual(result["schemaVersion"], "reference-common.v3")
        self.assertEqual(len(result["insights"]), 4)
        prompt = client.generate_json_structured_async.await_args_list[0].kwargs["prompt"]
        self.assertIn("transcriptSegments", prompt)
        self.assertIn("scenes", prompt)
        self.assertEqual(client.generate_json_structured_async.await_count, 2)

    async def test_invalid_cardinality_is_terminal_without_padding_or_retry(self):
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": None},
            {"insights": [_insight(0)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock()
        with self.assertRaises(ReferenceIntelligenceContractError):
            await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)
        self.assertEqual(client.generate_json_structured_async.await_count, 2)

    async def test_research_failure_or_ungrounded_external_evidence_is_omitted(self):
        candidate = _insight(0)
        candidate["externalEvidence"] = [{"claim": "근거", "sourceTitle": "출처", "publisher": "발행", "url": "http://invalid.example"}]
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": "외부 근거"},
            {"insights": [candidate, _insight(1), _insight(2), _insight(3)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock(side_effect=RuntimeError("research unavailable"))
        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)
        self.assertNotIn("externalEvidence", result["insights"][0])

    def test_rejects_unresolvable_evidence_and_empty_external_array(self):
        raw = {"schemaVersion": "reference-common.v3", "sourceIds": [SOURCE_1, SOURCE_2], "insights": [_insight(index) for index in range(3)]}
        raw["insights"][0]["evidence"][0]["observation"] = "바꾼 관찰"
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], raw)
        raw = {"schemaVersion": "reference-common.v3", "sourceIds": [SOURCE_1, SOURCE_2], "insights": [_insight(index) for index in range(3)]}
        raw["insights"][0]["externalEvidence"] = []
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], raw)
        raw = {"schemaVersion": "reference-common.v3", "sourceIds": [SOURCE_1, SOURCE_2], "insights": [_insight(index) for index in range(3)]}
        raw["insights"][0]["unexpected"] = "must remain rejected canonically"
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], raw)
