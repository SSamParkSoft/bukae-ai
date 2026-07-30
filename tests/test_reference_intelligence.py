from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from src.platform.activities.reference_intelligence_activities import delete_ai_owned_reference_work_file
from src.platform.reference_intelligence.contracts import (
    COMMON_REFERENCE_RESULT_VERSION,
    INDIVIDUAL_REFERENCE_RESULT_VERSION,
    ReferenceIntelligenceContractError,
    build_common_reference_result,
    build_individual_reference_result,
    build_prompt_request,
    build_prompt_response,
)


SOURCE_1 = "11111111-1111-4111-8111-111111111111"
SOURCE_2 = "22222222-2222-4222-8222-222222222222"
ANALYSIS_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ANALYSIS_2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
COMMON_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
PROMPT_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


def _stored_result(source_id: str, analysis_id: str, role: str, editing: str) -> dict:
    return {
        "analysisVersion": "temporal.benchmark.v3",
        "hookSummary": "문제를 즉시 보여주는 훅",
        "persuasionStructureSummary": "hook > proof > cta",
        "targetAudienceGuess": "바쁜 사용자",
        "analysisRawPayload": {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "time_range": "00.00s - 05.00s",
                            "scene_role": role,
                            "visual_summary": "관찰된 장면",
                            "scene_point": "같은 역할을 수행한다",
                            "why_it_works": "근거가 보인다",
                            "camera_language": "close-up",
                            "transition_type": editing,
                            "subtitle_summary": "핵심 자막",
                            "narration_excerpt": "관찰된 멘트",
                        },
                        {
                            "scene_number": 2,
                            "time_range": "05.00s - 10.00s",
                            "scene_role": "cta",
                            "visual_summary": "행동 장면",
                            "scene_point": "다음 행동을 제시한다",
                            "why_it_works": "행동이 분명하다",
                            "camera_language": "medium-shot",
                            "transition_type": "hold",
                            "subtitle_summary": "행동 자막",
                            "narration_excerpt": "확인해 보세요",
                        },
                    ],
                    "pacingMetrics": {"avgCutDurationSec": 5.0, "cutCount": 2},
                }
            },
            "scene_pacing_metrics": {"avg_cut_duration_sec": 5.0, "cut_count": 2},
        },
        "benchmarkProfile": {"visual_style": "손 클로즈업", "editing_style": [editing], "subtitle_style_summary": "키워드 자막"},
        "benchmarkDna": {"cta_style": "direct"},
        "sourceId": source_id,
        "referenceAnalysisId": analysis_id,
    }


def _source() -> dict:
    return {
        "originalUrl": "https://www.youtube.com/shorts/abc123",
        "platform": "YOUTUBE",
        "platformVideoId": "abc123",
        "durationSec": 10,
    }


class ReferenceIntelligenceContractTest(unittest.TestCase):
    def test_individual_result_preserves_dynamic_framework_fields(self):
        result = build_individual_reference_result(
            _stored_result(SOURCE_1, ANALYSIS_1, "hook", "hard_cut"),
            reference_analysis_id=ANALYSIS_1,
            source_id=SOURCE_1,
            source=_source(),
        )

        self.assertEqual(result["schemaVersion"], INDIVIDUAL_REFERENCE_RESULT_VERSION)
        self.assertEqual(result["sourceId"], SOURCE_1)
        self.assertEqual(len(result["timeline"]), 2)
        self.assertTrue(result["frameworkSteps"])
        self.assertIn("techniques", result["frameworkSteps"][0])
        self.assertIn("metricExplanations", result["frameworkSteps"][0])
        self.assertIn("visual", result["style"])
        self.assertEqual(result["lenses"], [])

    def test_common_requires_beta_exactly_two_and_preserves_framework_tree(self):
        first = build_individual_reference_result(
            _stored_result(SOURCE_1, ANALYSIS_1, "hook", "hard_cut"),
            reference_analysis_id=ANALYSIS_1, source_id=SOURCE_1, source=_source(),
        )
        second = build_individual_reference_result(
            _stored_result(SOURCE_2, ANALYSIS_2, "hook", "dissolve"),
            reference_analysis_id=ANALYSIS_2, source_id=SOURCE_2, source=_source(),
        )
        result = build_common_reference_result(
            [first, second], common_analysis_id=COMMON_ID, plan="Beta",
        )

        self.assertEqual(result["schemaVersion"], COMMON_REFERENCE_RESULT_VERSION)
        self.assertEqual(result["sourceIds"], [SOURCE_1, SOURCE_2])
        self.assertTrue(result["patterns"])
        self.assertTrue(result["alternatives"])
        self.assertEqual(len(result["sourceSummaries"]), 2)
        self.assertTrue(result["sourceSummaries"][0]["frameworkTree"])

        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([first], common_analysis_id=COMMON_ID, plan="Beta")

    def test_pro_accepts_two_to_five_and_rejects_six(self):
        first = build_individual_reference_result(
            _stored_result(SOURCE_1, ANALYSIS_1, "hook", "hard_cut"),
            reference_analysis_id=ANALYSIS_1, source_id=SOURCE_1, source=_source(),
        )
        second = build_individual_reference_result(
            _stored_result(SOURCE_2, ANALYSIS_2, "hook", "dissolve"),
            reference_analysis_id=ANALYSIS_2, source_id=SOURCE_2, source=_source(),
        )
        self.assertEqual(len(build_common_reference_result([first, second], common_analysis_id=COMMON_ID, plan="Pro")["sourceIds"]), 2)
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([first, second, first, second, first, second], common_analysis_id=COMMON_ID, plan="Pro")

    def test_prompt_request_and_response_use_phase_and_text_only_contract(self):
        request = build_prompt_request(
            prompt_id=PROMPT_ID, source_type="individual", source_id=SOURCE_1,
            phase="PHASE_3", question_number=1, status="READY", prompt_text="텍스트 질문",
        )
        response = build_prompt_response(
            prompt_id=PROMPT_ID, source_type="individual", source_id=SOURCE_1,
            phase="PHASE_3", question_number=1, status="READY", prompt_text="텍스트 질문",
        )
        self.assertEqual(request["phase"], "PHASE_3")
        self.assertEqual(response["phase"], "PHASE_3")
        self.assertNotIn("stage", request)
        self.assertNotIn("stage", response)

    def test_cleanup_failure_branch_then_idempotent_success_preserves_source_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            work_file = Path(temp_dir) / "work.mp4"
            work_file.write_bytes(b"work")
            payload = {
                "schemaVersion": "reference-work-file-delete.v1",
                "sourceId": SOURCE_1,
                "workFileId": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                "workFilePath": str(work_file),
                "trigger": "failure_expiry",
                "persistenceAckId": None,
                "expiresAt": "2030-01-01T00:00:00Z",
                "idempotencyKey": "cleanup-1",
            }
            receipt = asyncio.run(delete_ai_owned_reference_work_file(payload))
            self.assertEqual(receipt["cleanupStatus"], "DELETED")
            self.assertEqual(receipt["sourceId"], SOURCE_1)
            self.assertFalse(work_file.exists())

            retry_receipt = asyncio.run(delete_ai_owned_reference_work_file(payload | {"trigger": "durable_expiry"}))
            self.assertEqual(retry_receipt["cleanupStatus"], "DELETED")
            self.assertEqual(retry_receipt["sourceId"], SOURCE_1)


if __name__ == "__main__":
    unittest.main()
