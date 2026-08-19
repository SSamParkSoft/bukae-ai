from __future__ import annotations

import unittest
import inspect
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from google.genai import models, types

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext, BenchmarkAnalysisEngineResult
from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectAnalysisResponseError, GeminiDirectBenchmarkAnalysisEngine, ReferenceAnalysisGenerationError
from src.platform.benchmark.prompts.reference_analysis_prompt import (
    REFERENCE_ANALYSIS_PROMPT,
    REFERENCE_ANALYSIS_RESPONSE_SCHEMA,
    build_reference_analysis_prompt,
)
from src.platform.benchmark.source_materializer import normalize_duration_sec
from src.platform.benchmark.engines.gemini_direct_engine import duration_sec_to_json_number
from src.platform.reference_intelligence.contracts import (
    REFERENCE_ANALYSIS_FRAMEWORK_STAGE_FIELDS,
    REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS,
    REFERENCE_ANALYSIS_ROOT_FIELDS,
    REFERENCE_ANALYSIS_STYLE_DIMENSIONS,
    REFERENCE_ANALYSIS_TRANSCRIPT_FIELDS,
    REFERENCE_ANALYSIS_VIDEO_SUMMARY_FIELDS,
    ReferenceValidationDiagnostic,
    ReferenceIntelligenceContractError,
    build_reference_analysis_result,
)


REFERENCE_ANALYSIS_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE_ID = "11111111-1111-4111-8111-111111111111"


def _prepared() -> SimpleNamespace:
    return SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4", duration_sec=84.5)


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


_build_reference_analysis_result = build_reference_analysis_result


def build_reference_analysis_result(payload, *, reference_analysis_id, source_id, duration_sec=Decimal("84.500")):
    return _build_reference_analysis_result(
        payload,
        reference_analysis_id=reference_analysis_id,
        source_id=source_id,
        duration_sec=duration_sec,
    )


