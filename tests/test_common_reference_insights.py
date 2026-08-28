from __future__ import annotations

import unittest
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock

from src.platform.reference_intelligence.common_insights import synthesize_common_reference_insights
from src.platform.reference_intelligence.contracts import ReferenceIntelligenceContractError


SOURCE_1 = "11111111-1111-4111-8111-111111111111"
SOURCE_2 = "22222222-2222-4222-8222-222222222222"
ANALYSIS_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ANALYSIS_2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def _completed(source_id: str, analysis_id: str, *, end_sec: float = 5.0) -> dict:
    return {
        "schemaVersion": "reference-analysis-activity-result.v3",
        "contractVersion": "reference_analysis.v3",
        "referenceAnalysisId": analysis_id,
        "sourceId": source_id,
        "result": {
            "schemaVersion": "reference_analysis.v3",
            "videoSummary": {"content": "내용", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
            "frameworkStages": [{
                "id": "stage-1", "name": "훅", "role": "hook", "contentSummary": "관찰", "integratedInterpretation": "관찰을 행동으로 연결한다",
                "videoEvidence": [{"referenceAnalysisId": analysis_id, "frameworkStageId": "stage-1", "startSec": 0.0, "endSec": end_sec, "observation": "첫 장면에 제품과 행동이 이어진다"}],
            }],
        },
    }


def _insight(index: int) -> dict:
    return {
        "title": f"인사이트 {index}", "concept": f"개념 {index}", "abstraction": f"추상 {index}", "transfer": f"전이 {index}",
        "lineage": [
            {"referenceAnalysisId": ANALYSIS_1, "frameworkStageId": "stage-1", "startSec": 0.0, "endSec": 5.0},
            {"referenceAnalysisId": ANALYSIS_2, "frameworkStageId": "stage-1", "startSec": 0.0, "endSec": 5.0},
        ],
    }


class CommonReferenceInsightsTest(unittest.IsolatedAsyncioTestCase):
    def test_canonical_fixture_manifest_and_completed_common_shape(self):
        fixture_dir = Path(__file__).parent / "fixtures" / "reference-analysis-common-insights-20260827"
        expected_digest = (fixture_dir / "BUNDLE_DIGEST").read_text(encoding="utf-8").strip()
        sums = (fixture_dir / "SHA256SUMS").read_bytes()
        self.assertEqual(hashlib.sha256(sums).hexdigest(), expected_digest)
        for line in sums.decode("utf-8").splitlines():
            digest, filename = line.split("  ", 1)
            self.assertEqual(hashlib.sha256((fixture_dir / filename).read_bytes()).hexdigest(), digest)
        common = json.loads((fixture_dir / "common-v2-completed.json").read_text(encoding="utf-8"))
        first = _completed("00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0000-000000000001", end_sec=1.0)
        second = _completed("00000000-0000-0000-0000-000000000004", "00000000-0000-0000-0000-000000000003", end_sec=1.0)
        from src.platform.reference_intelligence.contracts import build_common_reference_result
        self.assertEqual(build_common_reference_result([first, second], common)["schemaVersion"], "reference-common.v2")
        basic_public_completed = json.loads((fixture_dir / "basic-v3-public-completed.json").read_text(encoding="utf-8"))
        basic_public_failed = json.loads((fixture_dir / "basic-v3-public-failed.json").read_text(encoding="utf-8"))
        common_public_completed = json.loads((fixture_dir / "common-v2-public-completed.json").read_text(encoding="utf-8"))
        common_public_failed = json.loads((fixture_dir / "common-v2-public-failed.json").read_text(encoding="utf-8"))
        manifest = json.loads((fixture_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(basic_public_completed), set(manifest["basicPublicKeys"]))
        self.assertEqual(set(basic_public_failed), set(manifest["basicPublicKeys"]))
        self.assertEqual(set(common_public_completed), set(manifest["commonPublicKeys"]))
        self.assertEqual(set(common_public_failed), set(manifest["commonPublicKeys"]))
        self.assertIsNone(basic_public_failed["result"])
        self.assertEqual(common_public_failed["failure"], manifest["terminalFailure"])

    async def test_generates_six_candidates_then_normal_four_without_research(self):
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": None},
            {"insights": [_insight(index) for index in range(4)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock()

        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)

        self.assertEqual(result["schemaVersion"], "reference-common.v2")
        self.assertEqual(len(result["insights"]), 4)
        self.assertEqual(client.generate_json_structured_async.await_count, 2)
        client.generate_grounded_json_structured_async.assert_not_awaited()

    async def test_retries_selection_once_and_accepts_zero_to_four_after_retry(self):
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": None},
            {"insights": [_insight(0)]},
            {"insights": []},
        ])
        client.generate_grounded_json_structured_async = AsyncMock()

        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)

        self.assertEqual(result["insights"], [])
        self.assertEqual(client.generate_json_structured_async.await_count, 3)

    async def test_research_failure_is_omitted_but_candidate_failure_is_terminal(self):
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": "외부 근거"},
            {"insights": [_insight(index) for index in range(4)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock(side_effect=RuntimeError("research unavailable"))
        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)
        self.assertEqual(len(result["insights"]), 4)

        client.generate_json_structured_async = AsyncMock(return_value={"candidates": [_insight(0)], "researchRequest": None})
        with self.assertRaises(ReferenceIntelligenceContractError):
            await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)

    async def test_invalid_grounded_citation_is_omitted_not_persisted(self):
        candidate = _insight(0)
        candidate["externalEvidence"] = [{"claim": "근거", "sourceTitle": "출처", "publisher": "발행", "url": "http://invalid.example"}]
        client = type("Client", (), {})()
        client.generate_json_structured_async = AsyncMock(side_effect=[
            {"candidates": [_insight(index) for index in range(6)], "researchRequest": "외부 근거"},
            {"insights": [candidate, _insight(1), _insight(2), _insight(3)]},
        ])
        client.generate_grounded_json_structured_async = AsyncMock(return_value={"externalEvidence": candidate["externalEvidence"]})
        result = await synthesize_common_reference_insights([_completed(SOURCE_1, ANALYSIS_1), _completed(SOURCE_2, ANALYSIS_2)], client=client)
        self.assertNotIn("externalEvidence", result["insights"][0])
