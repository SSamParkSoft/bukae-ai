from __future__ import annotations

import asyncio
import hashlib
import threading
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from temporalio.exceptions import ApplicationError

from src.platform.activities.reference_intelligence_activities import (
    analyze_individual_reference,
    fetch_reference_metadata,
    cleanup_reference_prepared_source,
)
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceMaterializationError,
    PreparedBenchmarkSource,
)
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineResult
from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectBenchmarkAnalysisEngine
from src.platform.reference_intelligence.contracts import (
    COMMON_REFERENCE_RESULT_VERSION,
    INDIVIDUAL_REFERENCE_RESULT_VERSION,
    ReferenceIntelligenceContractError,
    build_common_reference_result,
    build_reference_analysis_result,
    build_individual_reference_result,
    require_canonical_duration_sec,
)


SOURCE_1 = "11111111-1111-4111-8111-111111111111"
SOURCE_2 = "22222222-2222-4222-8222-222222222222"
ANALYSIS_1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ANALYSIS_2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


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


def _canonical_single_call_result(
    duration_sec: float = 10.0,
    *,
    source_id: str = SOURCE_1,
    analysis_id: str = ANALYSIS_1,
) -> dict:
    raw = {
        "schemaVersion": "reference_analysis.v3",
        "videoSummary": {"content": "요약", "flow": "전개", "threeLineSummary": ["하나", "둘", "셋"]},
        "transcriptSegments": [{"id": "t1", "startSec": 0.0, "endSec": 5.0, "text": "대사"}],
        "scenes": [
            {
                "id": "scene-1", "startSec": 0.0, "endSec": 5.0,
                "subject": "제품", "action": "제품을 보여줌", "camera": "클로즈업",
                "framing": "단일 구도", "composition": "중앙", "captionSignals": ["자막"],
                "audioSignals": ["음성"], "visibleContent": "제품", "narrativeFunction": "훅",
            },
            {
                "id": "scene-2", "startSec": 5.0, "endSec": duration_sec,
                "subject": "사용자", "action": "사용함", "camera": "미디엄 샷",
                "framing": "중간 구도", "composition": "전경", "captionSignals": [],
                "audioSignals": [], "visibleContent": "사용 장면", "narrativeFunction": "행동",
            },
        ],
        "frameworkStages": [{
            "id": "stage-1", "name": "훅", "startSec": 0.0, "endSec": duration_sec,
            "role": "hook", "contentSummary": "훅과 행동", "sceneIds": ["scene-1", "scene-2"],
            "transcriptSegmentIds": ["t1"],
            "integratedInterpretation": "훅과 행동을 연결해 관심을 유지한다",
            "videoEvidence": [{"referenceAnalysisId": analysis_id, "frameworkStageId": "stage-1", "startSec": 0.0, "endSec": duration_sec, "observation": "제품과 사용 장면이 순서대로 보인다"}],
        }],
    }
    return build_reference_analysis_result(
        raw,
        reference_analysis_id=analysis_id,
        source_id=source_id,
        duration_sec=Decimal(f"{duration_sec:.3f}"),
    )


def _activity_result(source_id: str, analysis_id: str, editing: str) -> dict:
    result = _canonical_single_call_result(source_id=source_id, analysis_id=analysis_id)
    return {
        "schemaVersion": "reference-analysis-activity-result.v3",
        "contractVersion": "reference_analysis.v3",
        "referenceAnalysisId": analysis_id,
        "sourceId": source_id,
        "applicationAttempt": 1,
        "result": result,
        "privateThumbnail": None,
    }


class ReferenceIntelligenceContractTest(unittest.TestCase):
    def _common_v3_insight(self, first: dict, second: dict, index: int) -> dict:
        def evidence(envelope: dict, role: str | None = None) -> dict:
            item = envelope["result"]["frameworkStages"][0]["videoEvidence"][0]
            observation = item["observation"]
            value = {
                "evidenceRef": {
                    "referenceAnalysisId": item["referenceAnalysisId"], "frameworkStageId": item["frameworkStageId"],
                    "startSec": item["startSec"], "endSec": item["endSec"],
                    "observationSha256": hashlib.sha256(observation.encode("utf-8")).hexdigest(),
                },
                "observation": observation,
            }
            if role:
                value["structuralRole"] = role
            return value
        return {
            "title": f"반복 가능한 훅 전개 {index}", "concept": f"첫 장면에서 문제와 사용 장면을 연결한다 {index}",
            "abstraction": "초기 관찰을 행동 증거로 빠르게 전환한다", "transfer": "첫 장면과 사용 장면을 연속 배치한다",
            "creativeRecombination": {"intent": "행동 이해를 빠르게 만든다", "elements": [evidence(first, "행동 시작"), evidence(second, "행동 확인")], "expectedEffect": "시청자가 다음 행동을 예측한다"},
            "evidence": [evidence(first), evidence(second)],
        }

    def test_canonical_duration_normalizes_json_numbers_to_scale_three(self):
        for value, expected in (
            (85, "85.000"),
            (85.0, "85.000"),
            (85.00, "85.000"),
            (85.000, "85.000"),
            (85.5, "85.500"),
            (85.001, "85.001"),
        ):
            with self.subTest(value=value):
                result = require_canonical_duration_sec(value)
                self.assertEqual(result, Decimal(expected))
                self.assertEqual(result.as_tuple().exponent, -3)

    def test_canonical_duration_rejects_non_exact_or_invalid_json_numbers(self):
        for value in (
            85.0001,
            Decimal("85.0001"),
            float("nan"),
            float("inf"),
            Decimal("NaN"),
            Decimal("Infinity"),
            -1,
            0,
            180.001,
            181,
            None,
            True,
            "85",
            "85.000",
        ):
            with self.subTest(value=value), self.assertRaises(ReferenceIntelligenceContractError):
                require_canonical_duration_sec(value)

    def test_individual_result_preserves_closed_v3_framework_fields(self):
        result = _activity_result(SOURCE_1, ANALYSIS_1, "hard_cut")

        self.assertEqual(result["schemaVersion"], "reference-analysis-activity-result.v3")
        self.assertEqual(result["sourceId"], SOURCE_1)
        self.assertEqual(result["result"]["schemaVersion"], "reference_analysis.v3")
        self.assertEqual(result["result"]["frameworkStages"][0]["sceneIds"], ["scene-1", "scene-2"])
        self.assertIn("videoEvidence", result["result"]["frameworkStages"][0])

    def test_common_v3_preserves_order_and_validates_submitted_video_evidence(self):
        first = _activity_result(SOURCE_1, ANALYSIS_1, "hard_cut")
        second = _activity_result(SOURCE_2, ANALYSIS_2, "dissolve")
        raw_result = {
            "schemaVersion": "reference-common.v3",
            "sourceIds": [SOURCE_1, SOURCE_2],
            "insights": [self._common_v3_insight(first, second, index) for index in range(3)],
        }
        result = build_common_reference_result(
            [first, second], raw_result,
        )

        self.assertEqual(result["schemaVersion"], COMMON_REFERENCE_RESULT_VERSION)
        self.assertEqual(result["sourceIds"], [SOURCE_1, SOURCE_2])
        self.assertEqual(len(result["insights"]), 3)
        self.assertNotIn("externalEvidence", result["insights"][0])

        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([first], raw_result)

    def test_common_rejects_unresolved_evidence(self):
        first = _activity_result(SOURCE_1, ANALYSIS_1, "hard_cut")
        second = _activity_result(SOURCE_2, ANALYSIS_2, "dissolve")
        raw_result = {
            "schemaVersion": "reference-common.v3", "sourceIds": [SOURCE_1, SOURCE_2],
            "insights": [self._common_v3_insight(first, second, index) for index in range(3)],
        }
        raw_result["insights"][0]["evidence"][0]["observation"] = "unresolved"
        with self.assertRaises(ReferenceIntelligenceContractError):
            build_common_reference_result([first, second], raw_result)