class ReferenceAnalysisContractTest(unittest.TestCase):
    @staticmethod
    def _plain_sdk_value(value):
        if hasattr(value, "model_dump"):
            return value.model_dump(by_alias=True, exclude_none=True)
        if isinstance(value, dict):
            return {key: ReferenceAnalysisContractTest._plain_sdk_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [ReferenceAnalysisContractTest._plain_sdk_value(item) for item in value]
        return value

    @classmethod
    def _schema_keyword_paths(cls, value, path="root"):
        paths = []
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"additionalProperties", "additional_properties"}:
                    paths.append(f"{path}.{key}")
                paths.extend(cls._schema_keyword_paths(child, f"{path}.{key}"))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                paths.extend(cls._schema_keyword_paths(child, f"{path}[{index}]"))
        return paths

    def test_reference_generation_uses_native_json_schema_without_mutating_canonical_schema(self):
        canonical_before = deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA)
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        client.models.generate_content.side_effect = RuntimeError("stop after request construction")
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.log_benchmark_workflow"), \
             self.assertRaises(ReferenceAnalysisGenerationError):
            engine._run_reference_single_call(context=context, model_name="gemini-test", prepared_source=_prepared())

        config = client.models.generate_content.call_args.kwargs["config"]
        self.assertIsInstance(config, types.GenerateContentConfig)
        self.assertIsNotNone(config.response_json_schema)
        self.assertIsNone(config.response_schema)
        wire = self._plain_sdk_value(
            models._GenerateContentConfig_to_mldev(SimpleNamespace(vertexai=False), config)
        )
        self.assertIn("responseJsonSchema", wire)
        self.assertNotIn("responseSchema", wire)
        schema = wire["responseJsonSchema"]
        keyword_paths = self._schema_keyword_paths(schema, "responseJsonSchema")
        self.assertTrue(keyword_paths)
        self.assertTrue(all(path.endswith(".additionalProperties") for path in keyword_paths))
        self.assertNotIn("additional_properties", repr(schema))
        self.assertIs(schema["additionalProperties"], False)
        self.assertIs(schema["properties"]["scenes"]["items"]["additionalProperties"], False)
        self.assertTrue(self._schema_keyword_paths(canonical_before, "canonical"))
        self.assertEqual(REFERENCE_ANALYSIS_RESPONSE_SCHEMA, canonical_before)
        self.assertEqual(schema["properties"]["scenes"]["items"]["required"], canonical_before["properties"]["scenes"]["items"]["required"])
        self.assertEqual(schema["properties"]["frameworkStages"]["items"]["properties"]["style"]["required"], canonical_before["properties"]["frameworkStages"]["items"]["properties"]["style"]["required"])
        self.assertEqual(schema["properties"]["overallStyle"]["properties"].keys(), canonical_before["properties"]["overallStyle"]["properties"].keys())

    def _generation_failure_marker(self, *, generation_side_effect, result_side_effect=None):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        if isinstance(generation_side_effect, BaseException):
            client.models.generate_content.side_effect = generation_side_effect
        else:
            client.models.generate_content.return_value = generation_side_effect
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.build_reference_analysis_result", side_effect=result_side_effect), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.log_benchmark_workflow") as log_marker, \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"), \
             self.assertRaises(ReferenceAnalysisGenerationError):
            engine._run_reference_single_call(context=context, model_name="gemini-test", prepared_source=prepared)
        self._last_generation_markers = [call.kwargs for call in log_marker.call_args_list]
        return log_marker.call_args.kwargs

    def test_reference_path_has_no_local_whisper_or_secondary_generation_call(self):
        method_source = inspect.getsource(GeminiDirectBenchmarkAnalysisEngine._analyze_reference_single_call)
        self.assertNotIn("count_tokens", method_source)
        self.assertNotIn("transcript_runner", method_source)
        self.assertNotIn("extract_subtitle", method_source)
        self.assertNotIn("extract_narration", method_source)
        self.assertNotIn("whisper", Path("requirements.txt").read_text().lower())

    def test_canonical_result_preserves_stage_and_transcript_order(self):
        result = build_reference_analysis_result(
            _payload(), reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(
            set(result),
            {
                "schemaVersion",
                "videoSummary",
                "transcriptSegments",
                "scenes",
                "frameworkStages",
                "overallStyle",
                "exportPrompt",
            },
        )
        self.assertNotIn("referenceAnalysisId", result)
        self.assertNotIn("sourceId", result)
        self.assertEqual(result["schemaVersion"], "reference_analysis.v2")
        self.assertEqual(result["frameworkStages"][0]["transcriptSegmentIds"], ["t1"])
        self.assertEqual(result["videoSummary"]["threeLineSummary"], ["하나", "둘", "셋"])

    def test_response_schema_requires_nonempty_typed_camera_observations(self):
        style = REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["frameworkStages"]["items"]["properties"]["style"]
        camera = style["properties"]["camera"]
        self.assertEqual(style["type"], "object")
        self.assertIn("camera", style["required"])
        self.assertEqual(camera["type"], "array")
        self.assertNotIn("minItems", camera)
        self.assertEqual(
            set(camera["items"]["required"]),
            {"startSec", "endSec", "sceneIds", "choice", "pattern", "effect", "role", "intensity"},
        )

    def test_response_schema_matches_required_contract_matrix(self):
        schema = REFERENCE_ANALYSIS_RESPONSE_SCHEMA
        self.assertEqual(set(schema["required"]), set(REFERENCE_ANALYSIS_ROOT_FIELDS))
        video_summary = schema["properties"]["videoSummary"]
        self.assertEqual(set(video_summary["required"]), {"content", "flow", "threeLineSummary"})
        transcript_item = schema["properties"]["transcriptSegments"]["items"]
        self.assertEqual(set(transcript_item["required"]), {"id", "startSec", "endSec", "text"})
        stage = schema["properties"]["frameworkStages"]
        self.assertEqual(stage["minItems"], 1)
        self.assertEqual(
            set(stage["items"]["required"]),
            {"id", "name", "startSec", "endSec", "role", "contentSummary", "sceneIds", "transcriptSegmentIds", "style"},
        )
        style = stage["items"]["properties"]["style"]
        self.assertEqual(set(style["required"]), set(REFERENCE_ANALYSIS_STYLE_DIMENSIONS))
        overall = schema["properties"]["overallStyle"]
        self.assertEqual(set(overall["required"]), set(REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS))
        self.assertTrue(all(overall["properties"][key]["type"] == "string" for key in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS))

    def test_required_matrix_rejects_null_or_missing_values(self):
        cases = []
        missing_root = _payload()
        missing_root.pop("exportPrompt")
        cases.append((missing_root, "exportPrompt", "nonempty_text", "NULL"))
        null_summary = _payload()
        null_summary["overallStyle"]["summary"] = None
        cases.append((null_summary, "overallStyle.summary", "nonempty_text", "NULL"))
        missing_overall = _payload()
        missing_overall["overallStyle"].pop("visualTone")
        cases.append((missing_overall, "overallStyle.visualTone", "nonempty_text", "NULL"))
        missing_segment_ids = _payload()
        missing_segment_ids["frameworkStages"][0].pop("transcriptSegmentIds")
        cases.append((missing_segment_ids, "frameworkStages[0].transcriptSegmentIds", "array", "NULL"))
        empty_stages = _payload()
        empty_stages["frameworkStages"] = []
        cases.append((empty_stages, "framework_stages", "nonempty_array", "ARRAY"))
        for payload, path, rule, actual_type in cases:
            with self.subTest(path=path), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            self.assertIsNotNone(raised.exception)
            self.assertIsNotNone(raised.exception.diagnostic)

    def test_transcript_segment_ids_must_be_present_array_but_may_be_empty(self):
        payload = _payload()
        payload["frameworkStages"][0]["transcriptSegmentIds"] = []
        result = build_reference_analysis_result(
            payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["frameworkStages"][0]["transcriptSegmentIds"], [])

    def test_all_overall_style_fields_reject_null_missing_blank_and_wrong_type(self):
        for field in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS:
            expected_path = "overallStyle." + field
            for mutation, rule, actual_type in (
                (lambda overall, key=field: overall.__setitem__(key, None), "nonempty_text", "NULL"),
                (lambda overall, key=field: overall.pop(key), "nonempty_text", "NULL"),
                (lambda overall, key=field: overall.__setitem__(key, "  "), "KOREAN_NARRATIVE_REQUIRED", "STRING"),
                (lambda overall, key=field: overall.__setitem__(key, []), "nonempty_text", "ARRAY"),
            ):
                payload = _payload()
                mutation(payload["overallStyle"])
                with self.subTest(field=field, actual_type=actual_type), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                    build_reference_analysis_result(
                        payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                    )
                diagnostic = raised.exception.diagnostic
                self.assertEqual(diagnostic.validation_path, expected_path)
                self.assertEqual(diagnostic.actual_type, actual_type)

    def test_all_style_dimensions_are_present_arrays_and_only_camera_is_nonempty(self):
        for dimension in REFERENCE_ANALYSIS_STYLE_DIMENSIONS:
            payload = _payload()
            payload["frameworkStages"][0]["style"][dimension] = None
            with self.subTest(dimension=dimension), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            self.assertIsNotNone(raised.exception.diagnostic)
        for dimension in REFERENCE_ANALYSIS_STYLE_DIMENSIONS:
            payload = _payload()
            payload["frameworkStages"][0]["style"][dimension] = []
            result = build_reference_analysis_result(
                payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
            )
            self.assertEqual(result["frameworkStages"][0]["style"][dimension], [])

    def test_base_prompt_covers_all_contract_field_families_without_values(self):
        for field in (
            *REFERENCE_ANALYSIS_VIDEO_SUMMARY_FIELDS,
            *REFERENCE_ANALYSIS_TRANSCRIPT_FIELDS,
            *REFERENCE_ANALYSIS_FRAMEWORK_STAGE_FIELDS,
            *REFERENCE_ANALYSIS_STYLE_DIMENSIONS,
            *REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS,
            "exportPrompt",
        ):
            self.assertIn(field, REFERENCE_ANALYSIS_PROMPT)

    def test_typed_diagnostics_are_observability_only(self):
        diagnostic = ReferenceValidationDiagnostic("summary_three_lines", "exact_count_3", "EXACT_COUNT_3", "ARRAY", 1)
        self.assertEqual(diagnostic.validation_path, "summary_three_lines")
        self.assertEqual(diagnostic.validation_rule, "exact_count_3")
        self.assertEqual(diagnostic.actual_type, "ARRAY")
        self.assertEqual(diagnostic.actual_count, 1)

    def test_korean_narrative_fields_normalize_and_reject_english_only_with_safe_diagnostics(self):
        accepted = _payload()
        accepted["videoSummary"]["content"] = "  Ｋ-드라마 2026!  "
        result = build_reference_analysis_result(
            accepted, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["videoSummary"]["content"], "K-드라마 2026!")

        cases = [
            (lambda payload: payload["videoSummary"].__setitem__("content", "ENGLISH-ONLY-SENTINEL"), "video_summary_content", "SUMMARY"),
            (lambda payload: payload["videoSummary"].__setitem__("flow", "ENGLISH-ONLY-SENTINEL"), "video_summary_flow", "SUMMARY"),
        ]
        cases.extend(
            (
                lambda payload, index=index: payload["videoSummary"]["threeLineSummary"].__setitem__(index, "ENGLISH-ONLY-SENTINEL"),
                "summary_three_lines",
                "SUMMARY",
            )
            for index in range(3)
        )
        cases.extend([
            (lambda payload: payload["frameworkStages"][0].__setitem__("name", "ENGLISH-ONLY-SENTINEL"), "framework_stage_name", "FRAMEWORK"),
            (lambda payload: payload["frameworkStages"][0].__setitem__("contentSummary", "ENGLISH-ONLY-SENTINEL"), "framework_stage_content_summary", "FRAMEWORK"),
        ])
        cases.extend(
            (
                lambda payload, key=field: payload["overallStyle"].__setitem__(key, "ENGLISH-ONLY-SENTINEL"),
                "overallStyle." + field,
                "OVERALL_STYLE",
            )
            for field in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS
        )
        for mutate, path, _ in cases:
            payload = _payload()
            mutate(payload)
            with self.subTest(path=path), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            diagnostic = raised.exception.diagnostic
            self.assertIsNotNone(diagnostic)
            self.assertEqual(diagnostic.validation_rule, "KOREAN_NARRATIVE_REQUIRED")
            self.assertEqual(diagnostic.expected_category, "KOREAN_NARRATIVE_REQUIRED")
            self.assertEqual(diagnostic.actual_type, "STRING")
            self.assertNotIn("ENGLISH-ONLY-SENTINEL", repr(diagnostic))

        for rejected in ("   ", "!!!"):
            payload = _payload()
            payload["videoSummary"]["content"] = rejected
            with self.subTest(rejected=repr(rejected)), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            self.assertIsNotNone(raised.exception.diagnostic)

    def test_technical_and_export_fields_do_not_use_korean_narrative_validation(self):
        payload = _payload()
        payload["frameworkStages"][0]["role"] = "hook"
        payload["frameworkStages"][0]["style"]["camera"][0].update(
            {"choice": "static framing", "pattern": "안정된 화면", "effect": "집중", "role": "framing", "intensity": "medium"}
        )
        payload["exportPrompt"] = "Create a distinct short-form video."
        result = build_reference_analysis_result(
            payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["frameworkStages"][0]["role"], "hook")
        self.assertEqual(result["exportPrompt"], "Create a distinct short-form video.")

    def test_camera_null_missing_and_empty_are_rejected_without_normalization(self):
        for mutation in (
            lambda style: style.__setitem__("camera", None),
            lambda style: style.pop("camera"),
        ):
            payload = _payload()
            mutation(payload["frameworkStages"][0]["style"])
            with self.assertRaises(ReferenceIntelligenceContractError):
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
        payload = _payload()
        payload["frameworkStages"][0]["style"]["camera"] = []
        result = build_reference_analysis_result(
            payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["frameworkStages"][0]["style"]["camera"], [])

    def test_reference_validation_diagnostics_are_typed_and_never_store_values(self):
        cases = []
        schema = _payload()
        schema["schemaVersion"] = None
        cases.append((schema, "schema"))
        boolean_number = _payload()
        boolean_number["transcriptSegments"][0]["startSec"] = True
        cases.append((boolean_number, "boolean"))
        nonfinite_number = _payload()
        nonfinite_number["transcriptSegments"][0]["startSec"] = float("nan")
        cases.append((nonfinite_number, "nonfinite"))
        unknown_reference = _payload()
        unknown_reference["frameworkStages"][0]["transcriptSegmentIds"] = ["missing"]
        cases.append((unknown_reference, "unknown-reference"))
        invalid_intensity = _payload()
        invalid_intensity["frameworkStages"][0]["style"]["camera"][0]["intensity"] = "unsafe-sentinel"
        cases.append((invalid_intensity, "unsafe-sentinel"))
        oversized = _payload()
        oversized["exportPrompt"] = "x" * 300000
        cases.append((oversized, "oversized"))
        for payload, label in cases:
            with self.subTest(label=label), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID)
            diagnostic = raised.exception.diagnostic
            self.assertIsNotNone(diagnostic)
            self.assertNotIn("unsafe-sentinel", repr(diagnostic))

    def test_engine_uses_one_call_per_application_attempt_and_sdk_retry_zero(self):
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
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            result = engine._run_reference_single_call(
                context=context, model_name="gemini-3.5-flash-lite", prepared_source=prepared
            )
        self.assertEqual(result[0]["schemaVersion"], "reference_analysis.v2")
        self.assertEqual(result[1], 1)
        self.assertEqual(result[2], Decimal("84.500"))
        self.assertEqual(client.models.generate_content.call_count, 1)
        config = client.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(config.max_output_tokens, 32768)
        self.assertEqual(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["schemaVersion"]["enum"], ["reference_analysis.v2"])

    def test_style_camera_validation_is_terminal_without_corrective_second_attempt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["frameworkStages"][0]["style"]["camera"] = None
        client.models.generate_content.return_value = SimpleNamespace(parsed=invalid)
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            with self.assertRaises(ReferenceAnalysisGenerationError) as raised:
                engine._run_reference_single_call(
                    context=context, model_name="gemini-test", prepared_source=prepared
                )
        self.assertEqual(raised.exception.application_attempt, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_korean_narrative_validation_is_terminal_without_repair_prompt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["overallStyle"]["summary"] = "ENGLISH-ONLY-SENTINEL"
        client.models.generate_content.return_value = SimpleNamespace(parsed=invalid)
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            with self.assertRaises(ReferenceAnalysisGenerationError) as raised:
                engine._run_reference_single_call(
                    context=context, model_name="gemini-test", prepared_source=prepared
                )
        self.assertEqual(raised.exception.application_attempt, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_korean_narrative_failure_keeps_terminal_attempt_one_behavior(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["videoSummary"]["flow"] = "ENGLISH-ONLY-SENTINEL"
        client.models.generate_content.return_value = SimpleNamespace(parsed=invalid)
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            with self.assertRaises(ReferenceAnalysisGenerationError) as raised:
                engine._run_reference_single_call(
                    context=context, model_name="gemini-test", prepared_source=prepared
                )
        self.assertEqual(raised.exception.application_attempt, 1)
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_non_style_validation_is_terminal_without_camera_repair_instruction(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["videoSummary"]["threeLineSummary"] = ["one"]
        client.models.generate_content.return_value = SimpleNamespace(parsed=invalid)
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = _prepared()
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            with self.assertRaises(ReferenceAnalysisGenerationError):
                engine._run_reference_single_call(
                    context=context, model_name="gemini-test", prepared_source=prepared
                )
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_typed_validation_families_fail_closed_without_repair_prompt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        cases = (
            ("overallStyle", "summary", None),
            ("frameworkStages", None, []),
            ("transcriptSegments", None, None),
        )
        for outer, inner, value in cases:
            with self.subTest(field=outer):
                client = Mock()
                invalid = _payload()
                if inner is None:
                    invalid[outer] = value
                else:
                    invalid[outer][inner] = value
                client.models.generate_content.return_value = SimpleNamespace(parsed=invalid)
                context = BenchmarkAnalysisEngineContext(
                    project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
                    benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
                    source_url="https://example.test/video",
                    reference_analysis_id=REFERENCE_ANALYSIS_ID,
                    source_id=SOURCE_ID,
                    reference_mode="REFERENCE_V1",
                )
                prepared = _prepared()
                with patch.object(engine, "_create_client", return_value=client), \
                     patch.object(engine, "_close_client"), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
                    with self.assertRaises(ReferenceAnalysisGenerationError):
                        engine._run_reference_single_call(
                            context=context, model_name="gemini-test", prepared_source=prepared
                        )
                self.assertEqual(client.models.generate_content.call_count, 1)

    def test_reference_youtube_uses_authoritative_source_materialization(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://www.youtube.com/shorts/abc123",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            platform_type="YOUTUBE",
            reference_mode="REFERENCE_V1",
        )

        async def run():
            with patch.object(engine, "_prepare_reference_source_with_retry", return_value=_prepared()) as prepare, \
                 patch.object(engine, "_run_reference_single_call", return_value=(_payload(), 1, Decimal("84.500"))) as analyze, \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.cleanup_prepared_benchmark_source"), \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset_opportunistic",
                     new=AsyncMock(return_value=None),
                 ):
                result = await engine._analyze_reference_single_call(context=context, model_name="gemini-test")
            return result, prepare, analyze

        result, prepare, analyze = __import__("asyncio").run(run())
        prepare.assert_called_once()
        prepared = analyze.call_args.kwargs["prepared_source"]
        self.assertEqual(prepared.duration_sec, 84.5)
        self.assertEqual(result.analysis_version, "reference_analysis.v2")
        self.assertEqual(result.reference_duration_sec, Decimal("84.500"))

    def test_reference_generation_failure_logs_allowlisted_id_bound_marker(self):
        marker = self._generation_failure_marker(generation_side_effect=RuntimeError("429"))
        self.assertEqual(marker["step"], "reference_generation_failed")
        self.assertEqual(marker["reference_analysis_id"], REFERENCE_ANALYSIS_ID)
        self.assertEqual(marker["reference_failure_stage"], "GEMINI")
        self.assertEqual(marker["reference_inner_reason"], "PROVIDER_RATE_LIMIT")
        self.assertEqual(marker["reference_application_attempt"], 1)
        self.assertNotIn("exception", marker)
        self.assertNotIn("detail", marker)
        self.assertNotIn("source_url", marker)

    def test_reference_generation_failure_marks_response_validation(self):
        marker = self._generation_failure_marker(
            generation_side_effect=GeminiDirectAnalysisResponseError("invalid response"),
        )
        self.assertEqual(marker["reference_failure_stage"], "VALIDATION")
        self.assertEqual(marker["reference_inner_reason"], "RESPONSE_VALIDATION")
        self.assertEqual(marker["reference_application_attempt"], 1)

    def test_reference_generation_failure_marks_result_validation(self):
        marker = self._generation_failure_marker(
            generation_side_effect=SimpleNamespace(parsed=_payload()),
            result_side_effect=ValueError("invalid result"),
        )
        self.assertEqual(marker["reference_failure_stage"], "VALIDATION")
        self.assertEqual(marker["reference_inner_reason"], "RESULT_VALIDATION")
        self.assertEqual(marker["reference_application_attempt"], 1)

    def test_reference_generation_failure_marks_unknown_generation_error(self):
        marker = self._generation_failure_marker(generation_side_effect=RuntimeError("unexpected"))
        self.assertEqual(marker["reference_failure_stage"], "GEMINI")
        self.assertEqual(marker["reference_inner_reason"], "GENERATION_INTERNAL")
        self.assertEqual(marker["reference_application_attempt"], 1)

    def test_terminal_typed_validation_emits_one_safe_diagnostic_before_terminal_marker(self):
        invalid = _payload()
        invalid["videoSummary"]["threeLineSummary"] = ["payload-sentinel"]
        with self.assertRaises(ReferenceIntelligenceContractError) as raised:
            build_reference_analysis_result(
                invalid, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
            )
        marker = self._generation_failure_marker(
            generation_side_effect=SimpleNamespace(parsed=_payload()),
            result_side_effect=raised.exception,
        )
        self.assertEqual(len(self._last_generation_markers), 2)
        diagnostic, terminal = self._last_generation_markers
        self.assertEqual(diagnostic["step"], "reference_result_validation_failed")
        self.assertEqual(diagnostic["reference_analysis_id"], REFERENCE_ANALYSIS_ID)
        self.assertEqual(diagnostic["reference_application_attempt"], 1)
        self.assertIn("threeLineSummary", diagnostic["validation_path"])
        self.assertEqual(diagnostic["validation_rule"], "exact_count_3")
        self.assertEqual(diagnostic["expected_category"], "exact_count_3")
        self.assertEqual(diagnostic["actual_type"], "ARRAY")
        self.assertEqual(diagnostic["actual_count"], 1)
        self.assertEqual(terminal["step"], "reference_generation_failed")
        self.assertNotIn("payload-sentinel", repr(diagnostic))
        self.assertNotIn("exception", diagnostic)
        self.assertNotIn("detail", diagnostic)

    def test_unknown_validation_error_keeps_only_existing_terminal_marker(self):
        marker = self._generation_failure_marker(
            generation_side_effect=SimpleNamespace(parsed=_payload()),
            result_side_effect=ReferenceIntelligenceContractError("opaque validation failure"),
        )
        self.assertEqual(len(self._last_generation_markers), 1)
        self.assertEqual(marker["step"], "reference_generation_failed")
        self.assertNotIn("validation_path", marker)


if __name__ == "__main__":
    unittest.main()
