from __future__ import annotations

import unittest
import inspect
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext, BenchmarkAnalysisEngineResult
from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectBenchmarkAnalysisEngine
from src.platform.benchmark.prompts.reference_analysis_prompt import (
    REFERENCE_ANALYSIS_RESPONSE_SCHEMA,
    build_reference_analysis_prompt,
)
from src.platform.benchmark.source_materializer import normalize_duration_sec
from src.platform.benchmark.engines.gemini_direct_engine import duration_sec_to_json_number
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    build_reference_analysis_result,
)


REFERENCE_ANALYSIS_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE_ID = "11111111-1111-4111-8111-111111111111"


def _payload() -> dict:
    observation = {
        "startSec": 0.0,
        "endSec": 1.0,
        "sceneIds": ["scene-1"],
        "choice": "첫 장면을 close-up으로 제시",
        "pattern": "핵심 대상이 중앙에 배치됨",
        "effect": "시선을 고정함",
        "role": "attention",
        "intensity": "medium",
    }
    return {
        "schemaVersion": "reference_analysis.v2",
        "videoSummary": {"content": "요약", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
        "transcriptSegments": [{"id": "t1", "startSec": 0.0, "endSec": 1.0, "text": "통합 대사"}],
        "scenes": [
            {
                "id": "scene-1", "startSec": 0.0, "endSec": 1.0,
                "subject": "제품", "action": "제품을 보여줌", "camera": "close-up",
                "framing": "single subject", "composition": "중앙 배치",
                "captionSignals": ["하단 자막"], "audioSignals": ["효과음"],
                "visibleContent": "제품이 화면에 보임", "narrativeFunction": "주의를 끎",
            },
            {
                "id": "scene-2", "startSec": 1.0, "endSec": 84.5,
                "subject": "사용자", "action": "제품을 사용함", "camera": "medium",
                "framing": "two shot", "composition": "전경과 배경",
                "captionSignals": [], "audioSignals": [],
                "visibleContent": "사용 장면이 이어짐", "narrativeFunction": "해결을 보여줌",
            },
        ],
        "frameworkStages": [{
            "id": "stage-1", "name": "훅", "startSec": 0.0, "endSec": 84.5,
            "role": "hook", "contentSummary": "첫 장면과 해결", "sceneIds": ["scene-1", "scene-2"],
            "transcriptSegmentIds": ["t1"],
            "style": {key: [observation] for key in ("camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion")},
        }],
        "overallStyle": {
            "summary": "스타일", "visualTone": "톤", "editingRhythm": "리듬",
            "captionStrategy": "자막", "soundStrategy": "소리", "emotionalArc": "감정",
        },
        "exportPrompt": "구조를 참고하되 원본을 복제하지 않는 새 영상",
    }


class ReferenceAnalysisContractTest(unittest.TestCase):
    def test_reference_prompt_and_json_boundary_use_canonical_decimal(self):
        prompt = build_reference_analysis_prompt(duration_sec=Decimal("84.500"))
        self.assertIn("84.500 seconds", prompt)
        self.assertIn("0 <= startSec < endSec <= 84.500", prompt)
        self.assertEqual(Decimal(str(duration_sec_to_json_number(Decimal("84.123")))), Decimal("84.123"))
        self.assertEqual(Decimal(str(duration_sec_to_json_number(Decimal("180.000")))), Decimal("180.000"))

    def test_prompt_and_schema_freeze_scene_first_v2_shape(self):
        prompt = build_reference_analysis_prompt(duration_sec=Decimal("84.500"))
        for field in (
            "subject", "action", "camera", "framing", "composition",
            "captionSignals", "audioSignals", "visibleContent", "narrativeFunction",
        ):
            self.assertIn(field, prompt)
        self.assertIn("sceneIds", prompt)
        self.assertIn("choice", prompt)
        self.assertIn("pattern", prompt)
        self.assertIn("effect", prompt)
        self.assertNotIn("think step by step", prompt.lower())
        self.assertEqual(
            REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["schemaVersion"]["enum"],
            ["reference_analysis.v2"],
        )
        self.assertEqual(
            REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["scenes"]["items"]["required"],
            ["id", "startSec", "endSec", "subject", "action", "camera", "framing", "composition",
             "captionSignals", "audioSignals", "visibleContent", "narrativeFunction"],
        )
        self.assertEqual(
            REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["frameworkStages"]["items"]["required"],
            ["id", "name", "startSec", "endSec", "role", "contentSummary", "sceneIds",
             "transcriptSegmentIds", "style"],
        )

    def test_v1_payload_fails_at_the_v2_activity_boundary(self):
        payload = _payload()
        payload["schemaVersion"] = "reference_analysis.v1"
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                payload,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

    def test_scene_coverage_and_stage_ownership_are_closed(self):
        payload = _payload()
        payload["scenes"][1]["startSec"] = 2.0
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                payload,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

        duplicate = _payload()
        duplicate["frameworkStages"][0]["sceneIds"] = ["scene-1", "scene-1"]
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                duplicate,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

        unknown = _payload()
        unknown["frameworkStages"][0]["sceneIds"] = ["missing"]
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                unknown,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

    def test_style_observations_require_scene_evidence_fields(self):
        payload = _payload()
        del payload["frameworkStages"][0]["style"]["camera"][0]["choice"]
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                payload,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

        unknown_key = _payload()
        unknown_key["overallStyle"]["extra"] = "not allowed"
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                unknown_key,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

    def test_reference_duration_normalization_is_reference_local(self):
        self.assertEqual(normalize_duration_sec(84.1239), Decimal("84.123"))
        self.assertEqual(normalize_duration_sec(180.0009), Decimal("180.000"))

    def test_reference_result_accepts_exact_boundary_and_rejects_point_one_millisecond_overflow(self):
        exact_payload = deepcopy(_payload())
        exact_payload["transcriptSegments"][0]["endSec"] = 84.5
        exact_payload["frameworkStages"][0]["endSec"] = 84.5
        for observations in exact_payload["frameworkStages"][0]["style"].values():
            observations[0]["endSec"] = 84.5
        exact = build_reference_analysis_result(
            exact_payload,
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            duration_sec=Decimal("84.500"),
        )
        self.assertEqual(exact["transcriptSegments"][0]["endSec"], 84.5)
        overflow_payload = _payload()
        overflow_payload["transcriptSegments"][0]["endSec"] = 84.501
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_reference_analysis_result(
                overflow_payload,
                reference_analysis_id=REFERENCE_ANALYSIS_ID,
                source_id=SOURCE_ID,
                duration_sec=Decimal("84.500"),
            )

    def test_reference_result_rejects_overflow_in_every_style_observation_category(self):
        for category in ("camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion"):
            payload = _payload()
            payload["frameworkStages"][0]["style"][category][0]["endSec"] = 84.501
            with self.subTest(category=category), self.assertRaises(ReferenceIntelligenceContractError):
                build_reference_analysis_result(
                    payload,
                    reference_analysis_id=REFERENCE_ANALYSIS_ID,
                    source_id=SOURCE_ID,
                    duration_sec=Decimal("84.500"),
                )

    def test_reference_runtime_payload_carries_one_top_level_duration(self):
        payload = BenchmarkAnalysisEngineResult(
            analysis_version="reference_analysis.v2",
            video_type_guess="",
            hook_summary="요약",
            edit_pace="",
            subtitle_style_summary="",
            narration_style_summary="",
            persuasion_structure_summary="전개",
            target_audience_guess="",
            reference_analysis_result={"schemaVersion": "reference_analysis.v2"},
            reference_duration_sec=Decimal("84.123"),
            is_reference_result=True,
        ).to_runtime_payload()
        self.assertEqual(payload["durationSec"], 84.123)
        self.assertNotIn("durationSec", payload["referenceAnalysis"])

    def test_reference_path_has_no_local_whisper_or_secondary_generation_call(self):
        method_source = inspect.getsource(GeminiDirectBenchmarkAnalysisEngine._analyze_reference_single_call)
        self.assertNotIn("count_tokens", method_source)
        self.assertNotIn("transcript_runner", method_source)
        self.assertNotIn("extract_subtitle", method_source)
        self.assertNotIn("extract_narration", method_source)
        self.assertNotIn("whisper", Path("requirements.txt").read_text().lower())

    def test_canonical_result_preserves_stage_and_transcript_order(self):
        result = build_reference_analysis_result(
            _payload(), reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID,
            duration_sec=Decimal("84.500"),
        )
        self.assertEqual(result["schemaVersion"], "reference_analysis.v2")
        self.assertEqual([scene["id"] for scene in result["scenes"]], ["scene-1", "scene-2"])
        self.assertEqual(result["frameworkStages"][0]["sceneIds"], ["scene-1", "scene-2"])
        self.assertEqual(result["frameworkStages"][0]["transcriptSegmentIds"], ["t1"])
        self.assertEqual(result["videoSummary"]["threeLineSummary"], ["하나", "둘", "셋"])

    def test_engine_uses_one_gemini_call_and_no_implicit_generation_retry(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(parsed=_payload())
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4", duration_sec=84.5)
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep") as sleep:
            result = engine._run_reference_single_call(
                context=context, model_name="gemini-3.5-flash-lite", prepared_source=prepared
            )
        self.assertEqual(result[0]["schemaVersion"], "reference_analysis.v2")
        self.assertEqual(result[1], 1)
        self.assertEqual(result[2], Decimal("84.500"))
        self.assertEqual(client.models.generate_content.call_count, 1)
        sleep.assert_not_called()
        config = client.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(config.max_output_tokens, 32768)
        self.assertEqual(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["schemaVersion"]["enum"], ["reference_analysis.v2"])


if __name__ == "__main__":
    unittest.main()