def _metadata_payload(duration=None) -> dict:
    return {
        "schemaVersion": "reference-metadata.v1",
        "referenceAnalysisId": ANALYSIS_1,
        "sourceId": SOURCE_1,
        "originalUrl": "https://www.youtube.com/shorts/abc123",
        "platform": "YOUTUBE",
        "platformVideoId": "abc123",
        "durationSec": duration,
    }


def _platform_metadata_payload(platform: str, duration=None) -> dict:
    host = "instagram.com" if platform == "INSTAGRAM" else "tiktok.com"
    return {
        "schemaVersion": "reference-metadata.v1",
        "referenceAnalysisId": ANALYSIS_1,
        "sourceId": SOURCE_1,
        "originalUrl": f"https://www.{host}/shorts/demo",
        "platform": platform,
        "platformVideoId": "demo",
        "durationSec": duration,
    }


def _live_reference_payload() -> dict:
    return {
        "schemaVersion": "reference-individual-analysis.v2",
        "contractVersion": "reference_analysis.v3",
        "referenceAnalysisId": ANALYSIS_1,
        "sourceId": SOURCE_1,
        "source": _source(),
        "analysisContext": {
            "sourceUrl": _source()["originalUrl"],
            "platformType": "YOUTUBE",
            "referenceMode": "REFERENCE_V1",
        },
    }


