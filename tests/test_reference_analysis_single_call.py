from __future__ import annotations

import unittest
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.engines.gemini_direct_engine import (
    GeminiDirectAnalysisResponseError,
    GeminiDirectBenchmarkAnalysisEngine,
    ReferenceAnalysisGenerationError,
)
from src.platform.benchmark.prompts.reference_analysis_prompt import (
    REFERENCE_ANALYSIS_PROMPT,
    REFERENCE_ANALYSIS_RESPONSE_SCHEMA,
    REFERENCE_ANALYSIS_REPAIR_PROMPTS,
    REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT,
    build_reference_analysis_korean_repair_instruction,
)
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
    reference_analysis_korean_repair_group,
    reference_analysis_repair_group,
)


REFERENCE_ANALYSIS_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE_ID = "11111111-1111-4111-8111-111111111111"


def _payload() -> dict:
    observation = {"startSec": 0.0, "endSec": 1.0, "description": "화면 전환", "role": "editing", "intensity": "medium"}
    return {
        "schemaVersion": "reference_analysis.v1",
        "videoSummary": {"content": "요약", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
        "transcriptSegments": [{"id": "t1", "startSec": 0.0, "endSec": 1.0, "text": "통합 대사"}],
        "frameworkStages": [{
            "id": "stage-1", "name": "훅", "startSec": 0.0, "endSec": 1.0,
            "role": "hook", "contentSummary": "첫 장면", "transcriptSegmentIds": ["t1"],
            "style": {key: [observation] for key in ("camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion")},
        }],
        "overallStyle": {
            "summary": "스타일", "visualTone": "톤", "editingRhythm": "리듬",
            "captionStrategy": "자막", "soundStrategy": "소리", "emotionalArc": "감정",
        },
        "exportPrompt": "구조를 참고하되 원본을 복제하지 않는 새 영상",
    }


class ReferenceAnalysisContractTest(unittest.TestCase):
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
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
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
                "frameworkStages",
                "overallStyle",
                "exportPrompt",
            },
        )
        self.assertNotIn("referenceAnalysisId", result)
        self.assertNotIn("sourceId", result)
        self.assertEqual(result["schemaVersion"], "reference_analysis.v1")
        self.assertEqual(result["frameworkStages"][0]["transcriptSegmentIds"], ["t1"])
        self.assertEqual(result["videoSummary"]["threeLineSummary"], ["하나", "둘", "셋"])

    def test_response_schema_requires_nonempty_typed_camera_observations(self):
        style = REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["frameworkStages"]["items"]["properties"]["style"]
        camera = style["properties"]["camera"]
        self.assertEqual(style["type"], "object")
        self.assertIn("camera", style["required"])
        self.assertEqual(camera["type"], "array")
        self.assertEqual(camera["minItems"], 1)
        self.assertEqual(
            set(camera["items"]["required"]),
            {"startSec", "endSec", "description", "role", "intensity"},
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
            {"id", "name", "startSec", "endSec", "role", "contentSummary", "transcriptSegmentIds", "style"},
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
        cases.append((missing_root, "export_prompt", "nonempty_text", "NULL"))
        null_summary = _payload()
        null_summary["overallStyle"]["summary"] = None
        cases.append((null_summary, "overall_style_summary", "nonempty_text", "NULL"))
        missing_overall = _payload()
        missing_overall["overallStyle"].pop("visualTone")
        cases.append((missing_overall, "overall_style_visual_tone", "nonempty_text", "NULL"))
        missing_segment_ids = _payload()
        missing_segment_ids["frameworkStages"][0].pop("transcriptSegmentIds")
        cases.append((missing_segment_ids, "framework_stage_segment_ids", "array", "NULL"))
        empty_stages = _payload()
        empty_stages["frameworkStages"] = []
        cases.append((empty_stages, "framework_stages", "nonempty_array", "ARRAY"))
        for payload, path, rule, actual_type in cases:
            with self.subTest(path=path), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            diagnostic = raised.exception.diagnostic
            self.assertEqual((diagnostic.validation_path, diagnostic.validation_rule, diagnostic.actual_type), (path, rule, actual_type))

    def test_transcript_segment_ids_must_be_present_array_but_may_be_empty(self):
        payload = _payload()
        payload["frameworkStages"][0]["transcriptSegmentIds"] = []
        result = build_reference_analysis_result(
            payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["frameworkStages"][0]["transcriptSegmentIds"], [])

    def test_all_overall_style_fields_reject_null_missing_blank_and_wrong_type(self):
        for field in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS:
            expected_path = "overall_style_" + __import__("re").sub(r"([A-Z])", r"_\1", field).lower()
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
                self.assertEqual(
                    (diagnostic.validation_path, diagnostic.validation_rule, diagnostic.actual_type),
                    (expected_path, rule, actual_type),
                )

    def test_all_style_dimensions_are_present_arrays_and_only_camera_is_nonempty(self):
        for dimension in REFERENCE_ANALYSIS_STYLE_DIMENSIONS:
            payload = _payload()
            payload["frameworkStages"][0]["style"][dimension] = None
            with self.subTest(dimension=dimension), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            self.assertEqual(raised.exception.diagnostic.validation_rule, "array")
            self.assertTrue(raised.exception.diagnostic.validation_path.startswith("style_"))
        for dimension in REFERENCE_ANALYSIS_STYLE_DIMENSIONS:
            payload = _payload()
            payload["frameworkStages"][0]["style"][dimension] = []
            if dimension == "camera":
                with self.assertRaises(ReferenceIntelligenceContractError) as raised:
                    build_reference_analysis_result(
                        payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                    )
                self.assertEqual(raised.exception.diagnostic.validation_rule, "nonempty_array")
            else:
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

    def test_typed_diagnostic_repair_group_matrix_is_complete_and_safe(self):
        cases = {
            "summary": "summary_three_lines",
            "transcript": "transcript_start",
            "framework": "framework_stage_name",
            "style": "style_caption",
            "overall_style": "overall_style_summary",
            "result_size": "result_size",
        }
        for group, path in cases.items():
            diagnostic = ReferenceValidationDiagnostic(path, "array", "ARRAY", "NULL")
            with self.subTest(group=group):
                self.assertEqual(reference_analysis_repair_group(diagnostic), group)
        self.assertIsNone(reference_analysis_repair_group(None))
        self.assertIsNone(reference_analysis_repair_group(ReferenceValidationDiagnostic("unknown", "array", "ARRAY", "NULL")))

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
                "overall_style_" + __import__("re").sub(r"([A-Z])", r"_\1", field).lower(),
                "OVERALL_STYLE",
            )
            for field in REFERENCE_ANALYSIS_OVERALL_STYLE_FIELDS
        )
        for mutate, path, repair_group in cases:
            payload = _payload()
            mutate(payload)
            with self.subTest(path=path), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            diagnostic = raised.exception.diagnostic
            self.assertEqual(
                (diagnostic.validation_path, diagnostic.validation_rule, diagnostic.expected_category, diagnostic.actual_type),
                (path, "KOREAN_NARRATIVE_REQUIRED", "KO_NARRATIVE", "STRING"),
            )
            self.assertEqual(reference_analysis_korean_repair_group(diagnostic), repair_group)
            self.assertNotIn("ENGLISH-ONLY-SENTINEL", repr(diagnostic))

        for rejected in ("   ", "!!!"):
            payload = _payload()
            payload["videoSummary"]["content"] = rejected
            with self.subTest(rejected=repr(rejected)), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            self.assertEqual(
                (raised.exception.diagnostic.validation_rule, raised.exception.diagnostic.expected_category),
                ("KOREAN_NARRATIVE_REQUIRED", "KO_NARRATIVE"),
            )

    def test_technical_and_export_fields_do_not_use_korean_narrative_validation(self):
        payload = _payload()
        payload["frameworkStages"][0]["role"] = "hook"
        payload["frameworkStages"][0]["style"]["camera"][0].update(
            {"description": "static framing", "role": "framing", "intensity": "medium"}
        )
        payload["exportPrompt"] = "Create a distinct short-form video."
        result = build_reference_analysis_result(
            payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
        )
        self.assertEqual(result["frameworkStages"][0]["role"], "hook")
        self.assertEqual(result["exportPrompt"], "Create a distinct short-form video.")

    def test_camera_null_missing_and_empty_are_rejected_without_normalization(self):
        for mutation, rule, actual_type, actual_count in (
            (lambda style: style.__setitem__("camera", None), "array", "NULL", None),
            (lambda style: style.pop("camera"), "array", "NULL", None),
            (lambda style: style.__setitem__("camera", []), "nonempty_array", "ARRAY", 0),
        ):
            payload = _payload()
            mutation(payload["frameworkStages"][0]["style"])
            with self.subTest(rule=rule, actual_type=actual_type), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(
                    payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID
                )
            diagnostic = raised.exception.diagnostic
            self.assertEqual(diagnostic.validation_path, "style_camera")
            self.assertEqual(diagnostic.validation_rule, rule)
            self.assertEqual(diagnostic.actual_type, actual_type)
            self.assertEqual(diagnostic.actual_count, actual_count)

    def test_reference_validation_diagnostics_are_typed_and_never_store_values(self):
        cases = []
        schema = _payload()
        schema["schemaVersion"] = None
        cases.append((schema, "schema_version", "version", "VERSION", "NULL", None))
        boolean_number = _payload()
        boolean_number["transcriptSegments"][0]["startSec"] = True
        cases.append((boolean_number, "transcript_start", "finite_number", "FINITE_NUMBER", "BOOLEAN", None))
        nonfinite_number = _payload()
        nonfinite_number["transcriptSegments"][0]["startSec"] = float("nan")
        cases.append((nonfinite_number, "transcript_start", "finite_number", "FINITE_NUMBER", "NUMBER", None))
        unknown_reference = _payload()
        unknown_reference["frameworkStages"][0]["transcriptSegmentIds"] = ["missing"]
        cases.append((unknown_reference, "framework_stage_segment_reference", "known_reference", "KNOWN_REFERENCE", "ARRAY", None))
        invalid_intensity = _payload()
        invalid_intensity["frameworkStages"][0]["style"]["camera"][0]["intensity"] = "unsafe-sentinel"
        cases.append((invalid_intensity, "style_observation_intensity", "style_intensity", "STYLE_INTENSITY", "STRING", None))
        oversized = _payload()
        oversized["exportPrompt"] = "x" * 300000
        cases.append((oversized, "result_size", "max_bytes", "MAX_BYTES", "OBJECT", 1000))
        for payload, path, rule, category, actual_type, count in cases:
            with self.subTest(path=path), self.assertRaises(ReferenceIntelligenceContractError) as raised:
                build_reference_analysis_result(payload, reference_analysis_id=REFERENCE_ANALYSIS_ID, source_id=SOURCE_ID)
            diagnostic = raised.exception.diagnostic
            self.assertIsNotNone(diagnostic)
            self.assertEqual((diagnostic.validation_path, diagnostic.validation_rule, diagnostic.expected_category), (path, rule, category))
            self.assertEqual(diagnostic.actual_type, actual_type)
            self.assertEqual(diagnostic.actual_count, count)
            self.assertNotIn("unsafe-sentinel", repr(diagnostic))

    def test_engine_uses_one_call_per_application_attempt_and_sdk_retry_zero(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        client.models.generate_content.side_effect = [RuntimeError("429"), SimpleNamespace(parsed=_payload())]
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            result = engine._run_reference_single_call(
                context=context, model_name="gemini-3.5-flash-lite", prepared_source=prepared
            )
        self.assertEqual(result[0]["schemaVersion"], "reference_analysis.v1")
        self.assertEqual(result[1], 2)
        self.assertEqual(client.models.generate_content.call_count, 2)
        config = client.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(config.max_output_tokens, 32768)
        self.assertEqual(REFERENCE_ANALYSIS_RESPONSE_SCHEMA["properties"]["schemaVersion"]["enum"], ["reference_analysis.v1"])

    def test_style_camera_validation_uses_safe_corrective_second_attempt_prompt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["frameworkStages"][0]["style"]["camera"] = None
        client.models.generate_content.side_effect = [
            SimpleNamespace(parsed=invalid),
            SimpleNamespace(parsed=_payload()),
        ]
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            _, attempt = engine._run_reference_single_call(
                context=context, model_name="gemini-test", prepared_source=prepared
            )
        self.assertEqual(attempt, 2)
        first_text = client.models.generate_content.call_args_list[0].kwargs["contents"].parts[-1].text
        second_text = client.models.generate_content.call_args_list[1].kwargs["contents"].parts[-1].text
        self.assertNotIn(REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT, first_text)
        self.assertIn(REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT, second_text)
        self.assertNotIn("https://example.test/video", second_text)

    def test_korean_narrative_validation_uses_one_group_safe_second_attempt_prompt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["overallStyle"]["summary"] = "ENGLISH-ONLY-SENTINEL"
        client.models.generate_content.side_effect = [
            SimpleNamespace(parsed=invalid),
            SimpleNamespace(parsed=_payload()),
        ]
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            _, attempt = engine._run_reference_single_call(
                context=context, model_name="gemini-test", prepared_source=prepared
            )
        self.assertEqual(attempt, 2)
        first_text = client.models.generate_content.call_args_list[0].kwargs["contents"].parts[-1].text
        second_text = client.models.generate_content.call_args_list[1].kwargs["contents"].parts[-1].text
        instruction = build_reference_analysis_korean_repair_instruction("OVERALL_STYLE")
        self.assertNotIn(instruction, first_text)
        self.assertEqual(second_text.count(instruction), 1)
        self.assertNotIn("ENGLISH-ONLY-SENTINEL", second_text)
        self.assertNotIn("https://example.test/video", second_text)

    def test_korean_narrative_retry_failure_keeps_terminal_attempt_two_behavior(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["videoSummary"]["flow"] = "ENGLISH-ONLY-SENTINEL"
        client.models.generate_content.side_effect = [
            SimpleNamespace(parsed=invalid),
            SimpleNamespace(parsed=invalid),
        ]
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            with self.assertRaises(ReferenceAnalysisGenerationError) as raised:
                engine._run_reference_single_call(
                    context=context, model_name="gemini-test", prepared_source=prepared
                )
        self.assertEqual(raised.exception.application_attempt, 2)
        second_text = client.models.generate_content.call_args_list[1].kwargs["contents"].parts[-1].text
        self.assertEqual(
            second_text.count(build_reference_analysis_korean_repair_instruction("SUMMARY")),
            1,
        )
        self.assertNotIn("ENGLISH-ONLY-SENTINEL", second_text)

    def test_non_style_validation_does_not_add_camera_repair_instruction(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        client = Mock()
        invalid = _payload()
        invalid["videoSummary"]["threeLineSummary"] = ["one"]
        client.models.generate_content.side_effect = [
            SimpleNamespace(parsed=invalid),
            SimpleNamespace(parsed=_payload()),
        ]
        context = BenchmarkAnalysisEngineContext(
            project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
            source_url="https://example.test/video",
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            reference_mode="REFERENCE_V1",
        )
        prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
        with patch.object(engine, "_create_client", return_value=client), \
             patch.object(engine, "_close_client"), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
             patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
            _, attempt = engine._run_reference_single_call(
                context=context, model_name="gemini-test", prepared_source=prepared
            )
        self.assertEqual(attempt, 2)
        second_text = client.models.generate_content.call_args_list[1].kwargs["contents"].parts[-1].text
        self.assertNotIn(REFERENCE_ANALYSIS_STYLE_CAMERA_RETRY_PROMPT, second_text)

    def test_typed_validation_families_select_only_their_safe_repair_prompt(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        cases = (
            ("overallStyle", "summary", None, "overall_style"),
            ("frameworkStages", None, [], "framework"),
            ("transcriptSegments", None, None, "transcript"),
        )
        for outer, inner, value, expected_group in cases:
            with self.subTest(group=expected_group):
                client = Mock()
                invalid = _payload()
                if inner is None:
                    invalid[outer] = value
                else:
                    invalid[outer][inner] = value
                client.models.generate_content.side_effect = [
                    SimpleNamespace(parsed=invalid),
                    SimpleNamespace(parsed=_payload()),
                ]
                context = BenchmarkAnalysisEngineContext(
                    project_id=f"reference-{REFERENCE_ANALYSIS_ID}",
                    benchmark_submission_id=f"reference-{REFERENCE_ANALYSIS_ID}",
                    source_url="https://example.test/video",
                    reference_analysis_id=REFERENCE_ANALYSIS_ID,
                    source_id=SOURCE_ID,
                    reference_mode="REFERENCE_V1",
                )
                prepared = SimpleNamespace(local_path=Path("/tmp/reference.mp4"), file_uri="", mime_type="video/mp4")
                with patch.object(engine, "_create_client", return_value=client), \
                     patch.object(engine, "_close_client"), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoInputCandidateBuilder.build", return_value=[SimpleNamespace(method="inline_data")]), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.GeminiVideoPartFactory.build", return_value=SimpleNamespace(kind="video")), \
                     patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep"):
                    _, attempt = engine._run_reference_single_call(
                        context=context, model_name="gemini-test", prepared_source=prepared
                    )
                self.assertEqual(attempt, 2)
                second_text = client.models.generate_content.call_args_list[1].kwargs["contents"].parts[-1].text
                self.assertIn(REFERENCE_ANALYSIS_REPAIR_PROMPTS[expected_group], second_text)
                for group, prompt in REFERENCE_ANALYSIS_REPAIR_PROMPTS.items():
                    if group != expected_group:
                        self.assertNotIn(prompt, second_text)
                self.assertNotIn("https://example.test/video", second_text)

    def test_reference_youtube_uses_direct_url_without_source_materialization(self):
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
            with patch.object(engine, "_prepare_reference_source_with_retry") as prepare, \
                 patch.object(engine, "_run_reference_single_call", return_value=(_payload(), 1)) as analyze, \
                 patch(
                     "src.platform.benchmark.engines.gemini_direct_engine.create_benchmark_thumbnail_asset_opportunistic",
                     new=AsyncMock(return_value=None),
                 ):
                result = await engine._analyze_reference_single_call(context=context, model_name="gemini-test")
            return result, prepare, analyze

        result, prepare, analyze = __import__("asyncio").run(run())
        prepare.assert_not_called()
        prepared = analyze.call_args.kwargs["prepared_source"]
        self.assertEqual(prepared.mode, "direct-url")
        self.assertEqual(prepared.file_uri, context.source_url)
        self.assertIsNone(prepared.local_path)
        self.assertEqual(result.analysis_version, "reference_analysis.v1")

    def test_reference_generation_failure_logs_allowlisted_id_bound_marker(self):
        marker = self._generation_failure_marker(generation_side_effect=RuntimeError("429"))
        self.assertEqual(marker["step"], "reference_generation_failed")
        self.assertEqual(marker["reference_analysis_id"], REFERENCE_ANALYSIS_ID)
        self.assertEqual(marker["reference_failure_stage"], "GEMINI")
        self.assertEqual(marker["reference_inner_reason"], "PROVIDER_RATE_LIMIT")
        self.assertEqual(marker["reference_application_attempt"], 2)
        self.assertNotIn("exception", marker)
        self.assertNotIn("detail", marker)
        self.assertNotIn("source_url", marker)

    def test_reference_generation_failure_marks_response_validation(self):
        marker = self._generation_failure_marker(
            generation_side_effect=GeminiDirectAnalysisResponseError("invalid response"),
        )
        self.assertEqual(marker["reference_failure_stage"], "VALIDATION")
        self.assertEqual(marker["reference_inner_reason"], "RESPONSE_VALIDATION")
        self.assertEqual(marker["reference_application_attempt"], 2)

    def test_reference_generation_failure_marks_result_validation(self):
        marker = self._generation_failure_marker(
            generation_side_effect=SimpleNamespace(parsed=_payload()),
            result_side_effect=ValueError("invalid result"),
        )
        self.assertEqual(marker["reference_failure_stage"], "VALIDATION")
        self.assertEqual(marker["reference_inner_reason"], "RESULT_VALIDATION")
        self.assertEqual(marker["reference_application_attempt"], 2)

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
        self.assertEqual(diagnostic["reference_application_attempt"], 2)
        self.assertEqual(diagnostic["validation_path"], "summary_three_lines")
        self.assertEqual(diagnostic["validation_rule"], "exact_count_3")
        self.assertEqual(diagnostic["expected_category"], "EXACT_COUNT_3")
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