class ReferenceMetadataActivityTest(unittest.IsolatedAsyncioTestCase):
    async def test_cached_metadata_snapshot_retains_collection_time_without_provider_call(self):
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        snapshot = collect_source_metadata("YOUTUBE", {"statistics": {"viewCount": "0"}}, collected_at="2026-10-27T00:00:00Z")
        with patch("src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata") as fetch:
            result = await fetch_reference_metadata(_metadata_payload(42) | {"sourceMetadata": snapshot})
        fetch.assert_not_called()
        self.assertEqual(result["sourceMetadata"], snapshot)
        invalid = await fetch_reference_metadata(_metadata_payload(42) | {"sourceMetadata": {"bad": "ignored"}})
        self.assertNotIn("sourceMetadata", invalid)

    async def test_optional_snapshot_does_not_overflow_existing_metadata_result_budget(self):
        import json
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        snapshot = collect_source_metadata("YOUTUBE", {"snippet": {"description": "😀" * 20000}, "statistics": {"viewCount": "0"}})
        result = await fetch_reference_metadata(_metadata_payload(42) | {"includeSourceText": True,
            "sourceText": "😀" * 55000, "sourceMetadata": snapshot})
        self.assertEqual(result["sourceMetadata"]["viewCount"], 0)
        self.assertIn("description", result["sourceMetadata"]["truncatedFields"])
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()), 262144)

    async def test_prepared_artifact_keeps_original_keys_and_top_level_snapshot_budget(self):
        import json
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        snapshot = collect_source_metadata("TIKTOK", {"playCount": 0, "text": "😀" * 20000,
            "comments": [{"text": "😀" * 2000} for _ in range(10)]})
        prepared = PreparedBenchmarkSource(mode="apify_external_uri", mime_type="video/mp4", duration_sec=12.0,
            file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", external_uri_platform="TIKTOK",
            external_uri_selected_field="videoMeta.downloadAddr", apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4",
            source_text="😀" * 55000, source_metadata=snapshot)
        with patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", return_value=prepared):
            result = await fetch_reference_metadata(_platform_metadata_payload("TIKTOK") | {
                "includePreparedSource": True, "includeSourceText": True, "originalUrl": "https://www.tiktok.com/@demo/video/1"})
        self.assertEqual(result["sourceMetadata"]["viewCount"], 0)
        self.assertNotIn("sourceMetadata", result["preparedSource"])
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()), 262144)

    async def test_optional_snapshot_budget_includes_prepared_artifact_at_exact_boundary(self):
        import json
        from src.platform.reference_intelligence.source_metadata import collect_source_metadata
        text = "😀" * 14000 + "a" * 143500
        snapshot = collect_source_metadata("TIKTOK", {"playCount": 0, "text": text})
        prepared = PreparedBenchmarkSource(mode="apify_external_uri", mime_type="video/mp4", duration_sec=12.0,
            file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", external_uri_platform="TIKTOK",
            external_uri_selected_field="videoMeta.downloadAddr", apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4",
            source_text=text, source_metadata=snapshot)
        with patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", return_value=prepared):
            result = await fetch_reference_metadata(_platform_metadata_payload("TIKTOK") | {
                "includePreparedSource": True, "includeSourceText": True, "originalUrl": "https://www.tiktok.com/@demo/video/1"})
        self.assertEqual(result["sourceMetadata"]["viewCount"], 0)
        self.assertNotIn("caption", result["sourceMetadata"])
        self.assertIn("caption", result["sourceMetadata"]["truncatedFields"])
        self.assertNotIn("sourceMetadata", result["preparedSource"])
        self.assertEqual(result["sourceText"], text)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()), 262144)

    async def test_source_text_opt_in_fetches_youtube_with_cached_duration(self):
        from src.platform.reference_intelligence.youtube_data_api import YouTubeVideoMetadata
        with patch("src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata", return_value=YouTubeVideoMetadata(Decimal("12"), "  원문\n#태그  ")) as fetch:
            result = await fetch_reference_metadata(_metadata_payload(42) | {"includeSourceText": True})
        fetch.assert_called_once()
        self.assertEqual(result["durationSec"], 42.0)
        self.assertEqual(result["sourceText"], "  원문\n#태그  ")

    async def test_source_text_explicit_null_is_resolved_and_legacy_shape_stays_unchanged(self):
        with patch("src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata") as fetch:
            opted_in = await fetch_reference_metadata(_metadata_payload(42) | {"includeSourceText": True, "sourceText": None})
            legacy = await fetch_reference_metadata(_metadata_payload(42))
        fetch.assert_not_called()
        self.assertIsNone(opted_in["sourceText"])
        self.assertNotIn("sourceText", legacy)

    async def test_metadata_to_analysis_calls_apify_once_for_both_social_platforms(self):
        class AnalysisEngine:
            async def analyze(self, context):
                contexts.append(context)
                source = GeminiDirectBenchmarkAnalysisEngine._prepare_reference_source_with_retry(context=context)
                return BenchmarkAnalysisEngineResult(reference_duration_sec=Decimal(str(source.duration_sec)),
                    reference_analysis_result=_canonical_single_call_result(duration_sec=source.duration_sec))
        contexts = []
        for platform, url, item in (
            ("INSTAGRAM", "https://www.instagram.com/reel/demo/", {"videoUrl": "https://cdn.example/video.mp4", "videoDuration": 12}),
            ("TIKTOK", "https://www.tiktok.com/@demo/video/1", {"videoMeta": {"downloadAddr": "https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4", "duration": 12}}),
        ):
            with self.subTest(platform=platform), \
                 patch("src.platform.benchmark.source_materializer.settings.social_external_uri_instagram_enabled", True), \
                 patch("src.platform.benchmark.source_materializer.settings.social_external_uri_tiktok_enabled", True), \
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "instagram-only"), \
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_tiktok_token", "tiktok-only"), \
                 patch("src.platform.benchmark.apify_social_video_uri.requests.post", return_value=Mock(json=lambda: [item | {"caption": "  원문\n#태그  ", "text": "  원문\n#태그  "}])) as post, \
                 patch("src.platform.benchmark.apify_social_video_uri.cleanup_tiktok_kvs_record") as delete, \
                 patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=AnalysisEngine()):
                metadata = await fetch_reference_metadata(_platform_metadata_payload(platform) | {
                    "includePreparedSource": True, "includeSourceText": True, "durationSec": 12, "originalUrl": url})
                self.assertEqual(metadata["sourceText"], "  원문\n#태그  ")
                self.assertEqual(metadata["sourceMetadata"]["schemaVersion"], "reference-source-metadata.v1")
                self.assertNotIn("sourceMetadata", metadata["preparedSource"])
                self.assertNotIn("sourceText", metadata["preparedSource"])
                analysis = _live_reference_payload() | {
                    "preparedSource": metadata["preparedSource"],
                    "source": {"originalUrl": url, "platform": platform, "platformVideoId": "demo", "durationSec": metadata["durationSec"], "sourceText": metadata["sourceText"]},
                    "analysisContext": {"referenceMode": "REFERENCE_V1", "platformType": platform},
                }
                result = await analyze_individual_reference(analysis)
                self.assertEqual(result["durationSec"], 12.0)
                self.assertEqual(contexts[-1].source_text, "  원문\n#태그  ")
                post.assert_called_once()
                delete.assert_not_called()

    async def test_cached_social_duration_mismatch_and_oversize_text_clean_artifact(self):
        payload = _platform_metadata_payload("TIKTOK") | {"includePreparedSource": True, "includeSourceText": True,
            "originalUrl": "https://www.tiktok.com/@demo/video/1"}
        for duration, text, error in ((13, "raw text", ApplicationError), (None, "x" * 1_000_000, ReferenceIntelligenceContractError)):
            prepared = PreparedBenchmarkSource(mode="apify_external_uri", mime_type="video/mp4", duration_sec=12.0,
                file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
                external_uri_platform="TIKTOK", external_uri_selected_field="videoMeta.downloadAddr",
                apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4", source_text=text)
            with self.subTest(duration=duration), patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", return_value=prepared), patch("src.platform.benchmark.apify_social_video_uri.cleanup_tiktok_kvs_record") as delete:
                with self.assertRaises(error):
                    await fetch_reference_metadata(payload | {"durationSec": duration})
                delete.assert_called_once()

    async def test_youtube_opt_in_missing_title_returns_explicit_null(self):
        from src.platform.reference_intelligence.youtube_data_api import YouTubeVideoMetadata
        with patch("src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata", return_value=YouTubeVideoMetadata(Decimal("12"))) as fetch:
            result = await fetch_reference_metadata(_metadata_payload() | {"includeSourceText": True})
        fetch.assert_called_once()
        self.assertEqual(result["durationSec"], 12.0)
        self.assertIn("sourceText", result)
        self.assertIsNone(result["sourceText"])

    async def test_metadata_cancellation_drains_scraper_then_cleans_unreturned_artifact(self):
        payload = _platform_metadata_payload("TIKTOK") | {"includePreparedSource": True, "includeSourceText": True,
            "originalUrl": "https://www.tiktok.com/@demo/video/1"}
        prepared = PreparedBenchmarkSource(mode="apify_external_uri", mime_type="video/mp4", duration_sec=12.0,
            file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
            external_uri_platform="TIKTOK", external_uri_selected_field="videoMeta.downloadAddr",
            apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4")
        started, release = threading.Event(), threading.Event()
        def scrape(**kwargs):
            started.set()
            if not release.wait(3):
                raise RuntimeError("test scraper was not released")
            return prepared
        with patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", side_effect=scrape), \
             patch("src.platform.benchmark.apify_social_video_uri.cleanup_tiktok_kvs_record") as delete, \
             patch("src.platform.activities.reference_intelligence_activities.activity.in_activity", return_value=True), \
             patch("src.platform.activities.reference_intelligence_activities.activity.heartbeat") as heartbeat:
            task = asyncio.create_task(fetch_reference_metadata(payload))
            self.assertTrue(await asyncio.to_thread(started.wait, 2))
            heartbeat.assert_called()
            task.cancel()
            await asyncio.sleep(0)
            delete.assert_not_called()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
            delete.assert_called_once()

    async def test_metadata_hands_off_external_source_without_early_deletion(self):
        payload = _platform_metadata_payload("TIKTOK") | {"includePreparedSource": True,
            "originalUrl": "https://www.tiktok.com/@demo/video/1"}
        prepared = PreparedBenchmarkSource(mode="apify_external_uri", mime_type="video/mp4", duration_sec=12.0,
            file_uri="https://api.apify.com/v2/key-value-stores/STORE1/records/a.mp4",
            external_uri_platform="TIKTOK", external_uri_selected_field="videoMeta.downloadAddr",
            apify_kvs_store_id="STORE1", apify_kvs_record_key="a.mp4")
        with patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", return_value=prepared) as materialize, \
             patch("src.platform.benchmark.apify_social_video_uri.cleanup_tiktok_kvs_record") as delete:
            result = await fetch_reference_metadata(payload)
            materialize.assert_called_once()
            delete.assert_not_called()
            self.assertEqual(result["preparedSource"]["fileUri"], prepared.file_uri)
            cleanup_payload = dict(schemaVersion="reference-prepared-source.v1", referenceAnalysisId=ANALYSIS_1,
                sourceId=SOURCE_1, originalUrl=payload["originalUrl"], platform="TIKTOK", preparedSource=result["preparedSource"])
            with patch("src.platform.benchmark.source_materializer.settings.apify_tiktok_token", "tiktok-only"):
                self.assertEqual(await cleanup_reference_prepared_source(cleanup_payload), {"cleanupAttempted": True})
            delete.assert_called_once_with(store_id="STORE1", record_key="a.mp4", token="tiktok-only")

    async def test_missing_duration_uses_platform_materializer_for_instagram_and_tiktok(self):
        for platform in ("INSTAGRAM", "TIKTOK"):
            payload = _platform_metadata_payload(platform)
            prepared = SimpleNamespace(duration_sec=15.880998)
            with self.subTest(platform=platform), \
                patch(
                    "src.platform.activities.reference_intelligence_activities._probe_direct_video_metadata"
                ) as generic_probe, \
                patch(
                    "src.platform.activities.reference_intelligence_activities.prepare_benchmark_source",
                    return_value=prepared,
                ) as materialize, \
                patch(
                    "src.platform.activities.reference_intelligence_activities.cleanup_prepared_benchmark_source"
                ) as cleanup:
                result = await fetch_reference_metadata(payload)

            generic_probe.assert_not_called()
            materialize.assert_called_once_with(
                source_url=payload["originalUrl"],
                platform_type=platform,
                project_id=f"reference-{ANALYSIS_1}",
                benchmark_submission_id=f"reference-{ANALYSIS_1}",
            )
            cleanup.assert_called_once_with(prepared)
            self.assertEqual(result["durationSec"], 15.88)
            self.assertEqual(require_canonical_duration_sec(result["durationSec"]), Decimal("15.880"))
            self.assertEqual(prepared.duration_sec, 15.880998)

    async def test_platform_materialized_duration_still_enforces_reference_limit(self):
        for platform in ("INSTAGRAM", "TIKTOK"):
            payload = _platform_metadata_payload(platform)
            prepared = SimpleNamespace(duration_sec=181.0)
            with self.subTest(platform=platform), \
                patch(
                    "src.platform.activities.reference_intelligence_activities._probe_direct_video_metadata"
                ) as generic_probe, \
                patch(
                    "src.platform.activities.reference_intelligence_activities.prepare_benchmark_source",
                    return_value=prepared,
                ), \
                patch(
                    "src.platform.activities.reference_intelligence_activities.cleanup_prepared_benchmark_source"
                ) as cleanup:
                with self.assertRaises(ApplicationError) as raised:
                    await fetch_reference_metadata(payload)

            generic_probe.assert_not_called()
            cleanup.assert_called_once_with(prepared)
            error = raised.exception
            self.assertEqual(error.type, "REFERENCE_ANALYSIS_FAILURE")
            self.assertEqual(error.details[0]["code"], "DURATION_EXCEEDED")
            self.assertEqual(error.details[0]["durationSec"], 181.0)
            self.assertEqual(error.details[0]["maxDurationSec"], 180.0)

    async def test_fetch_reference_metadata_resolves_null_duration_without_work_file(self):
        with patch(
            "src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata",
            return_value=SimpleNamespace(duration_sec=12.5, source_metadata=None),
        ) as probe, patch(
            "src.platform.activities.reference_intelligence_activities._probe_direct_video_metadata"
        ) as ytdlp_probe:
            result = await fetch_reference_metadata(_metadata_payload())

        probe.assert_called_once_with(video_id="abc123", reference_analysis_id=_metadata_payload()["referenceAnalysisId"], include_source_text=False)
        ytdlp_probe.assert_not_called()
        self.assertEqual(result["schemaVersion"], "reference-metadata.v1")
        self.assertEqual(result["durationSec"], 12.5)

    async def test_fetch_reference_metadata_extracts_youtube_id_from_valid_short_url_when_missing(self):
        payload = _metadata_payload()
        payload["platformVideoId"] = ""
        with patch(
            "src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata",
            return_value=SimpleNamespace(duration_sec=12.5, source_metadata=None),
        ) as probe:
            result = await fetch_reference_metadata(payload)

        probe.assert_called_once_with(video_id="abc123", reference_analysis_id=_metadata_payload()["referenceAnalysisId"], include_source_text=False)
        self.assertEqual(result["durationSec"], 12.5)

    async def test_fetch_reference_metadata_preserves_valid_duration(self):
        with patch(
            "src.platform.activities.reference_intelligence_activities._probe_direct_video_metadata"
        ) as probe:
            result = await fetch_reference_metadata(_metadata_payload(42))

        probe.assert_not_called()
        self.assertEqual(result["durationSec"], 42.0)

    async def test_fetch_reference_metadata_truncates_explicit_duration_to_milliseconds(self):
        result = await fetch_reference_metadata(_metadata_payload(15.880998))

        self.assertEqual(result["durationSec"], 15.88)
        self.assertEqual(require_canonical_duration_sec(result["durationSec"]), Decimal("15.880"))

    async def test_fetch_reference_metadata_rejects_raw_limit_excess_before_truncation(self):
        with self.assertRaises(ApplicationError) as raised:
            await fetch_reference_metadata(_metadata_payload(180.0009))

        self.assertEqual(raised.exception.details[0]["code"], "DURATION_EXCEEDED")
        self.assertEqual(raised.exception.details[0]["durationSec"], 180.0009)

    async def test_fetch_reference_metadata_rejects_duration_over_180(self):
        with self.assertRaises(ApplicationError) as raised:
            await fetch_reference_metadata(_metadata_payload(181))

        error = raised.exception
        self.assertEqual(error.type, "REFERENCE_ANALYSIS_FAILURE")
        self.assertTrue(error.non_retryable)
        self.assertEqual(
            error.details[0],
            {
                "schemaVersion": "reference-analysis-error.v1",
                "code": "DURATION_EXCEEDED",
                "retryable": False,
                "referenceAnalysisId": ANALYSIS_1,
                "sourceId": SOURCE_1,
                "durationSec": 181.0,
                "maxDurationSec": 180.0,
                "applicationAttempt": 1,
            },
        )

    async def test_fetch_reference_metadata_maps_probe_failure_to_metadata_unavailable(self):
        with patch(
            "src.platform.activities.reference_intelligence_activities.fetch_youtube_video_metadata",
            side_effect=RuntimeError("provider unavailable"),
        ):
            with self.assertRaises(ApplicationError) as raised:
                await fetch_reference_metadata(_metadata_payload())

        error = raised.exception
        self.assertEqual(error.type, "REFERENCE_ANALYSIS_FAILURE")
        self.assertTrue(error.non_retryable)
        self.assertEqual(error.details[0]["code"], "METADATA_UNAVAILABLE")
        self.assertEqual(error.details[0]["referenceAnalysisId"], ANALYSIS_1)
        self.assertEqual(error.details[0]["sourceId"], SOURCE_1)
        self.assertIsNone(error.details[0]["durationSec"])
        self.assertIsNone(error.details[0]["maxDurationSec"])

    async def test_reference_analysis_namespace_is_reference_analysis_uuid(self):
        captured: dict = {}

        async def fake_runtime(context):
            captured.update(context)
            return {"referenceAnalysis": _canonical_single_call_result(), "durationSec": Decimal("10.000"), "applicationAttempt": 1}

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ):
            result = await analyze_individual_reference(_live_reference_payload())

        self.assertEqual(result["schemaVersion"], "reference-analysis-activity-result.v3")
        self.assertEqual(captured["referenceMode"], "REFERENCE_V1")
        self.assertEqual(captured["projectId"], f"reference-{ANALYSIS_1}")
        self.assertEqual(captured["benchmarkSubmissionId"], f"reference-{ANALYSIS_1}")
        self.assertEqual(captured["source"]["durationSec"], 10)
        self.assertEqual(captured["durationSec"], 10)

    async def test_reference_activity_rejects_invalid_final_narrative_with_typed_failure(self):
        for text, code in (("English-only analysis", "KOREAN_NARRATIVE_REQUIRED"), ("", "MODEL_OUTPUT_INVALID")):
            with self.subTest(text=text):
                canonical = _canonical_single_call_result()
                canonical["videoSummary"]["flow"] = text
                with patch(
                    "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
                    new=AsyncMock(return_value={"referenceAnalysis": canonical, "durationSec": Decimal("10.000")}),
                ), self.assertRaises(ApplicationError) as raised:
                    await analyze_individual_reference(_live_reference_payload())
                self.assertEqual(raised.exception.details[0]["code"], code)
                self.assertEqual(raised.exception.details[0]["stage"], "VALIDATION")
                self.assertTrue(raised.exception.non_retryable)
                self.assertEqual(set(raised.exception.details[0]), {
                    "schemaVersion", "code", "retryable", "referenceAnalysisId", "sourceId", "applicationAttempt", "stage",
                })

    async def test_reference_analysis_normalizes_json_number_duration_before_persistence(self):
        payload = _live_reference_payload()
        payload["source"]["durationSec"] = 85

        async def fake_runtime(context):
            return {
                "referenceAnalysis": _canonical_single_call_result(85.0),
                "durationSec": 85.0,
                "applicationAttempt": 1,
            }

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ):
            result = await analyze_individual_reference(payload)

        self.assertEqual(result["result"]["scenes"][-1]["endSec"], 85.0)
        self.assertEqual(result["result"]["frameworkStages"][0]["endSec"], 85.0)

    async def test_all_reference_platforms_handoff_canonical_analysis_after_metadata(self):
        for platform in ("YOUTUBE", "TIKTOK", "INSTAGRAM"):
            payload = _live_reference_payload()
            payload["source"] = _source() | {
                "platform": platform,
                "originalUrl": f"https://example.test/{platform.lower()}/video",
            }
            payload["analysisContext"] = payload["analysisContext"] | {"platformType": platform}
            captured: dict = {}

            async def fake_runtime(context):
                captured.update(context)
                return {"referenceAnalysis": {"opaque": platform}, "durationSec": Decimal("10.000"), "applicationAttempt": 1}

            with self.subTest(platform=platform), \
                 patch(
                     "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
                     new=AsyncMock(side_effect=fake_runtime),
                 ), patch(
                     "src.platform.activities.reference_intelligence_activities.build_reference_analysis_result",
                     return_value={"schemaVersion": "reference_analysis.v3"},
                 ):
                result = await analyze_individual_reference(payload)

            self.assertEqual(result["schemaVersion"], "reference-analysis-activity-result.v3")
            self.assertEqual(result["referenceAnalysisId"], ANALYSIS_1)
            self.assertEqual(result["sourceId"], SOURCE_1)
            self.assertEqual(captured["platformType"], platform)
            self.assertEqual(captured["referenceMode"], "REFERENCE_V1")

    async def test_reference_activity_envelope_preserves_workflow_and_run_identity(self):
        workflow_id = f"reference-analysis:{ANALYSIS_1}"
        run_id = "019ffa1f-682c-754f-9a7b-3b04f017b646"
        payload = _live_reference_payload() | {
            "workflowId": workflow_id,
            "runId": run_id,
        }

        async def fake_runtime(context):
            return {"referenceAnalysis": {"opaque": "reference"}, "durationSec": Decimal("10.000"), "applicationAttempt": 2}

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ), patch(
            "src.platform.activities.reference_intelligence_activities.build_reference_analysis_result",
            return_value={"schemaVersion": "reference_analysis.v3"},
        ):
            result = await analyze_individual_reference(payload)

        self.assertEqual(
            set(result),
            {
                "schemaVersion",
                "referenceAnalysisId",
                "sourceId",
                "workflowId",
                "runId",
                "applicationAttempt",
                "durationSec",
                "contractVersion",
                "result",
                "privateThumbnail",
            },
        )
        self.assertEqual(result["schemaVersion"], "reference-analysis-activity-result.v3")
        self.assertEqual(result["referenceAnalysisId"], ANALYSIS_1)
        self.assertEqual(result["sourceId"], SOURCE_1)
        self.assertEqual(result["workflowId"], workflow_id)
        self.assertEqual(result["runId"], run_id)
        self.assertEqual(result["applicationAttempt"], 2)
        self.assertEqual(result["durationSec"], 10.0)

    async def test_reference_runtime_context_uses_authoritative_source_id_for_all_platforms(self):
        for platform in ("YOUTUBE", "TIKTOK", "INSTAGRAM"):
            for nested_source_id in (None, "", SOURCE_2):
                with self.subTest(platform=platform, nested_source_id=nested_source_id):
                    payload = _live_reference_payload()
                    payload["source"] = _source() | {
                        "platform": platform,
                        "originalUrl": f"https://example.test/{platform.lower()}/video",
                    }
                    payload["analysisContext"] = payload["analysisContext"] | {"platformType": platform}
                    if nested_source_id is None:
                        payload["analysisContext"].pop("sourceId", None)
                    else:
                        payload["analysisContext"]["sourceId"] = nested_source_id
                    captured: dict = {}

                    async def fake_runtime(context):
                        captured.update(context)
                        return {"referenceAnalysis": {"opaque": platform}, "durationSec": Decimal("10.000"), "applicationAttempt": 1}

                    with patch(
                        "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
                        new=AsyncMock(side_effect=fake_runtime),
                    ), patch(
                        "src.platform.activities.reference_intelligence_activities.build_reference_analysis_result",
                        return_value={"schemaVersion": "reference_analysis.v3"},
                    ):
                        await analyze_individual_reference(payload)

                    self.assertEqual(captured["sourceId"], SOURCE_1)

    async def test_reference_runtime_context_rejects_malformed_authoritative_source_id(self):
        payload = _live_reference_payload()
        payload["sourceId"] = "not-a-uuid"
        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(),
        ) as runtime:
            with self.assertRaises(ReferenceIntelligenceContractError):
                await analyze_individual_reference(payload)

        runtime.assert_not_awaited()

    async def test_youtube_source_fills_missing_analysis_context_platform_type(self):
        payload = _live_reference_payload()
        payload["analysisContext"].pop("platformType")
        captured: dict = {}

        async def fake_runtime(context):
            captured.update(context)
            return {"referenceAnalysis": {"opaque": "youtube"}, "durationSec": Decimal("10.000"), "applicationAttempt": 1}

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ), patch(
            "src.platform.activities.reference_intelligence_activities.build_reference_analysis_result",
            return_value={"schemaVersion": "reference_analysis.v3"},
        ):
            await analyze_individual_reference(payload)

        self.assertEqual(captured["platformType"], "YOUTUBE")
        self.assertEqual(captured["normalizedSourceUrl"], _source()["originalUrl"])

    async def test_youtube_analysis_context_platform_type_is_canonicalized(self):
        payload = _live_reference_payload()
        payload["analysisContext"]["platformType"] = " youtube "
        captured: dict = {}

        async def fake_runtime(context):
            captured.update(context)
            return {"referenceAnalysis": {"opaque": "youtube"}, "durationSec": Decimal("10.000"), "applicationAttempt": 1}

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ), patch(
            "src.platform.activities.reference_intelligence_activities.build_reference_analysis_result",
            return_value={"schemaVersion": "reference_analysis.v3"},
        ):
            await analyze_individual_reference(payload)

        self.assertEqual(captured["platformType"], "YOUTUBE")

    async def test_unknown_reference_platform_does_not_invoke_runtime(self):
        payload = _live_reference_payload()
        payload["source"]["platform"] = "UNKNOWN"
        payload["analysisContext"]["platformType"] = "UNKNOWN"

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(),
        ) as runtime, self.assertRaises(ApplicationError) as raised:
            await analyze_individual_reference(payload)

        runtime.assert_not_awaited()
        self.assertEqual(raised.exception.type, "REFERENCE_ANALYSIS_FAILURE")
        self.assertEqual(raised.exception.details[0]["code"], "INTERNAL")

    async def test_reference_result_ignores_legacy_thumbnail_identity_and_keeps_null_contract(self):
        async def fake_runtime(context):
            result = {"referenceAnalysis": _canonical_single_call_result(), "durationSec": Decimal("10.000"), "applicationAttempt": 1}
            result["thumbnailStorageKey"] = (
                "users/user-1/projects/reference-analysis/benchmark/submissions/"
                "reference-analysis/thumbnail.jpg"
            )
            return result

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ):
            result = await analyze_individual_reference(_live_reference_payload())

        self.assertEqual(result["privateThumbnail"], {
            "schemaVersion": "reference-analysis-thumbnail.v1",
            "thumbnailStorageKey": None,
        })

    async def test_reference_thumbnail_storage_key_null_forwards_as_null(self):
        async def fake_runtime(context):
            result = {"referenceAnalysis": _canonical_single_call_result(), "durationSec": Decimal("10.000"), "applicationAttempt": 1}
            result["thumbnailStorageKey"] = None
            return result

        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=fake_runtime),
        ):
            result = await analyze_individual_reference(_live_reference_payload())

        self.assertIn("privateThumbnail", result)
        self.assertIsNone(result["privateThumbnail"]["thumbnailStorageKey"])

    async def test_restricted_source_has_exact_terminal_details_and_never_calls_gemini(self):
        from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
        from src.platform.benchmark.source_materializer import BenchmarkSourceAccessRestrictedError
        engine = GeminiDirectBenchmarkAnalysisEngine()
        for age_restricted in (True, False):
            for attempt in (1, 2):
                failure = BenchmarkSourceAccessRestrictedError(age_restricted=age_restricted)
                failure.application_attempt = attempt
                for operation in ("metadata", "analysis"):
                    with self.subTest(age_restricted=age_restricted, attempt=attempt, operation=operation):
                        with patch("src.platform.activities.reference_intelligence_activities.prepare_benchmark_source", side_effect=failure), \
                             patch("src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async", new=AsyncMock(side_effect=failure)):
                            with self.assertRaises(ApplicationError) as raised:
                                if operation == "metadata":
                                    await fetch_reference_metadata(_platform_metadata_payload("INSTAGRAM"))
                                else:
                                    await analyze_individual_reference(_live_reference_payload())
                        self.assertEqual(raised.exception.type, "REFERENCE_ANALYSIS_FAILURE")
                        self.assertTrue(raised.exception.non_retryable)
                        self.assertEqual(raised.exception.details[0], {
                            "schemaVersion": "reference-analysis-error.v1", "code": failure.code,
                            "retryable": False, "referenceAnalysisId": ANALYSIS_1, "sourceId": SOURCE_1,
                            "applicationAttempt": attempt, "stage": "MATERIALIZATION",
                        })
            with patch("src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source", side_effect=BenchmarkSourceAccessRestrictedError(age_restricted=age_restricted)) as prepare, \
                 patch.object(engine, "_get_client") as gemini, \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep") as sleep:
                with self.assertRaises(BenchmarkSourceAccessRestrictedError):
                    await engine.analyze(BenchmarkAnalysisEngineContext(project_id="p", benchmark_submission_id="b", source_url="https://www.instagram.com/reel/demo/", platform_type="INSTAGRAM", reference_mode="REFERENCE_V1", reference_analysis_id=ANALYSIS_1, source_id=SOURCE_1))
                prepare.assert_called_once()
                sleep.assert_not_called()
                gemini.assert_not_called()

    async def test_second_source_attempt_restriction_preserves_attempt_without_gemini(self):
        from src.platform.benchmark.source_materializer import BenchmarkSourceAccessRestrictedError
        engine = GeminiDirectBenchmarkAnalysisEngine()
        for age_restricted in (True, False):
            with self.subTest(age_restricted=age_restricted), \
                 patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=engine), \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.prepare_benchmark_source", side_effect=[
                     BenchmarkSourceMaterializationError("source unavailable"),
                     BenchmarkSourceAccessRestrictedError(age_restricted=age_restricted),
                 ]) as prepare, \
                 patch.object(engine, "_get_client") as gemini, \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep") as sleep:
                with self.assertRaises(ApplicationError) as raised:
                    await analyze_individual_reference(_live_reference_payload())
                self.assertEqual(raised.exception.details[0]["applicationAttempt"], 2)
                self.assertEqual(raised.exception.details[0]["code"],
                    "SOURCE_AGE_RESTRICTED" if age_restricted else "SOURCE_ACCESS_RESTRICTED")
                self.assertTrue(raised.exception.non_retryable)
                self.assertEqual(prepare.call_count, 2)
                sleep.assert_called_once()
                gemini.assert_not_called()

    async def test_observed_apify_payload_reaches_both_activities_without_gemini(self):
        description = "Restricted access, only partial data available. Reason: This content is age-restricted based on your age or account settings."
        engine = GeminiDirectBenchmarkAnalysisEngine()
        for operation in ("metadata", "analysis"):
            with self.subTest(operation=operation), \
                 patch("src.platform.benchmark.apify_social_video_uri.requests.post") as post, \
                 patch("src.platform.benchmark.apify_social_video_uri.settings.apify_token", "token"), \
                 patch("src.platform.benchmark.source_materializer.settings.social_external_uri_instagram_enabled", True), \
                 patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=engine), \
                 patch.object(engine, "_get_client") as gemini, \
                 patch("src.platform.benchmark.engines.gemini_direct_engine.time.sleep") as sleep, \
                 self.assertLogs("BukaeWorker", level="INFO") as logs:
                post.return_value.json.return_value = [{"error": "restricted_page", "errorDescription": description}]
                payload = _platform_metadata_payload("INSTAGRAM") | {"originalUrl": "https://www.instagram.com/reel/demo/"}
                with self.assertRaises(ApplicationError) as raised:
                    if operation == "metadata":
                        await fetch_reference_metadata(payload)
                    else:
                        await analyze_individual_reference(_live_reference_payload() | {
                            "source": {"originalUrl": payload["originalUrl"], "platform": "INSTAGRAM"},
                            "analysisContext": {"referenceMode": "REFERENCE_V1", "platformType": "INSTAGRAM"},
                        })
                self.assertEqual(raised.exception.details[0]["code"], "SOURCE_AGE_RESTRICTED")
                self.assertNotIn(description, str(raised.exception))
                self.assertNotIn(description, " ".join(logs.output))
                post.assert_called_once()
                gemini.assert_not_called()
                sleep.assert_not_called()

    async def test_reference_source_materialization_exhaustion_is_terminal_typed_failure(self):
        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=BenchmarkSourceMaterializationError("source unavailable")),
        ):
            with self.assertRaises(ApplicationError) as raised:
                await analyze_individual_reference(_live_reference_payload())

        error = raised.exception
        self.assertEqual(error.type, "REFERENCE_ANALYSIS_FAILURE")
        self.assertTrue(error.non_retryable)
        self.assertEqual(error.details[0]["code"], "SOURCE_UNAVAILABLE")
        self.assertFalse(error.details[0]["retryable"])
        self.assertEqual(error.details[0]["referenceAnalysisId"], ANALYSIS_1)

    async def test_generation_codes_preserve_terminal_identity_envelope(self):
        from src.platform.benchmark.engines.gemini_direct_engine import ReferenceAnalysisGenerationError
        for code in ("KOREAN_NARRATIVE_REQUIRED", "MODEL_OUTPUT_INVALID", "PROVIDER_TEMPORARY_ERROR", "PROVIDER_RATE_LIMITED"):
            stage = "VALIDATION" if code in {"KOREAN_NARRATIVE_REQUIRED", "MODEL_OUTPUT_INVALID"} else "GEMINI"
            error = ReferenceAnalysisGenerationError("private provider payload", code=code, stage=stage, application_attempt=1)
            with self.subTest(code=code), patch(
                "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
                new=AsyncMock(side_effect=error),
            ), self.assertRaises(ApplicationError) as caught:
                await analyze_individual_reference(_live_reference_payload())
            self.assertEqual(caught.exception.type, "REFERENCE_ANALYSIS_FAILURE")
            self.assertTrue(caught.exception.non_retryable)
            self.assertEqual(caught.exception.details[0], {
                "schemaVersion": "reference-analysis-error.v1", "code": code, "retryable": False,
                "referenceAnalysisId": ANALYSIS_1, "sourceId": SOURCE_1,
                "applicationAttempt": 1, "stage": stage,
            })
            self.assertNotIn("private provider payload", str(caught.exception))

    async def test_reference_duration_failure_preserves_typed_duration_details(self):
        failure = BenchmarkSourceDurationExceededError(duration_sec=181.0, max_duration_sec=180.0)
        with patch(
            "src.platform.activities.reference_intelligence_activities.build_benchmark_analysis_async",
            new=AsyncMock(side_effect=failure),
        ):
            with self.assertRaises(ApplicationError) as raised:
                await analyze_individual_reference(_live_reference_payload())

        error = raised.exception
        self.assertEqual(error.type, "REFERENCE_ANALYSIS_FAILURE")
        self.assertTrue(error.non_retryable)
        self.assertEqual(error.details[0]["code"], "DURATION_EXCEEDED")
        self.assertEqual(error.details[0]["durationSec"], 181.0)
        self.assertEqual(error.details[0]["maxDurationSec"], 180.0)


if __name__ == "__main__":
    unittest.main()
