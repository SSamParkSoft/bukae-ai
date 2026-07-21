import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from google.genai import types

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.engines.gemini_direct_engine import (
    GeminiDirectAnalysisResponseError,
    GeminiDirectBenchmarkAnalysisEngine,
    _benchmark_transcript_context_prompt,
    _build_benchmark_analysis_contents,
    _is_transcript_compact_retry_eligible,
    _without_progress_callback,
)
from src.platform.benchmark.engines.gemini_transcript_extraction_runner import (
    GeminiBenchmarkTranscriptExtractionRunner,
    transcript_chunk_progress_percent,
    transcript_chunk_retry_progress_percent,
)
from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate, GeminiVideoPartFactory
from src.platform.benchmark.prompts.gemini_narration_extraction_prompt import (
    GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
    build_gemini_benchmark_narration_chunk_prompt,
    build_gemini_benchmark_narration_compact_retry_prompt,
)
from src.platform.benchmark.prompts.gemini_subtitle_ocr_extraction_prompt import (
    GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT,
)
from src.platform.benchmark.prompts.gemini_transcript_extraction_prompt import (
    build_gemini_benchmark_transcript_chunk_prompt,
    build_gemini_benchmark_transcript_compact_retry_prompt,
)
from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.platform.benchmark.transcript_chunk_inputs import TranscriptChunkInputBuilder
from src.platform.benchmark.script_tracks import build_benchmark_script_tracks, BenchmarkScriptTrackValidationError
from src.platform.benchmark.transcript_extraction import (
    BenchmarkTranscriptNormalizationError,
    _assign_segments_to_best_analysis_scene,
    apply_transcript_payload_to_normalized_analysis,
    build_benchmark_transcript_context,
    merge_benchmark_transcript_chunks,
    merge_speech_transcript_with_screen_text,
    normalize_benchmark_transcript_payload,
)
from src.utils.settings import settings


class BenchmarkTranscriptExtractionTest(unittest.TestCase):
    def test_rejects_transcript_segments_without_valid_type_or_time_bounds(self):
        invalid_segments = [
            {"start_time_sec": 0, "end_time_sec": 1, "text": "type 없음"},
            {"type": "SPEECH", "end_time_sec": 1, "text": "start 없음"},
            {"type": "SPEECH", "start_time_sec": 0, "text": "end 없음"},
            {"type": "UNKNOWN", "start_time_sec": 0, "end_time_sec": 1, "text": "잘못된 type"},
            {"type": "SPEECH", "start_time_sec": float("nan"), "end_time_sec": 1, "text": "NaN"},
            {"type": "SPEECH", "start_time_sec": 1, "end_time_sec": 1, "text": "빈 구간"},
        ]

        for segment in invalid_segments:
            with self.subTest(segment=segment), self.assertRaises(BenchmarkTranscriptNormalizationError):
                normalize_benchmark_transcript_payload({"segments": [segment]})

    def test_api_scene_transcript_builder_preserves_scene_identity_fields(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "structure": {
                        "scenes": [
                            {
                                "scene_number": 1,
                                "scene_id": "source_scene_001",
                                "scene_title": "첫 장면",
                                "scene_point": "문제 제기",
                                "scene_role": "도입",
                                "start_time_sec": 0,
                                "end_time_sec": 2,
                                "visual_summary": "문제를 보여줌",
                            }
                        ]
                    }
                }
            },
            {
                "segments": [
                    {"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 1, "text": "문제입니다"}
                ]
            },
        )

        scene = result["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(scene["scene_id"], "source_scene_001")
        self.assertEqual(scene["scene_title"], "첫 장면")
        self.assertEqual(scene["scene_point"], "문제 제기")
    def _transcript_runner(self):
        return GeminiBenchmarkTranscriptExtractionRunner(
            create_client=lambda: None,
            close_client=lambda _client: None,
            parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
            emit_progress=lambda *_args, **_kwargs: None,
            analysis_response_error_type=GeminiDirectAnalysisResponseError,
        )

    def test_direct_engine_progress_accepts_optional_metadata_without_payload_contract_change(self):
        events = []
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
            progress_callback=events.append,
        )

        GeminiDirectBenchmarkAnalysisEngine._emit_progress(
            context,
            stage="transcript_subrange_retry",
            stage_label="부분 구간을 다시 추출하고 있습니다.",
            stage_index=7,
            percent=76,
            metadata={"parent_chunk_index": 1, "subchunk_index": 2},
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["stage"], "transcript_subrange_retry")
        self.assertEqual(events[0]["percent"], 76)
        self.assertNotIn("metadata", events[0])

    def test_merged_transcript_preserves_uncovered_ranges_for_script_track_failure(self):
        merged = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "segments": [
                    {"type": "ON_SCREEN_TEXT", "start_time_sec": 0, "end_time_sec": 1, "text": "자막", "is_overlay": False}
                ],
                "coverage_report": {
                    "uncovered_ranges": [{"start_time_sec": 8, "end_time_sec": 10, "reason": "failed"}]
                },
            },
            speech_payload={
                "segments": [
                    {"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 1, "text": "발화"}
                ],
            },
        )

        self.assertEqual(len(merged["coverage_report"]["uncovered_ranges"]), 1)
        with self.assertRaises(BenchmarkScriptTrackValidationError):
            build_benchmark_script_tracks(merged)

    def test_transcript_segments_are_not_spread_by_scene_speech_capacity(self):
        scenes = [
            {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 10.0},
            {"scene_number": 2, "start_time_sec": 10.0, "end_time_sec": 20.0},
        ]
        segments = [
            {"type": "SPEECH", "start_time_sec": 1.0, "end_time_sec": 2.0, "text": "첫 발화"},
            {"type": "SPEECH", "start_time_sec": 3.0, "end_time_sec": 4.0, "text": "둘째 발화"},
            {"type": "SPEECH", "start_time_sec": 5.0, "end_time_sec": 6.0, "text": "셋째 발화"},
        ]

        assigned = _assign_segments_to_best_analysis_scene(scenes, segments)

        self.assertEqual([segment["text"] for segment in assigned[0]], ["첫 발화", "둘째 발화", "셋째 발화"])
        self.assertNotIn(1, assigned)

    def test_parallel_transcript_context_removes_progress_callback(self):
        events = []
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
            progress_callback=events.append,
        )

        parallel_context = _without_progress_callback(context)

        self.assertIsNone(parallel_context.progress_callback)
        self.assertEqual(parallel_context.project_id, context.project_id)
        self.assertIsNot(parallel_context, context)

    def test_subtitle_ocr_video_input_uses_configured_fps(self):
        engine = GeminiDirectBenchmarkAnalysisEngine()
        fallback = GeminiVideoInputCandidate(method="inline_data", local_path=Path("source.mp4"), mime_type="video/mp4")
        source_video_asset = SimpleNamespace(
            muted_ocr_local_path=Path("muted_ocr.webm"),
            muted_ocr_content_type="video/webm",
            muted_ocr_public_url="",
        )

        with patch.object(settings, "benchmark_subtitle_ocr_video_fps", 2.0):
            candidate = engine._subtitle_ocr_video_input(
                source_video_asset=source_video_asset,
                fallback_video_input=fallback,
            )

        self.assertEqual(candidate.method, "inline_muted_ocr_data")
        self.assertEqual(candidate.fps, 2.0)

    def test_gemini_video_part_uses_candidate_fps(self):
        with TemporaryDirectory() as temp_dir:
            video_path = Path(temp_dir) / "muted_ocr.webm"
            video_path.write_bytes(b"fake video")

            part = GeminiVideoPartFactory().build(
                video_input=GeminiVideoInputCandidate(
                    method="inline_muted_ocr_data",
                    local_path=video_path,
                    mime_type="video/webm",
                    fps=2.0,
                )
            )

        self.assertEqual(part.video_metadata.fps, 2.0)

    def test_build_benchmark_transcript_context_preserves_sentence_and_unit_ids(self):
        context = build_benchmark_transcript_context(
            {
                "pipeline_route": "mixed_narration_subtitle",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0.0,
                        "end_time_sec": 3.0,
                        "text": "첫 문장입니다. 둘째 문장입니다.",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "text": "첫 자막",
                        "confidence": "OBSERVED",
                        "subtitle_role": "speech_caption",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1.0,
                        "end_time_sec": 2.0,
                        "text": "둘째 자막입니다.",
                        "confidence": "OBSERVED",
                        "subtitle_role": "speech_caption",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                ],
            }
        )

        self.assertEqual(context["version"], "benchmark_transcript_context.v1")
        self.assertEqual(context["pipeline_route"], "mixed_narration_subtitle")
        self.assertEqual([item["sentence_id"] for item in context["spoken_sentences"]], ["ss_001", "ss_002"])
        self.assertEqual(context["spoken_sentences"][0]["unit_ids"], ["s_001"])
        self.assertEqual(context["display_sentences"][0]["sentence_id"], "ds_001")
        self.assertEqual(context["display_sentences"][0]["unit_ids"], ["d_001", "d_002"])

    def test_build_benchmark_transcript_context_collapses_repeated_overlays(self):
        context = build_benchmark_transcript_context(
            {
                "pipeline_route": "subtitle_dominant",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 5.0,
                        "text": "<고정 제목>",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 5.5,
                        "end_time_sec": 10.0,
                        "text": "<고정 제목>",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ],
            }
        )

        self.assertEqual(len(context["repeated_overlays"]), 1)
        self.assertEqual(context["repeated_overlays"][0]["count"], 2)
        self.assertEqual(context["repeated_overlays"][0]["unit_ids"], ["d_001", "d_002"])

    def test_build_benchmark_transcript_context_excludes_raw_payload_and_supports_subtitle_only(self):
        context = build_benchmark_transcript_context(
            {
                "pipeline_route": "subtitle_dominant",
                "chunks": [{"raw_payload": {"segments": [{"text": "원문"}]}}],
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "text": "자막만 있습니다.",
                        "confidence": "PARTIAL",
                        "subtitle_role": "speech_caption",
                        "is_overlay": False,
                        "overlay_type": "none",
                    }
                ],
            }
        )

        self.assertEqual(context["pipeline_route"], "subtitle_dominant")
        self.assertEqual(context["spoken_sentences"], [])
        self.assertEqual(context["display_sentences"][0]["unit_ids"], ["d_001"])
        self.assertEqual(context["low_confidence_segments"][0]["unit_id"], "d_001")
        self.assertNotIn("chunks", context)
        self.assertNotIn("raw_payload", str(context))

    def test_benchmark_analysis_contents_appends_compact_transcript_context(self):
        contents = _build_benchmark_analysis_contents(
            video_part=types.Part(text="video"),
            transcript_context={
                "version": "benchmark_transcript_context.v1",
                "pipeline_route": "mixed_narration_subtitle",
                "spoken_sentences": [{"sentence_id": "ss_001", "text": "문장입니다."}],
                "display_sentences": [],
            },
        )

        self.assertEqual(len(contents.parts), 3)
        context_text = contents.parts[2].text
        self.assertIn("앞단 transcript context", context_text)
        self.assertIn("mixed_narration_subtitle", context_text)
        self.assertIn("최종 응답 schema는 기존 benchmark analysis JSON만 유지", context_text)

    def test_benchmark_transcript_context_prompt_keeps_context_out_of_output_schema(self):
        prompt = _benchmark_transcript_context_prompt(
            {
                "version": "benchmark_transcript_context.v1",
                "chunks": [{"raw_payload": {"segments": [{"text": "원문"}]}}],
                "spoken_sentences": [{"sentence_id": "ss_001", "text": "문장입니다."}],
            }
        )

        self.assertIn("context 객체 자체를 출력하지 마세요", prompt)
        self.assertIn("한 scene에는 여러 sentence가 들어갈 수 있습니다", prompt)
        self.assertNotIn("raw_payload", prompt)

    def test_transcript_chunk_progress_leaves_room_for_analysis_refinement(self):
        self.assertEqual(transcript_chunk_progress_percent(0, 3), 35)
        self.assertEqual(transcript_chunk_progress_percent(3, 3), 45)

    def test_normalizer_preserves_subtitle_role_and_overlay_contract(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 10,
                        "text": "대학내일",
                        "confidence": "OBSERVED",
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    }
                ],
            }
        )

        segment = payload["segments"][0]
        self.assertEqual(segment["subtitle_role"], "brand_or_source")
        self.assertTrue(segment["is_overlay"])
        self.assertEqual(segment["overlay_type"], "persistent")

    def test_speech_probe_routes_subtitle_dominant_below_threshold(self):
        runner = self._transcript_runner()
        source_path = Path(__file__)
        prepared_source = PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(source_path),
            mime_type="video/webm",
            local_path=source_path,
            duration_sec=3.0,
        )
        speech_payload = {
            "language": "ko",
            "script_source": "narration",
            "segments": [
                {"type": "SPEECH", "start_time_sec": 0, "end_time_sec": 1, "text": "하나", "confidence": "OBSERVED"}
            ],
        }

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_short_video_speech_transcription_max_seconds", 10), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_unit_threshold", 7), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
                 return_value=(normalize_benchmark_transcript_payload(speech_payload), {"status": "success"}),
             ):
            _, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project",
                    benchmark_submission_id="submission",
                    source_url="https://example.com/video",
                    platform_type="INSTAGRAM",
                ),
            )

        self.assertEqual(trace["speech_unit_count"], 1)
        self.assertEqual(trace["faster_whisper_segment_count"], 1)
        self.assertEqual(trace["faster_whisper_segments"][0]["text"], "하나")
        self.assertEqual(trace["speech_unit_threshold"], 7)
        self.assertEqual(trace["speech_tail_gap_sec"], 2.0)
        self.assertTrue(trace["speech_tail_reached"])
        self.assertEqual(trace["pipeline_route"], "subtitle_dominant")

    def test_scene_orchestration_keeps_speech_in_time_scene_and_separates_overlay(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 10.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "segments": [
                    {"type": "SPEECH", "start_time_sec": 1.0, "end_time_sec": 1.5, "text": "첫 문장", "confidence": "OBSERVED"},
                    {"type": "SPEECH", "start_time_sec": 2.0, "end_time_sec": 2.5, "text": "둘째 문장", "confidence": "OBSERVED"},
                    {"type": "SPEECH", "start_time_sec": 3.0, "end_time_sec": 3.5, "text": "셋째 문장", "confidence": "OBSERVED"},
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1.0,
                        "end_time_sec": 9.0,
                        "text": "계속 뜨는 브랜드",
                        "confidence": "OBSERVED",
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 6.0,
                        "end_time_sec": 7.0,
                        "text": "계속 뜨는 브랜드 장면 자막",
                        "confidence": "OBSERVED",
                        "subtitle_role": "speech_caption",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                ],
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["spoken_transcript"], "첫 문장 둘째 문장 셋째 문장")
        self.assertEqual(scenes[1]["scene_transcript"]["spoken_transcript"], "")
        self.assertEqual(scenes[0]["scene_transcript"]["on_screen_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(scenes[0]["scene_transcript"]["display_script"], "")
        self.assertEqual(scenes[1]["scene_transcript"]["on_screen_text"], ["계속 뜨는 브랜드", "계속 뜨는 브랜드 장면 자막"])
        self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(scenes[1]["scene_transcript"]["display_script"], "장면 자막")
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(api_scenes[0]["on_screen_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(api_scenes[0]["overlay_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(api_scenes[0]["display_script"], "")
        self.assertEqual(api_scenes[1]["on_screen_text"], ["계속 뜨는 브랜드", "계속 뜨는 브랜드 장면 자막"])
        self.assertEqual(api_scenes[1]["overlay_text"], ["계속 뜨는 브랜드"])
        self.assertEqual(api_scenes[1]["display_script"], "장면 자막")

    def test_scene_boundary_expands_to_cover_owned_transcript_units(self):
        normalized = {
            "benchmark_breakdown": {
                "scenes": [
                    {
                        "scene_number": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.78,
                        "duration_sec": 2.78,
                        "scene_transcript": {"spoken_sentence_ids": ["ss_001"], "display_unit_ids": ["d_001", "d_002"]},
                    },
                    {
                        "scene_number": 2,
                        "start_time_sec": 2.78,
                        "end_time_sec": 6.58,
                        "duration_sec": 3.8,
                        "time_range": "00:03 - 00:07",
                        "visual_summary": "몸이 좋은 남성 사진이 나옵니다.",
                        "scene_transcript": {
                            "spoken_sentence_ids": ["ss_002", "ss_003"],
                            "display_unit_ids": ["d_003", "d_004", "d_005", "d_006"],
                        },
                    },
                    {
                        "scene_number": 3,
                        "start_time_sec": 6.58,
                        "end_time_sec": 14.04,
                        "duration_sec": 7.46,
                        "time_range": "00:07 - 00:14",
                        "visual_summary": "깔끔한 외모의 남성 사진이 나옵니다.",
                        "scene_transcript": {"spoken_sentence_ids": ["ss_004"], "display_unit_ids": ["d_007", "d_008"]},
                    },
                ]
            },
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 2.78,
                            "duration_sec": 2.78,
                            "scene_transcript": {"spoken_sentence_ids": ["ss_001"], "display_unit_ids": ["d_001", "d_002"]},
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 2.78,
                            "end_time_sec": 6.58,
                            "duration_sec": 3.8,
                            "time_range": "00:03 - 00:07",
                            "visual_summary": "몸이 좋은 남성 사진이 나옵니다.",
                            "scene_transcript": {
                                "spoken_sentence_ids": ["ss_002", "ss_003"],
                                "display_unit_ids": ["d_003", "d_004", "d_005", "d_006"],
                            },
                        },
                        {
                            "scene_number": 3,
                            "start_time_sec": 6.58,
                            "end_time_sec": 14.04,
                            "duration_sec": 7.46,
                            "time_range": "00:07 - 00:14",
                            "visual_summary": "깔끔한 외모의 남성 사진이 나옵니다.",
                            "scene_transcript": {"spoken_sentence_ids": ["ss_004"], "display_unit_ids": ["d_007", "d_008"]},
                        },
                    ]
                }
            },
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.78,
                        "text": "남자가 봤을 때도 잘생긴 남자 특징 정리해볼게요.",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.5,
                        "text": "남자가 봐도 잘생긴 남자 특징",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1.5,
                        "end_time_sec": 2.5,
                        "text": "존잘남 분석 들어갑니다!",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "SPEECH",
                        "start_time_sec": 2.94,
                        "end_time_sec": 4.18,
                        "text": "일단 몸이 좋습니다.",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "SPEECH",
                        "start_time_sec": 4.36,
                        "end_time_sec": 8.1,
                        "text": "키가 크거나 어깨가 넓거나 팔근육이 있어서 아우라가 있습니다.",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 2.5,
                        "end_time_sec": 4.5,
                        "text": "일단 몸이 좋습니다",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 4.5,
                        "end_time_sec": 5.5,
                        "text": "키가 크거나 어깨가 넓거나",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 5.5,
                        "end_time_sec": 7.0,
                        "text": "팔근육이 있어서",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 7.0,
                        "end_time_sec": 8.5,
                        "text": "아우라가 있습니다",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "SPEECH",
                        "start_time_sec": 8.36,
                        "end_time_sec": 14.04,
                        "text": "그리고 머리, 눈썹, 수염 같은 잔털 관리가 진짜 깔끔하고 무엇보다 피부가 좋습니다.",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 8.5,
                        "end_time_sec": 9.5,
                        "text": "그리고 머리",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 9.5,
                        "end_time_sec": 10.5,
                        "text": "눈썹, 수염같은",
                        "confidence": "OBSERVED",
                        "is_overlay": False,
                        "overlay_type": "none",
                    },
                ],
                "speech_confirmation_segments": [
                    {"type": "SPEECH", "start_time_sec": 7.16, "end_time_sec": 7.88, "text": "아우라가", "confidence": "OBSERVED"},
                    {"type": "SPEECH", "start_time_sec": 7.88, "end_time_sec": 8.1, "text": "있습니다.", "confidence": "OBSERVED"},
                    {"type": "SPEECH", "start_time_sec": 8.36, "end_time_sec": 9.1, "text": "그리고", "confidence": "OBSERVED"},
                ],
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)

        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]
        breakdown_scenes = result["benchmark_breakdown"]["scenes"]
        self.assertEqual(scenes[1]["end_time_sec"], 8.5)
        self.assertEqual(scenes[1]["duration_sec"], 5.72)
        self.assertEqual(scenes[2]["start_time_sec"], 8.5)
        self.assertEqual(breakdown_scenes[1]["end_time_sec"], 8.5)
        self.assertEqual(breakdown_scenes[2]["start_time_sec"], 8.5)
        self.assertIn("아우라가 있습니다", scenes[1]["scene_transcript"]["spoken_transcript"])
        self.assertIn("아우라가 있습니다", result["benchmark_scene_transcripts"]["scenes"][1]["spoken_transcript"])

    def test_repeated_persistent_title_across_chunks_stays_timed_not_global(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 10.0, "scene_transcript": {}},
                        {"scene_number": 3, "start_time_sec": 10.0, "end_time_sec": 15.0, "scene_transcript": {}},
                        {"scene_number": 4, "start_time_sec": 15.0, "end_time_sec": 20.0, "scene_transcript": {}},
                        {"scene_number": 5, "start_time_sec": 20.0, "end_time_sec": 25.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 19.5,
                    "payload": {
                        "segments": [
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 0.0,
                                "end_time_sec": 0.5,
                                "text": "여자친구 삐졌을 때 대처법",
                                "confidence": "OBSERVED",
                                "subtitle_role": "persistent_title",
                                "is_overlay": True,
                                "overlay_type": "persistent",
                            },
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 6.0,
                                "end_time_sec": 7.0,
                                "text": "장면 자막",
                                "confidence": "OBSERVED",
                                "subtitle_role": "speech_caption",
                                "is_overlay": False,
                                "overlay_type": "none",
                            },
                        ]
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 19.5,
                    "end_time_sec": 25.4,
                    "payload": {
                        "segments": [
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 0.0,
                                "end_time_sec": 0.5,
                                "text": "여자친구 삐졌을 때 대처법",
                                "confidence": "OBSERVED",
                                "subtitle_role": "persistent_title",
                                "is_overlay": True,
                                "overlay_type": "persistent",
                            }
                        ]
                    },
                },
            ],
            duration_sec=25.4,
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["여자친구 삐졌을 때 대처법"])
        self.assertEqual(scenes[1]["scene_transcript"].get("overlay_text", []), [])
        self.assertEqual(scenes[2]["scene_transcript"].get("overlay_text", []), [])
        self.assertEqual(scenes[3]["scene_transcript"]["overlay_text"], ["여자친구 삐졌을 때 대처법"])
        self.assertEqual(scenes[4]["scene_transcript"].get("overlay_text", []), [])
        self.assertEqual(scenes[1]["scene_transcript"]["display_script"], "장면 자막")

    def test_repeated_brand_overlay_across_chunks_remains_global_for_every_scene(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 10.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 5.0,
                        "text": "@bukae",
                        "confidence": "OBSERVED",
                        "chunk_index": 1,
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 5.0,
                        "end_time_sec": 10.0,
                        "text": "@bukae",
                        "confidence": "OBSERVED",
                        "chunk_index": 2,
                        "subtitle_role": "brand_or_source",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ]
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["@bukae"])
        self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["@bukae"])

    def test_persistent_titles_from_user_case_assign_by_observed_ranges(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 2.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 2.0, "end_time_sec": 12.0, "scene_transcript": {}},
                        {"scene_number": 3, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 12.5,
                        "text": "T가 관계를 이어가고 싶을 때 :",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 12.5,
                        "end_time_sec": 21.2,
                        "text": "아닐 때 :",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ]
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["T가 관계를 이어가고 싶을 때 :"])
        self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["T가 관계를 이어가고 싶을 때 :"])
        self.assertEqual(scenes[2]["scene_transcript"]["overlay_text"], ["아닐 때 :"])

    def test_contained_overlay_range_keeps_both_overlays_in_scene(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 12.0,
                        "text": "큰 고정자막",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1.0,
                        "end_time_sec": 6.0,
                        "text": "보조 고정자막",
                        "confidence": "OBSERVED",
                        "subtitle_role": "content_caption",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ]
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scene = result["normalized_analysis_tabs"]["structure"]["scenes"][0]

        self.assertEqual(scene["scene_transcript"]["overlay_text"], ["큰 고정자막", "보조 고정자막"])

    def test_boundary_overlapping_titles_assign_to_respective_scenes(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 12.0,
                        "text": "앞 오버레이",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 11.0,
                        "end_time_sec": 21.0,
                        "text": "뒤 오버레이",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ]
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["앞 오버레이"])
        self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["뒤 오버레이"])

    def test_short_boundary_overlay_goes_to_later_scene_only(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0.0,
                        "end_time_sec": 12.0,
                        "text": "앞 오버레이",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 11.0,
                        "end_time_sec": 13.0,
                        "text": "짧은 뒤 오버레이",
                        "confidence": "OBSERVED",
                        "subtitle_role": "persistent_title",
                        "is_overlay": True,
                        "overlay_type": "persistent",
                    },
                ]
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["앞 오버레이"])
        self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["짧은 뒤 오버레이"])

    def test_single_chunk_title_overlay_stays_timed_not_global(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0, "scene_transcript": {}},
                        {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 10.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "segments": [
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 0.0,
                                "end_time_sec": 0.5,
                                "text": "오늘의 핵심",
                                "confidence": "OBSERVED",
                                "subtitle_role": "persistent_title",
                                "is_overlay": True,
                                "overlay_type": "persistent",
                            }
                        ]
                    },
                }
            ],
            duration_sec=10.0,
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["오늘의 핵심"])
        self.assertEqual(scenes[1]["scene_transcript"].get("overlay_text", []), [])

        conflicting_transcript = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "segments": [
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 0.0,
                                "end_time_sec": 0.5,
                                "text": "첫 번째 챕터",
                                "confidence": "OBSERVED",
                                "subtitle_role": "persistent_title",
                                "is_overlay": True,
                                "overlay_type": "persistent",
                            },
                            {
                                "type": "ON_SCREEN_TEXT",
                                "start_time_sec": 6.0,
                                "end_time_sec": 6.5,
                                "text": "두 번째 챕터",
                                "confidence": "OBSERVED",
                                "subtitle_role": "persistent_title",
                                "is_overlay": True,
                                "overlay_type": "persistent",
                            },
                        ]
                    },
                }
            ],
            duration_sec=10.0,
        )

        conflicted = apply_transcript_payload_to_normalized_analysis(normalized, conflicting_transcript)
        conflicted_scenes = conflicted["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(conflicted_scenes[0]["scene_transcript"]["overlay_text"], ["첫 번째 챕터"])
        self.assertEqual(conflicted_scenes[1]["scene_transcript"]["overlay_text"], ["두 번째 챕터"])

    def test_scene_on_screen_text_keeps_all_assigned_items_beyond_display_limit(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 10.0, "scene_transcript": {}},
                    ]
                }
            }
        }
        transcript = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": index,
                        "end_time_sec": index + 0.2,
                        "text": text,
                        "confidence": "OBSERVED",
                        "subtitle_role": "speech_caption",
                        "is_overlay": False,
                    }
                    for index, text in enumerate(["첫째", "둘째", "셋째", "넷째", "다섯째", "여섯째", "ㄷㅂ ㄷㅂ"], 1)
                ],
            }
        )

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scene = result["benchmark_scene_transcripts"]["scenes"][0]

        self.assertEqual(scene["on_screen_text"], ["첫째", "둘째", "셋째", "넷째", "다섯째", "여섯째", "ㄷㅂ ㄷㅂ"])
        self.assertEqual(scene["display_script"], "첫째, 둘째, 셋째, 넷째, 다섯째, 여섯째, ㄷㅂ ㄷㅂ")

    def test_transcript_chunk_retry_progress_stays_inside_current_chunk_window(self):
        self.assertEqual(transcript_chunk_retry_progress_percent(1, 2, subchunk_index=1, subchunk_count=3), 36)
        self.assertEqual(transcript_chunk_retry_progress_percent(1, 2, subchunk_index=3, subchunk_count=3), 39)
        self.assertEqual(transcript_chunk_retry_progress_percent(2, 2, subchunk_index=1, subchunk_count=3), 41)
        self.assertEqual(transcript_chunk_retry_progress_percent(2, 2, subchunk_index=3, subchunk_count=3), 44)

    def test_transcript_prompt_prioritizes_primary_caption_zone_without_ignoring_other_text(self):
        prompt = build_gemini_benchmark_transcript_chunk_prompt(
            start_time_sec=0,
            end_time_sec=8,
        )

        self.assertIn("하단 primary caption zone", prompt)
        self.assertIn("하단만 보라는 뜻은 아니며", prompt)
        self.assertIn("full_on_screen_text에 보존", prompt)

    def test_transcript_extraction_disables_thinking_config(self):
        class FakeModels:
            def __init__(self):
                self.config = None

            def generate_content(self, **kwargs):
                self.config = kwargs["config"]
                return SimpleNamespace(
                    parsed={"version": "benchmark_transcript.v2", "segments": []},
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

        class FakeClient:
            def __init__(self):
                self.models = FakeModels()

        fake_client = FakeClient()
        runner = GeminiBenchmarkTranscriptExtractionRunner(
            create_client=lambda: fake_client,
            close_client=lambda _client: None,
            parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
            emit_progress=lambda *_args, **_kwargs: None,
            analysis_response_error_type=GeminiDirectAnalysisResponseError,
        )

        with patch.object(settings, "benchmark_analysis_thinking_level", "low"):
            runner._generate_transcript_extraction_response(
                model_name="gemini-3.1-flash-lite",
                video_part=types.Part(text="video-placeholder"),
                prompt_text="{}",
            )

        self.assertIsNone(getattr(fake_client.models.config, "thinking_config", None))

    def test_subtitle_ocr_prompt_preserves_short_partial_and_repeated_text_events(self):
        prompt = GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT

        self.assertIn("짧게 지나가는 자막", prompt)
        self.assertIn("0.5초 미만", prompt)
        self.assertIn("confidence=PARTIAL", prompt)
        self.assertIn("별도 segment로 남깁니다", prompt)
        self.assertIn("semantic filtering이나 dedupe를 하지 않습니다", prompt)
        self.assertIn("OCR 단계에서는 보이는 텍스트를 최대한 보존합니다", prompt)
        self.assertIn("5~6글자만 남긴 뒤", prompt)
        self.assertIn('"..."로 줄입니다', prompt)

    def test_faster_whisper_confirms_gemini_speech_without_replacing_text(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "script_source": "narration",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 18,
                        "end_time_sec": 25,
                        "text": "저는 요 두 가지 컬러 강추합니다",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 18,
                        "end_time_sec": 25,
                        "text": "곧 업로드할 예정!!",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "script_source": "narration",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 18.2,
                        "end_time_sec": 24.7,
                        "text": "저는 요 두 가지 컬러 강추합니다",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        self.assertEqual(payload["full_spoken_transcript"], "저는 요 두 가지 컬러 강추합니다")
        self.assertEqual(payload["full_on_screen_text"], ["곧 업로드할 예정!!"])
        self.assertEqual(
            {(segment["type"], segment["text"]) for segment in payload["segments"]},
            {
                ("SPEECH", "저는 요 두 가지 컬러 강추합니다"),
                ("ON_SCREEN_TEXT", "곧 업로드할 예정!!"),
            },
        )

    def test_faster_whisper_does_not_add_unseen_gemini_speech(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 4,
                        "text": "오늘만 50% 할인",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0.5,
                        "end_time_sec": 2.0,
                        "text": "위스퍼가 잘못 들은 문장",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        self.assertEqual(payload["full_spoken_transcript"], "")
        self.assertEqual(payload["full_on_screen_text"], ["오늘만 50% 할인"])
        self.assertEqual(payload["speech_confirmation_segments"][0]["text"], "위스퍼가 잘못 들은 문장")
        self.assertEqual(
            [(segment["type"], segment["text"]) for segment in payload["segments"]],
            [("ON_SCREEN_TEXT", "오늘만 50% 할인")],
        )

    def test_narration_llm_payload_adds_speech_segments_for_mixed_route(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 4,
                        "text": "형님 저 요새 무기력증인데",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0.14,
                        "end_time_sec": 7.7,
                        "text": "형님 저 요새 무기력증인데 어떻게 해야 할까요? 아 무정자증보다 낫잖아! 힘내 씨발!",
                        "confidence": "OBSERVED",
                    }
                ],
            },
            use_speech_payload_segments=True,
            pipeline_route="mixed_narration_subtitle",
        )

        self.assertEqual(payload["pipeline_route"], "mixed_narration_subtitle")
        self.assertEqual(
            payload["full_spoken_transcript"],
            "형님 저 요새 무기력증인데 어떻게 해야 할까요? 아 무정자증보다 낫잖아! 힘내 씨발!",
        )
        self.assertEqual(
            [(segment["type"], segment["text"]) for segment in payload["segments"]],
            [
                ("ON_SCREEN_TEXT", "형님 저 요새 무기력증인데"),
                (
                    "SPEECH",
                    "형님 저 요새 무기력증인데 어떻게 해야 할까요? 아 무정자증보다 낫잖아! 힘내 씨발!",
                ),
            ],
        )

    def test_narration_llm_payload_drops_subtitle_like_speech_without_fw_time_evidence(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 4,
                        "text": "화면에만 보이는 자막",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 8,
                        "end_time_sec": 10,
                        "text": "실제로 말한 문장",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 4,
                        "text": "화면에만 보이는 자막",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "SPEECH",
                        "start_time_sec": 8,
                        "end_time_sec": 10,
                        "text": "실제로 말한 문장",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_confirmation_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 8.1,
                        "end_time_sec": 9.8,
                        "text": "FW 단어는 신뢰하지 않지만 발화 시간은 신뢰",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            use_speech_payload_segments=True,
            pipeline_route="mixed_narration_subtitle",
        )

        self.assertEqual(payload["full_spoken_transcript"], "실제로 말한 문장")
        self.assertEqual(payload["full_on_screen_text"], ["화면에만 보이는 자막", "실제로 말한 문장"])
        self.assertEqual(
            [(segment["type"], segment["text"]) for segment in payload["segments"]],
            [
                ("ON_SCREEN_TEXT", "화면에만 보이는 자막"),
                ("SPEECH", "실제로 말한 문장"),
                ("ON_SCREEN_TEXT", "실제로 말한 문장"),
            ],
        )

    def test_subtitle_only_transcript_clears_stale_scene_spoken_transcript(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 2.0,
                            "scene_transcript": {
                                "spoken_transcript": "기존 분석이 만든 발화",
                                "on_screen_text": [],
                            },
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 2.0,
                            "end_time_sec": 4.0,
                            "narration_excerpt": "기존 발화 요약",
                            "scene_transcript": {
                                "spoken_transcript": "남으면 안 되는 발화",
                                "on_screen_text": ["기존 자막"],
                            },
                        },
                    ]
                }
            }
        }
        transcript = {
            "language": "ko",
            "full_spoken_transcript": "",
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0.0,
                    "end_time_sec": 1.5,
                    "text": "화면 자막만 있음",
                    "confidence": "OBSERVED",
                }
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(scenes[0]["scene_transcript"]["spoken_transcript"], "")
        self.assertEqual(scenes[1]["scene_transcript"]["spoken_transcript"], "")
        self.assertNotIn("narration_excerpt", scenes[1])

    def test_faster_whisper_does_not_drop_gemini_speech_when_words_disagree(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "전혀 다른 음성",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        self.assertEqual(payload["full_spoken_transcript"], "3초 만에 흡수되는 선크림")
        self.assertEqual(payload["full_on_screen_text"], ["3초 만에 흡수되는 선크림"])
        self.assertEqual(
            {(segment["type"], segment["text"]) for segment in payload["segments"]},
            {
                ("SPEECH", "3초 만에 흡수되는 선크림"),
                ("ON_SCREEN_TEXT", "3초 만에 흡수되는 선크림"),
            },
        )

    def test_faster_whisper_keeps_subtitle_matching_speech_when_confirmed(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0.1,
                        "end_time_sec": 2.8,
                        "text": "삼초만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        self.assertEqual(payload["full_spoken_transcript"], "3초 만에 흡수되는 선크림")
        self.assertEqual(payload["full_on_screen_text"], ["3초 만에 흡수되는 선크림"])
        self.assertEqual(
            {(segment["type"], segment["text"]) for segment in payload["segments"]},
            {
                ("SPEECH", "3초 만에 흡수되는 선크림"),
                ("ON_SCREEN_TEXT", "3초 만에 흡수되는 선크림"),
            },
        )

    def test_long_faster_whisper_segment_can_confirm_without_replacing_or_dropping_gemini_speech(self):
        payload = merge_speech_transcript_with_screen_text(
            screen_text_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 4,
                        "end_time_sec": 8,
                        "text": "감사제 오늘부터 시작",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 4,
                        "end_time_sec": 8,
                        "text": "감사제 오늘부터 시작",
                        "confidence": "OBSERVED",
                    },
                ],
            },
            speech_payload={
                "language": "ko",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 28,
                        "text": "유니클로 감사제 오늘부터 시작 이 두 가지만 알면 손해 안 봅니다",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        self.assertEqual(payload["full_spoken_transcript"], "감사제 오늘부터 시작")
        self.assertEqual(
            {(segment["type"], segment["text"]) for segment in payload["segments"]},
            {
                ("SPEECH", "감사제 오늘부터 시작"),
                ("ON_SCREEN_TEXT", "감사제 오늘부터 시작"),
            },
        )

    def test_speech_probe_routes_mixed_when_unit_count_reaches_threshold(self):
        runner = self._transcript_runner()
        source_path = Path(__file__)
        prepared_source = PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(source_path),
            mime_type="video/webm",
            local_path=source_path,
            duration_sec=4.0,
        )
        speech_payload = {
            "language": "ko",
            "script_source": "narration",
            "segments": [
                {
                    "type": "SPEECH",
                    "start_time_sec": 0.2,
                    "end_time_sec": 1.2,
                    "text": "안한게 뭐가 있지?",
                    "confidence": "OBSERVED",
                },
                {
                    "type": "SPEECH",
                    "start_time_sec": 1.4,
                    "end_time_sec": 2.1,
                    "text": "커플링",
                    "confidence": "OBSERVED",
                },
                {
                    "type": "SPEECH",
                    "start_time_sec": 2.5,
                    "end_time_sec": 3.7,
                    "text": "어 맞아 정답",
                    "confidence": "OBSERVED",
                },
            ],
        }

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_short_video_speech_transcription_max_seconds", 10.0), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_unit_threshold", 3), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
                 return_value=(normalize_benchmark_transcript_payload(speech_payload), {"status": "success"}),
             ) as transcribe:
            speech_result, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://example.com/reel",
                    platform_type="INSTAGRAM",
                ),
            )

        transcribe.assert_called_once_with(source_path)
        self.assertIsNotNone(speech_result)
        self.assertEqual(trace["status"], "success")
        self.assertEqual(trace["speech_unit_count"], 3)
        self.assertEqual(trace["faster_whisper_segment_count"], 3)
        self.assertEqual([segment["text"] for segment in trace["faster_whisper_segments"]], [
            "안한게 뭐가 있지?",
            "커플링",
            "어 맞아 정답",
        ])
        self.assertEqual(trace["speech_unit_threshold"], 3)
        self.assertEqual(trace["speech_tail_gap_sec"], 0.3)
        self.assertTrue(trace["speech_tail_reached"])
        self.assertEqual(trace["pipeline_route"], "mixed_narration_subtitle")

    def test_speech_probe_routes_mixed_when_dense_speech_ends_before_video_tail(self):
        runner = self._transcript_runner()
        source_path = Path(__file__)
        prepared_source = PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(source_path),
            mime_type="video/webm",
            local_path=source_path,
            duration_sec=21.173741,
        )
        speech_payload = {
            "language": "ko",
            "script_source": "narration",
            "segments": [
                {
                    "type": "SPEECH",
                    "start_time_sec": round(index * 0.37, 3),
                    "end_time_sec": round((index + 1) * 0.37, 3) if index < 38 else 14.46,
                    "text": f"발화 {index + 1}",
                    "confidence": "OBSERVED",
                }
                for index in range(39)
            ],
        }

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_short_video_speech_transcription_max_seconds", 20.0), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_unit_threshold", 7), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_min_units_per_10_sec", 6.0), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_min_end_ratio", 0.55), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_max_avg_sec_per_unit", 1.5), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
                 return_value=(normalize_benchmark_transcript_payload(speech_payload), {"status": "success"}),
             ):
            _, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://example.com/reel",
                    platform_type="INSTAGRAM",
                ),
            )

        self.assertEqual(trace["speech_unit_count"], 39)
        self.assertEqual(trace["speech_unit_threshold"], 7)
        self.assertEqual(trace["speech_tail_gap_sec"], 6.714)
        self.assertFalse(trace["speech_tail_reached"])
        self.assertAlmostEqual(trace["speech_units_per_10_sec"], 18.42, places=2)
        self.assertAlmostEqual(trace["speech_end_ratio"], 0.683, places=3)
        self.assertAlmostEqual(trace["speech_avg_sec_per_unit"], 0.371, places=3)
        self.assertEqual(trace["speech_route_reason"], "speech_signal_passed_density_end_ratio_and_avg_unit")
        self.assertEqual(trace["pipeline_route"], "mixed_narration_subtitle")

    def test_speech_probe_routes_subtitle_dominant_when_speech_cluster_is_too_early(self):
        runner = self._transcript_runner()
        source_path = Path(__file__)
        prepared_source = PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(source_path),
            mime_type="video/webm",
            local_path=source_path,
            duration_sec=30.0,
        )
        speech_payload = {
            "language": "ko",
            "script_source": "narration",
            "segments": [
                {
                    "type": "SPEECH",
                    "start_time_sec": index * 0.4,
                    "end_time_sec": (index + 1) * 0.4,
                    "text": f"초반 잡음 {index + 1}",
                    "confidence": "OBSERVED",
                }
                for index in range(12)
            ],
        }

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_unit_threshold", 7), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_min_units_per_10_sec", 3.0), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_min_end_ratio", 0.55), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_max_avg_sec_per_unit", 1.5), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
                 return_value=(normalize_benchmark_transcript_payload(speech_payload), {"status": "success"}),
             ):
            _, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://example.com/reel",
                    platform_type="INSTAGRAM",
                ),
            )

        self.assertEqual(trace["speech_unit_count"], 12)
        self.assertAlmostEqual(trace["speech_end_ratio"], 0.16, places=2)
        self.assertIn("end_ratio", trace["speech_route_reason"])
        self.assertEqual(trace["pipeline_route"], "subtitle_dominant")

    def test_speech_probe_is_skipped_when_source_exceeds_speech_probe_limit(self):
        runner = self._transcript_runner()
        prepared_source = PreparedBenchmarkSource(
            mode="local_file",
            file_uri="file:///tmp/source.mp4",
            mime_type="video/mp4",
            local_path=Path("/tmp/source.mp4"),
            duration_sec=180.1,
        )

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_max_duration_seconds", 180.0), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
             ) as transcribe:
            payload, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://example.com/reel",
                    platform_type="INSTAGRAM",
                ),
            )

        transcribe.assert_not_called()
        self.assertIsNone(payload)
        self.assertEqual(trace["status"], "skipped")
        self.assertEqual(
            trace["reason"],
            "source duration exceeds speech probe limit",
        )
        self.assertEqual(trace["pipeline_route"], "subtitle_dominant")

    def test_speech_probe_runs_for_long_video_within_speech_probe_limit(self):
        runner = self._transcript_runner()
        source_path = Path(__file__)
        prepared_source = PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(source_path),
            mime_type="video/webm",
            local_path=source_path,
            duration_sec=120.0,
        )
        speech_payload = {
            "language": "ko",
            "script_source": "narration",
            "segments": [
                {
                    "type": "SPEECH",
                    "start_time_sec": float(index),
                    "end_time_sec": float(index) + 0.5,
                    "text": f"발화 {index}",
                    "confidence": "OBSERVED",
                }
                for index in range(1, 8)
            ]
            + [
                {
                    "type": "SPEECH",
                    "start_time_sec": 118.0,
                    "end_time_sec": 119.0,
                    "text": "마지막 발화",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.is_faster_whisper_enabled", return_value=True), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_max_duration_seconds", 180.0), \
             patch("src.platform.benchmark.engines.gemini_transcript_extraction_runner.settings.benchmark_speech_probe_unit_threshold", 7), \
             patch(
                 "src.platform.benchmark.engines.gemini_transcript_extraction_runner.transcribe_benchmark_speech_with_faster_whisper",
                 return_value=(normalize_benchmark_transcript_payload(speech_payload), {"status": "success"}),
             ) as transcribe:
            _, trace = runner.probe_speech_with_faster_whisper(
                prepared_source=prepared_source,
                context=BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://example.com/reel",
                    platform_type="INSTAGRAM",
                ),
            )

        transcribe.assert_called_once_with(source_path)
        self.assertEqual(trace["speech_unit_count"], 8)
        self.assertEqual(trace["speech_tail_gap_sec"], 1.0)
        self.assertTrue(trace["speech_tail_reached"])
        self.assertEqual(trace["pipeline_route"], "subtitle_dominant")
        self.assertIn("units_per_10_sec", trace["speech_route_reason"])

    def test_compact_retry_prompt_includes_failure_hint_and_hard_limits(self):
        prompt = build_gemini_benchmark_transcript_compact_retry_prompt(
            start_time_sec=10.0,
            end_time_sec=20.0,
            failure_excerpt="finish_reason=MAX_TOKENS tail=하하하하하하하하하하하하하하",
        )

        self.assertIn("10.0초부터 20.0초까지", prompt)
        self.assertIn("이전 전사 추출 응답이 MAX_TOKENS로 잘려", prompt)
        self.assertIn("하하하하하하하하하하", prompt)
        self.assertIn("segment.text는 80자 이하", prompt)
        self.assertIn("full_spoken_transcript는 600자 이하", prompt)
        self.assertIn("full_on_screen_text는 최대 20개", prompt)
        self.assertIn("같은 한 글자가 10회 이상 반복", prompt)
        self.assertIn("긴 표, 숫자, 종목, 댓글, 목록", prompt)
        self.assertIn("JSON을 반드시 끝까지 닫습니다", prompt)

    def test_local_clip_prompt_uses_clip_relative_times(self):
        prompt = build_gemini_benchmark_transcript_chunk_prompt(
            start_time_sec=0.0,
            end_time_sec=20.0,
            local_clip=True,
            original_start_time_sec=48.0,
            original_end_time_sec=68.0,
        )

        self.assertIn("48.0초부터 68.0초까지를 실제로 잘라낸 clip", prompt)
        self.assertIn("clip 내부 0초 기준 상대 시간", prompt)
        self.assertIn("서버가 원본 시간으로 보정", prompt)
        self.assertIn("clip 밖에서 등장하는 발화/화면 텍스트는 추정하거나 포함하지 않습니다", prompt)

    def test_builds_local_clip_inputs_for_long_local_transcript_chunks(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_path = root / "source.mp4"
            source_path.write_bytes(b"fake video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(source_path),
                mime_type="video/mp4",
                local_path=source_path,
                cleanup_dir=root,
                duration_sec=56.0,
            )
            context = BenchmarkAnalysisEngineContext(
                project_id="project-a",
                benchmark_submission_id="submission-a",
                source_url="https://example.test/video",
            )
            commands = []

            def fake_run(command, **_kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"fake clip")
                return SimpleNamespace(returncode=0)

            with patch(
                "src.platform.benchmark.transcript_chunk_inputs.subprocess.run",
                side_effect=fake_run,
            ):
                chunk_input_plan = TranscriptChunkInputBuilder().build(
                    prepared_source=prepared_source,
                    fallback_video_input=GeminiVideoInputCandidate(
                        method="inline_data",
                        local_path=source_path,
                        mime_type="video/mp4",
                        fps=2.0,
                    ),
                    chunk_ranges=[(0.0, 20.0), (16.0, 36.0), (32.0, 56.0)],
                    duration_sec=56.0,
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                )

            chunk_inputs = chunk_input_plan.inputs
            clip_dir = chunk_input_plan.cleanup_dir
            self.assertIsNotNone(clip_dir)
            self.assertEqual(len(chunk_inputs), 3)
            self.assertTrue(all(chunk_input.clipped for chunk_input in chunk_inputs))
            self.assertEqual([chunk_input.video_input.method for chunk_input in chunk_inputs], ["inline_clip_data"] * 3)
            self.assertEqual([chunk_input.prompt_start_time_sec for chunk_input in chunk_inputs], [0.0, 0.0, 0.0])
            self.assertEqual([chunk_input.prompt_end_time_sec for chunk_input in chunk_inputs], [20.0, 20.0, 24.0])
            self.assertEqual([chunk_input.video_input.fps for chunk_input in chunk_inputs], [2.0, 2.0, 2.0])
            self.assertEqual([command[0] for command in commands], ["ffmpeg", "ffmpeg", "ffmpeg"])
            self.assertEqual([commands[0][commands[0].index("-ss") + 1], commands[1][commands[1].index("-ss") + 1]], ["0.000", "16.000"])
            self.assertTrue(all(chunk_input.video_input.local_path.exists() for chunk_input in chunk_inputs))

    def test_retry_clip_inputs_do_not_delete_parent_chunk_clips(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_path = root / "source.mp4"
            source_path.write_bytes(b"fake video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(source_path),
                mime_type="video/mp4",
                local_path=source_path,
                cleanup_dir=root,
                duration_sec=80.0,
            )

            def fake_run(command, **_kwargs):
                Path(command[-1]).write_bytes(b"fake clip")
                return SimpleNamespace(returncode=0)

            with patch(
                "src.platform.benchmark.transcript_chunk_inputs.subprocess.run",
                side_effect=fake_run,
            ):
                parent_plan = TranscriptChunkInputBuilder().build(
                    prepared_source=prepared_source,
                    fallback_video_input=GeminiVideoInputCandidate(
                        method="inline_data",
                        local_path=source_path,
                        mime_type="video/mp4",
                    ),
                    chunk_ranges=[(0.0, 20.0), (19.5, 39.5), (39.0, 59.0), (58.5, 78.5)],
                    duration_sec=80.0,
                    project_id="project-a",
                    benchmark_submission_id="submission-a",
                )
                fourth_parent_clip = parent_plan.inputs[3].video_input.local_path
                self.assertTrue(fourth_parent_clip.exists())

                retry_plan = TranscriptChunkInputBuilder().build(
                    prepared_source=prepared_source,
                    fallback_video_input=GeminiVideoInputCandidate(
                        method="inline_data",
                        local_path=source_path,
                        mime_type="video/mp4",
                    ),
                    chunk_ranges=[(39.0, 47.0), (47.0, 55.0), (55.0, 59.0)],
                    duration_sec=80.0,
                    project_id="project-a",
                    benchmark_submission_id="submission-a",
                    clip_dir_name="transcript_clips_retry_003",
                )

            self.assertTrue(fourth_parent_clip.exists())
            self.assertTrue(all(chunk_input.video_input.local_path.exists() for chunk_input in retry_plan.inputs))
            self.assertNotEqual(parent_plan.cleanup_dir, retry_plan.cleanup_dir)

    def test_subtitle_ocr_uses_chunked_ocr_prompt_for_long_video(self):
        class FakeRunner(GeminiBenchmarkTranscriptExtractionRunner):
            def __init__(self):
                super().__init__(
                    create_client=lambda: None,
                    close_client=lambda _client: None,
                    parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
                    emit_progress=lambda *_args, **_kwargs: None,
                    analysis_response_error_type=GeminiDirectAnalysisResponseError,
                )
                self.prompts = []

            def _generate_transcript_extraction_response(self, **kwargs):
                self.prompts.append(kwargs["prompt_text"])
                index = len(self.prompts)
                return SimpleNamespace(
                    parsed={
                        "version": "benchmark_transcript.v2",
                        "language": "ko",
                        "full_spoken_transcript": "",
                        "full_on_screen_text": [f"자막 {index}"],
                        "script_source": "subtitle",
                        "script_source_confidence": "high",
                        "script_source_reason": "OCR chunk",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": float(index),
                                "end_time_sec": float(index) + 0.5,
                                "type": "ON_SCREEN_TEXT",
                                "text": f"자막 {index}",
                                "confidence": "OBSERVED",
                                "notes": "",
                                "subtitle_role": "speech_caption",
                                "is_overlay": False,
                                "overlay_type": "none",
                            }
                        ],
                    },
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

        runner = FakeRunner()
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
        )

        with (
            patch.object(settings, "benchmark_transcript_extraction_chunk_seconds", 20.0),
            patch.object(settings, "benchmark_transcript_extraction_chunk_overlap_seconds", 0.5),
            patch(
                "src.platform.benchmark.engines.gemini_transcript_extraction_runner.emit_gemini_observability_event_sync"
            ),
        ):
            payload, trace = runner.extract_subtitle_ocr_with_timeout(
                model_name="gemini-test",
                video_part=object(),
                context=context,
                video_input=GeminiVideoInputCandidate(method="direct_url", file_uri="https://example.test/video.mp4"),
                duration_sec=45.0,
            )

        self.assertTrue(trace["chunked"])
        self.assertEqual(len(runner.prompts), 3)
        self.assertEqual(trace["chunks"][0]["raw_payload"]["segments"][0]["text"], "자막 1")
        self.assertTrue(all("muted video 화면 텍스트 OCR 엔진" in prompt for prompt in runner.prompts))
        self.assertTrue(all("segment type은 항상 ON_SCREEN_TEXT" in prompt for prompt in runner.prompts))
        self.assertFalse(any("실제 사람이 말한 발화/나레이션" in prompt for prompt in runner.prompts))
        self.assertEqual(payload["full_spoken_transcript"], "")

    def test_narration_uses_chunked_narration_prompt_for_long_video(self):
        class FakeRunner(GeminiBenchmarkTranscriptExtractionRunner):
            def __init__(self):
                super().__init__(
                    create_client=lambda: None,
                    close_client=lambda _client: None,
                    parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
                    emit_progress=lambda *_args, **_kwargs: None,
                    analysis_response_error_type=GeminiDirectAnalysisResponseError,
                )
                self.prompts = []

            def _generate_transcript_extraction_response(self, **kwargs):
                self.prompts.append(kwargs["prompt_text"])
                index = len(self.prompts)
                return SimpleNamespace(
                    parsed={
                        "version": "benchmark_transcript.v2",
                        "language": "ko",
                        "full_spoken_transcript": f"발화 {index}",
                        "full_on_screen_text": [],
                        "script_source": "narration",
                        "script_source_confidence": "high",
                        "script_source_reason": "narration chunk",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": float(index),
                                "end_time_sec": float(index) + 0.5,
                                "type": "SPEECH",
                                "text": f"발화 {index}",
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

        runner = FakeRunner()
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
        )

        with (
            patch.object(settings, "benchmark_transcript_extraction_chunk_seconds", 20.0),
            patch.object(settings, "benchmark_transcript_extraction_chunk_overlap_seconds", 0.5),
            patch(
                "src.platform.benchmark.engines.gemini_transcript_extraction_runner.emit_gemini_observability_event_sync"
            ),
        ):
            payload, trace = runner.extract_narration_with_timeout(
                model_name="gemini-test",
                video_part=object(),
                context=context,
                video_input=GeminiVideoInputCandidate(method="direct_url", file_uri="https://example.test/video.mp4"),
                speech_payload={"segments": []},
                speech_trace={"speech_unit_count": 10},
                duration_sec=45.0,
            )

        self.assertTrue(trace["chunked"])
        self.assertEqual(len(runner.prompts), 3)
        self.assertTrue(all("나레이션 추출 엔진" in prompt for prompt in runner.prompts))
        self.assertTrue(all("segment type은 항상 SPEECH" in prompt for prompt in runner.prompts))
        self.assertFalse(any("full_on_screen_text: segments의 text" in prompt for prompt in runner.prompts))
        self.assertEqual(payload["full_on_screen_text"], [])

    def test_local_clip_inputs_start_at_configured_duration_threshold(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_path = root / "source.mp4"
            source_path.write_bytes(b"fake video")
            fallback_video_input = GeminiVideoInputCandidate(
                method="inline_data",
                local_path=source_path,
                mime_type="video/mp4",
            )
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(source_path),
                mime_type="video/mp4",
                local_path=source_path,
                cleanup_dir=root,
                duration_sec=40.0,
            )
            commands = []

            def fake_run(command, **_kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"fake clip")
                return SimpleNamespace(returncode=0)

            with patch(
                "src.platform.benchmark.transcript_chunk_inputs.settings.benchmark_transcript_extraction_clip_min_duration_seconds",
                40.0,
            ):
                short_input_plan = TranscriptChunkInputBuilder().build(
                    prepared_source=prepared_source,
                    fallback_video_input=fallback_video_input,
                    chunk_ranges=[(0.0, 20.0)],
                    duration_sec=39.9,
                    project_id="project-a",
                    benchmark_submission_id="submission-a",
                )
                with patch(
                    "src.platform.benchmark.transcript_chunk_inputs.subprocess.run",
                    side_effect=fake_run,
                ):
                    threshold_input_plan = TranscriptChunkInputBuilder().build(
                        prepared_source=prepared_source,
                        fallback_video_input=fallback_video_input,
                        chunk_ranges=[(0.0, 20.0), (16.0, 40.0)],
                        duration_sec=40.0,
                        project_id="project-a",
                        benchmark_submission_id="submission-a",
                    )

            self.assertFalse(short_input_plan.inputs[0].clipped)
            self.assertIsNone(short_input_plan.cleanup_dir)
            self.assertTrue(all(chunk_input.clipped for chunk_input in threshold_input_plan.inputs))
            self.assertEqual(
                [chunk_input.video_input.method for chunk_input in threshold_input_plan.inputs],
                ["inline_clip_data", "inline_clip_data"],
            )
            self.assertEqual([command[0] for command in commands], ["ffmpeg", "ffmpeg"])

    def test_compact_retry_is_only_eligible_for_max_tokens_parse_failures(self):
        self.assertTrue(
            _is_transcript_compact_retry_eligible(
                GeminiDirectAnalysisResponseError(
                    "Gemini direct benchmark analysis was truncated before valid JSON: finish_reason=MAX_TOKENS"
                )
            )
        )
        self.assertFalse(
            _is_transcript_compact_retry_eligible(
                GeminiDirectAnalysisResponseError(
                    "Gemini direct benchmark analysis returned malformed JSON: finish_reason=STOP"
                )
            )
        )
        self.assertFalse(_is_transcript_compact_retry_eligible(RuntimeError("finish_reason=MAX_TOKENS")))

    def test_compact_retry_emits_progress_and_returns_chunk_payload(self):
        class FakeRunner(GeminiBenchmarkTranscriptExtractionRunner):
            def __init__(self):
                super().__init__(
                    create_client=lambda: None,
                    close_client=lambda _client: None,
                    parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
                    emit_progress=self._emit_progress,
                    analysis_response_error_type=GeminiDirectAnalysisResponseError,
                )
                self.prompts = []
                self.progress_events = []

            def _generate_transcript_extraction_response(self, **kwargs):
                self.prompts.append(kwargs["prompt_text"])
                return SimpleNamespace(
                    parsed={
                        "version": "benchmark_transcript.v2",
                        "language": "ko",
                        "full_spoken_transcript": "압축된 발화",
                        "full_on_screen_text": [],
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 10.0,
                                "end_time_sec": 12.0,
                                "type": "SPEECH",
                                "text": "압축된 발화",
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

            def _emit_progress(self, context, *, stage, stage_label, stage_index, percent, metadata=None):
                self.progress_events.append(
                    {
                        "stage": stage,
                        "stage_label": stage_label,
                        "stage_index": stage_index,
                        "percent": percent,
                        "metadata": metadata or {},
                    }
                )

        runner = FakeRunner()
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
        )

        with patch(
            "src.platform.benchmark.engines.gemini_transcript_extraction_runner.emit_gemini_observability_event_sync"
        ):
            result = runner._try_compact_transcript_chunk_retry(
                model_name="gemini-test",
                video_part=object(),
                context=context,
                video_input=SimpleNamespace(method="inline_video"),
                chunk_index=2,
                chunk_start=10.0,
                chunk_end=20.0,
                timeout_seconds=1.0,
                failure_exc=GeminiDirectAnalysisResponseError(
                    "finish_reason=MAX_TOKENS tail=하하하하하하하하하하하하"
                ),
                compact_prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_compact_retry_prompt(
                    speech_payload=None,
                    speech_trace=None,
                    **kwargs,
                ),
                response_schema=GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["chunk"]["chunk_index"], 2)
        self.assertEqual(result["chunk"]["retry_mode"], "compact")
        self.assertEqual(result["trace"]["retry_mode"], "compact")
        self.assertEqual(result["trace"]["status"], "success")
        self.assertEqual(runner.progress_events[0]["stage"], "transcript_compact_retry")
        self.assertEqual(runner.progress_events[0]["percent"], 74)
        self.assertEqual(
            runner.progress_events[0]["stage_label"],
            "반복되는 자막과 대사를 정리해 더 정확한 분석을 준비하고 있습니다.",
        )
        self.assertIn("추가 재시도 지시", runner.prompts[0])
        self.assertIn("화면 텍스트 OCR은 이 호출의 책임이 아닙니다", runner.prompts[0])
        self.assertIn("하하하하하하하하하하", runner.prompts[0])

    def test_subrange_retry_splits_max_token_failed_chunk_and_preserves_order_keys(self):
        class FakeRunner(GeminiBenchmarkTranscriptExtractionRunner):
            def __init__(self):
                super().__init__(
                    create_client=lambda: None,
                    close_client=lambda _client: None,
                    parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
                    emit_progress=self._emit_progress,
                    analysis_response_error_type=GeminiDirectAnalysisResponseError,
                )
                self.call_count = 0
                self.progress_events = []

            def _generate_transcript_extraction_response(self, **_kwargs):
                self.call_count += 1
                if self.call_count == 1:
                    start, end, text = 10.0, 12.0, "첫 번째 합성 발화"
                else:
                    start, end, text = 18.0, 20.0, "두 번째 합성 발화"
                return SimpleNamespace(
                    parsed={
                        "version": "benchmark_transcript.v2",
                        "language": "ko",
                        "full_spoken_transcript": text,
                        "full_on_screen_text": [],
                        "script_source": "narration",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": start,
                                "end_time_sec": end,
                                "type": "SPEECH",
                                "text": text,
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

            def _emit_progress(self, context, *, stage, stage_label, stage_index, percent, metadata=None):
                self.progress_events.append(
                    {
                        "stage": stage,
                        "stage_label": stage_label,
                        "stage_index": stage_index,
                        "percent": percent,
                        "metadata": metadata or {},
                    }
                )

        runner = FakeRunner()
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
        )

        with (
            patch.object(settings, "benchmark_transcript_extraction_subrange_retry_seconds", 8.0),
            patch(
                "src.platform.benchmark.engines.gemini_transcript_extraction_runner.emit_gemini_observability_event_sync"
            ),
        ):
            result = runner._try_subrange_transcript_chunk_retry(
                model_name="gemini-test",
                chunk_builder=TranscriptChunkInputBuilder(),
                prepared_source=None,
                context=context,
                fallback_video_input=GeminiVideoInputCandidate(
                    method="direct_url",
                    file_uri="https://example.test/video.mp4",
                    mime_type="video/mp4",
                ),
                chunk_index=2,
                chunk_count=2,
                chunk_start=10.0,
                chunk_end=25.0,
                duration_sec=30.0,
                timeout_seconds=1.0,
                failure_exc=GeminiDirectAnalysisResponseError("finish_reason=MAX_TOKENS"),
                prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_chunk_prompt(
                    speech_payload=None,
                    speech_trace=None,
                    **kwargs,
                ),
                compact_prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_compact_retry_prompt(
                    speech_payload=None,
                    speech_trace=None,
                    **kwargs,
                ),
                response_schema=GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
            )

        self.assertIsNotNone(result)
        self.assertEqual(runner.call_count, 2)
        self.assertEqual(len(result["chunks"]), 2)
        self.assertEqual([chunk["subchunk_index"] for chunk in result["chunks"]], [1, 2])
        self.assertEqual([chunk["start_time_sec"] for chunk in result["chunks"]], [10.0, 18.0])
        self.assertEqual([chunk["end_time_sec"] for chunk in result["chunks"]], [18.0, 25.0])
        self.assertEqual(result["failed_chunks"], [])
        self.assertEqual(result["traces"][0]["retry_mode"], "subrange")
        self.assertEqual(result["traces"][0]["parent_chunk_index"], 2)
        self.assertEqual(result["traces"][0]["retry_depth"], 1)
        self.assertEqual([event["stage"] for event in runner.progress_events], ["transcript_subrange_retry"] * 2)
        self.assertEqual([event["metadata"]["subchunk_index"] for event in runner.progress_events], [1, 2])
        self.assertEqual([event["percent"] for event in runner.progress_events], [42, 43])

    def test_max_token_chunk_failure_skips_full_chunk_retry_and_uses_subranges(self):
        class FakeRunner(GeminiBenchmarkTranscriptExtractionRunner):
            def __init__(self):
                super().__init__(
                    create_client=lambda: None,
                    close_client=lambda _client: None,
                    parse_response_payload=GeminiDirectBenchmarkAnalysisEngine._parse_response_payload,
                    emit_progress=self._emit_progress,
                    analysis_response_error_type=GeminiDirectAnalysisResponseError,
                )
                self.call_count = 0
                self.progress_events = []

            def _generate_transcript_extraction_response(self, **kwargs):
                self.call_count += 1
                if self.call_count == 1:
                    raise GeminiDirectAnalysisResponseError("finish_reason=MAX_TOKENS tail=하하하하하하")
                if self.call_count == 2:
                    start, end, text = 0.0, 4.0, "첫 번째 부분 발화"
                else:
                    start, end, text = 8.0, 12.0, "두 번째 부분 발화"
                return SimpleNamespace(
                    parsed={
                        "version": "benchmark_transcript.v2",
                        "language": "ko",
                        "full_spoken_transcript": text,
                        "full_on_screen_text": [],
                        "script_source": "narration",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": start,
                                "end_time_sec": end,
                                "type": "SPEECH",
                                "text": text,
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                    text='{"segments":[]}',
                    candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
                    usage_metadata=None,
                )

            def _emit_progress(self, context, *, stage, stage_label, stage_index, percent, metadata=None):
                self.progress_events.append(
                    {
                        "stage": stage,
                        "stage_label": stage_label,
                        "stage_index": stage_index,
                        "percent": percent,
                        "metadata": metadata or {},
                    }
                )

        runner = FakeRunner()
        context = BenchmarkAnalysisEngineContext(
            project_id="project-a",
            benchmark_submission_id="submission-a",
            source_url="https://example.test/video",
        )

        with (
            patch.object(settings, "benchmark_transcript_extraction_subrange_retry_seconds", 8.0),
            patch.object(settings, "benchmark_transcript_extraction_chunk_retry_max_attempts", 2),
            patch(
                "src.platform.benchmark.engines.gemini_transcript_extraction_runner.emit_gemini_observability_event_sync"
            ),
        ):
            payload, trace = runner._extract_chunked_transcript(
                model_name="gemini-test",
                context=context,
                video_input=GeminiVideoInputCandidate(
                    method="direct_url",
                    file_uri="https://example.test/video.mp4",
                    mime_type="video/mp4",
                ),
                prepared_source=None,
                chunk_builder=TranscriptChunkInputBuilder(),
                started_at=time.perf_counter(),
                timeout_seconds=1.0,
                duration_sec=16.0,
                chunk_ranges=[(0.0, 16.0)],
                prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_chunk_prompt(
                    speech_payload=None,
                    speech_trace=None,
                    **kwargs,
                ),
                compact_prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_compact_retry_prompt(
                    speech_payload=None,
                    speech_trace=None,
                    **kwargs,
                ),
                response_schema=GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
            )

        self.assertIsNotNone(payload)
        self.assertEqual(trace["status"], "success")
        self.assertEqual(runner.call_count, 3)
        self.assertEqual([chunk["retry_mode"] for chunk in trace["chunks"][1:]], ["subrange", "subrange"])
        self.assertEqual(
            [
                chunk.get("attempt")
                for chunk in trace["chunks"]
                if chunk.get("chunk_index") == 1 and "retry_mode" not in chunk
            ],
            [1],
        )
        self.assertEqual(
            [event["stage"] for event in runner.progress_events],
            ["transcript_chunk_extraction", "transcript_subrange_retry", "transcript_subrange_retry"],
        )

    def test_normalizes_transcript_segments_and_full_text(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "language": "ko",
                "segments": [
                    {
                        "index": 2,
                        "start_time_sec": 2.0,
                        "end_time_sec": 4.0,
                        "type": "speech",
                        "text": "전자레인지에 1분 돌려주고",
                        "confidence": "observed",
                        "notes": "",
                    },
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.0,
                        "type": "speech",
                        "text": "먼저 소스를 넣고",
                        "confidence": "partial",
                        "notes": "",
                    },
                    {
                        "index": 3,
                        "start_time_sec": 2.0,
                        "end_time_sec": 4.0,
                        "type": "on_screen_text",
                        "text": "전자레인지 1분",
                        "confidence": "observed",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(payload["version"], "benchmark_transcript.v2")
        self.assertEqual(
            payload["full_spoken_transcript"],
            "먼저 소스를 넣고 전자레인지에 1분 돌려주고",
        )
        self.assertEqual(payload["full_on_screen_text"], ["전자레인지 1분"])
        self.assertEqual([segment["index"] for segment in payload["segments"]], [1, 2, 3])
        self.assertEqual(payload["segments"][0]["confidence"], "PARTIAL")
        self.assertFalse(payload["repetition_guard"]["collapsed"])

    def test_collapses_repeated_phrase_inside_transcript_segment(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "full_spoken_transcript": "2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고",
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 4.0,
                        "type": "SPEECH",
                        "text": "2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(
            payload["segments"][0]["text"],
            "2분 뒤에 가고 2분 뒤에 가고 ...",
        )
        self.assertEqual(payload["segments"][0]["confidence"], "PARTIAL")
        self.assertIn("반복 발화로 축약", payload["segments"][0]["notes"])
        self.assertEqual(payload["full_spoken_transcript"], payload["segments"][0]["text"])
        self.assertTrue(payload["repetition_guard"]["collapsed"])
        self.assertNotIn("[반복]", payload["full_spoken_transcript"])
        self.assertNotIn("[중복]", payload["full_spoken_transcript"])

    def test_uses_meaningful_speech_as_legacy_script_without_source_diagnostics(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "이 크림은 바르고 나면 피부결이 바로 정돈돼요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "피부결 정돈 크림",
                        "confidence": "OBSERVED",
                    },
                ]
            }
        )

        self.assertEqual(payload["script"], "이 크림은 바르고 나면 피부결이 바로 정돈돼요")
        self.assertNotIn("script_source", payload)
        self.assertNotIn("script_source_reason", payload)

    def test_uses_subtitle_when_audio_is_only_reaction_or_noise(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "와 하하하",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ]
            }
        )

        self.assertEqual(payload["script"], "3초 만에 흡수되는 선크림")
        self.assertNotIn("script_source", payload)
        self.assertNotIn("script_source_reason", payload)
        self.assertEqual(payload["full_spoken_transcript"], "와 하하하")

    def test_merges_adjacent_prefix_speech_fragment_into_full_sentence(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "index": 1,
                        "type": "SPEECH",
                        "start_time_sec": 4,
                        "end_time_sec": 6,
                        "text": "요즘 좋은 AI들이 너무나도 많이",
                        "confidence": "PARTIAL",
                        "notes": "",
                    },
                    {
                        "index": 2,
                        "type": "SPEECH",
                        "start_time_sec": 6,
                        "end_time_sec": 12,
                        "text": "요즘 좋은 AI들이 너무나도 많이 생겨났어요. 그래서 저는 문득 궁금해졌습니다.",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(len(payload["segments"]), 1)
        self.assertEqual(payload["segments"][0]["start_time_sec"], 4.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 12.0)
        self.assertEqual(
            payload["segments"][0]["text"],
            "요즘 좋은 AI들이 너무나도 많이 생겨났어요. 그래서 저는 문득 궁금해졌습니다.",
        )
        self.assertEqual(
            payload["full_spoken_transcript"],
            "요즘 좋은 AI들이 너무나도 많이 생겨났어요. 그래서 저는 문득 궁금해졌습니다.",
        )

    def test_merges_adjacent_suffix_prefix_overlap_without_repeating_sentence(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "index": 1,
                        "type": "SPEECH",
                        "start_time_sec": 64,
                        "end_time_sec": 69,
                        "text": (
                            "근데 사려고 보니까 로켓랩 두 배 ETF가 있더라고요. "
                            "세 배는 계좌가 삭제될 것 같아서 두 배로 1000만 원 들어가 보도록 하겠습니다. "
                            "아 이거는 잠시."
                        ),
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 2,
                        "type": "SPEECH",
                        "start_time_sec": 69,
                        "end_time_sec": 76,
                        "text": (
                            "세 배는 계좌가 삭제될 것 같아서 두 배로 천만 원 들어가 보도록 하겠습니다. "
                            "과연 AI는 저를 부자로 만들어 줄까요?"
                        ),
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(len(payload["segments"]), 1)
        self.assertEqual(
            payload["segments"][0]["text"],
            (
                "근데 사려고 보니까 로켓랩 두 배 ETF가 있더라고요. "
                "세 배는 계좌가 삭제될 것 같아서 두 배로 1000만 원 들어가 보도록 하겠습니다. "
                "아 이거는 잠시. 과연 AI는 저를 부자로 만들어 줄까요?"
            ),
        )
        self.assertEqual(payload["full_spoken_transcript"].count("계좌가 삭제될 것 같아서"), 1)

    def test_merges_repeated_previous_sentence_when_next_has_reaction_prefix(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "index": 1,
                        "type": "SPEECH",
                        "start_time_sec": 66,
                        "end_time_sec": 72,
                        "text": "세 배는 계좌가 삭제될 것 같아서 두 배로 1000만 원 들어가 보도록 하겠습니다.",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 2,
                        "type": "SPEECH",
                        "start_time_sec": 72,
                        "end_time_sec": 78,
                        "text": "아 이거는 못 참지. 세 배는 계좌가 삭제될 것 같아서 두 배로 천만 원 들어가 보도록 하겠습니다.",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(len(payload["segments"]), 1)
        self.assertEqual(payload["segments"][0]["start_time_sec"], 66.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 78.0)
        self.assertEqual(
            payload["segments"][0]["text"],
            "아 이거는 못 참지. 세 배는 계좌가 삭제될 것 같아서 두 배로 천만 원 들어가 보도록 하겠습니다.",
        )
        self.assertEqual(payload["full_spoken_transcript"].count("계좌가 삭제될 것 같아서"), 1)

    def test_removes_repeated_sentence_inside_single_segment(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "index": 1,
                        "type": "SPEECH",
                        "start_time_sec": 58,
                        "end_time_sec": 66,
                        "text": (
                            "근데 사려고 보니까 로켓랩 두 배 ETF가 있더라고요. "
                            "아 이거는 못 참지. "
                            "근데 사려고 보니까 로켓랩 두 배 ETF가 있더라고요."
                        ),
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(
            payload["segments"][0]["text"],
            "근데 사려고 보니까 로켓랩 두 배 ETF가 있더라고요. 아 이거는 못 참지.",
        )
        self.assertEqual(payload["full_spoken_transcript"].count("로켓랩 두 배 ETF가 있더라고요"), 1)

    def test_scene_display_script_uses_speech_even_when_global_source_is_subtitle(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "reaction",
                            "start_time_sec": 0,
                            "end_time_sec": 1,
                            "visual_summary": "짧은 리액션 장면",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "copy",
                            "start_time_sec": 1,
                            "end_time_sec": 3,
                            "visual_summary": "화면 자막으로 핵심을 전달하는 장면",
                        },
                    ]
                }
            },
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "와 하하하",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(scenes[0]["spoken_transcript"], "와 하하하")
        self.assertEqual(scenes[0]["script"], "와 하하하")
        self.assertEqual(scenes[0]["display_script"], "")
        self.assertNotIn("script_source", scenes[0])
        self.assertNotIn("display_script_source", scenes[0])
        self.assertEqual(scenes[1]["script"], "3초 만에 흡수되는 선크림")

    def test_collapses_character_repetition_without_marker(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "full_spoken_transcript": "하하하하하하하하하하",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "하하하하하하하하하하",
                        "confidence": "OBSERVED",
                    }
                ],
            }
        )

        self.assertEqual(payload["full_spoken_transcript"], "하하하하하...")
        self.assertNotIn("[반복]", payload["full_spoken_transcript"])
        self.assertNotIn("[중복]", payload["full_spoken_transcript"])

    def test_merges_adjacent_duplicate_transcript_segments(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "type": "SPEECH",
                        "text": "지금 바로 저장하세요",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 2,
                        "start_time_sec": 1.2,
                        "end_time_sec": 2.1,
                        "type": "SPEECH",
                        "text": "지금 바로 저장하세요",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 3,
                        "start_time_sec": 3.0,
                        "end_time_sec": 4.0,
                        "type": "SPEECH",
                        "text": "다음 장면으로 넘어갑니다",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["segments"][0]["start_time_sec"], 0.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 2.1)
        self.assertIn("반복 segment 병합", payload["segments"][0]["notes"])
        self.assertEqual(
            payload["full_spoken_transcript"],
            "지금 바로 저장하세요 다음 장면으로 넘어갑니다",
        )

    def test_applies_transcript_segments_to_existing_analysis_scenes(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 5.0,
                            "narration_excerpt": "짧은 기존 발화",
                            "scene_transcript": {
                                "spoken_transcript": "짧은 기존 발화",
                                "on_screen_text": ["기존 자막"],
                                "display_script": "짧은 기존 발화",
                                "transcript_availability": "PRESENT",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 5.0,
                            "end_time_sec": 12.0,
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 2.0,
                    "type": "SPEECH",
                    "text": "불닭볶음면 가장 맛있게 먹는 두 가지 방법",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
                {
                    "index": 2,
                    "start_time_sec": 2.0,
                    "end_time_sec": 4.5,
                    "type": "SPEECH",
                    "text": "첫 번째는 소스를 먼저 넣는 거예요",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
                {
                    "index": 3,
                    "start_time_sec": 6.0,
                    "end_time_sec": 8.0,
                    "type": "ON_SCREEN_TEXT",
                    "text": "전자레인지 1분",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
            ],
            "speech_confirmation_segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.1,
                    "end_time_sec": 1.8,
                    "type": "SPEECH",
                    "text": "불닭볶음면 가장 맛있게 먹는 두 가지 방법",
                    "confidence": "OBSERVED",
                    "notes": "faster-whisper",
                },
                {
                    "index": 2,
                    "start_time_sec": 6.1,
                    "end_time_sec": 7.4,
                    "type": "SPEECH",
                    "text": "전자레인지 일분",
                    "confidence": "OBSERVED",
                    "notes": "faster-whisper",
                },
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(
            scenes[0]["scene_transcript"]["spoken_transcript"],
            "불닭볶음면 가장 맛있게 먹는 두 가지 방법 첫 번째는 소스를 먼저 넣는 거예요",
        )
        self.assertEqual(
            scenes[0]["scene_transcript"]["display_script"],
            "",
        )
        self.assertEqual(scenes[0]["narration_excerpt"], scenes[0]["scene_transcript"]["spoken_transcript"])
        self.assertEqual(scenes[1]["scene_transcript"]["spoken_transcript"], "")
        self.assertEqual(scenes[1]["scene_transcript"]["on_screen_text"], ["전자레인지 1분"])
        self.assertEqual(scenes[1]["scene_transcript"]["display_script"], "전자레인지 1분")
        self.assertNotIn("display_script_source", scenes[1]["scene_transcript"])
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(result["benchmark_scene_transcripts"]["source"], "gemini_transcript_extraction")
        self.assertEqual(len(api_scenes), 2)
        self.assertEqual(api_scenes[0]["spoken_transcript"], scenes[0]["scene_transcript"]["spoken_transcript"])
        self.assertEqual(api_scenes[0]["speech_recognition_transcript"], "불닭볶음면 가장 맛있게 먹는 두 가지 방법")
        self.assertEqual(
            api_scenes[0]["speech_recognition_evidence"],
            [
                {
                    "start_time_sec": 0.1,
                    "end_time_sec": 1.8,
                    "text": "불닭볶음면 가장 맛있게 먹는 두 가지 방법",
                    "scope": "scene_local",
                    "wording_trusted": False,
                }
            ],
        )
        self.assertEqual(api_scenes[1]["on_screen_text"], ["전자레인지 1분"])
        self.assertEqual(api_scenes[1]["display_script"], "전자레인지 1분")
        self.assertEqual(api_scenes[1]["speech_recognition_transcript"], "전자레인지 일분")
        self.assertEqual(api_scenes[1]["speech_recognition_evidence"][0]["scope"], "scene_local")
        self.assertNotIn("display_script_source", api_scenes[1])

    def test_scene_speech_recognition_keeps_video_wide_faster_whisper_in_api_json(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 4.0,
                            "scene_transcript": {},
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 4.0,
                            "end_time_sec": 14.0,
                            "scene_transcript": {},
                        },
                    ],
                },
            },
        }
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 2.0,
                    "type": "SPEECH",
                    "text": "이 두 가지만 알면 손해 안 봅니다",
                    "confidence": "OBSERVED",
                    "notes": "",
                }
            ],
            "speech_confirmation_segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 28.0,
                    "type": "SPEECH",
                    "text": "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다 최종 할인 품목은 본문에 다 적어놨어요",
                    "confidence": "OBSERVED",
                    "notes": "faster-whisper",
                }
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]

        self.assertEqual(api_scenes[0]["spoken_transcript"], "이 두 가지만 알면 손해 안 봅니다")
        self.assertEqual(
            api_scenes[0]["speech_recognition_transcript"],
            "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다 최종 할인 품목은 본문에 다 적어놨어요",
        )
        self.assertEqual(api_scenes[0]["speech_recognition_evidence"][0]["start_time_sec"], 0.0)
        self.assertEqual(api_scenes[0]["speech_recognition_evidence"][0]["end_time_sec"], 28.0)
        self.assertEqual(api_scenes[0]["speech_recognition_evidence"][0]["scope"], "video_wide")
        self.assertEqual(
            api_scenes[1]["speech_recognition_transcript"],
            "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다 최종 할인 품목은 본문에 다 적어놨어요",
        )
        self.assertEqual(api_scenes[1]["speech_recognition_evidence"][0]["scope"], "video_wide")

    def test_scene_display_script_prefers_narration_without_deduping_visible_text(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "structure": {
                        "scenes": [
                            {
                                "scene_number": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 5.0,
                                "scene_transcript": {
                                    "spoken_transcript": "",
                                    "on_screen_text": [],
                                    "display_script": "",
                                    "transcript_availability": "NO_SPEECH_OR_TEXT",
                                    "confidence": "UNAVAILABLE",
                                    "notes": "",
                                },
                            }
                        ]
                    }
                }
            },
            {
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.0,
                        "type": "SPEECH",
                        "text": "지금 저장하세요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "index": 2,
                        "start_time_sec": 0.5,
                        "end_time_sec": 2.5,
                        "type": "ON_SCREEN_TEXT",
                        "text": "지금 저장하세요",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scene_transcript = result["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "지금 저장하세요")
        self.assertEqual(scene_transcript["on_screen_text"], ["지금 저장하세요"])
        self.assertEqual(scene_transcript["display_script"], "지금 저장하세요")
        self.assertNotIn("display_script_source", scene_transcript)

        api_scene = result["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(api_scene["spoken_transcript"], "지금 저장하세요")
        self.assertEqual(api_scene["on_screen_text"], ["지금 저장하세요"])
        self.assertEqual(api_scene["display_script"], "지금 저장하세요")
        self.assertNotIn("display_script_source", api_scene)

    def test_scene_display_script_uses_subtitle_text_without_mixed_source_diagnostics(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "structure": {
                        "scenes": [
                            {
                                "scene_number": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 5.0,
                                "scene_transcript": {
                                    "spoken_transcript": "",
                                    "on_screen_text": [],
                                    "display_script": "",
                                    "transcript_availability": "NO_SPEECH_OR_TEXT",
                                    "confidence": "UNAVAILABLE",
                                    "notes": "",
                                },
                            }
                        ]
                    }
                }
            },
            {
                "script_source": "mixed",
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.0,
                        "type": "SPEECH",
                        "text": "오늘부터 시작합니다",
                        "confidence": "OBSERVED",
                    },
                    {
                        "index": 2,
                        "start_time_sec": 2.0,
                        "end_time_sec": 4.0,
                        "type": "ON_SCREEN_TEXT",
                        "text": "오늘만 할인",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scene_transcript = result["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "오늘부터 시작합니다")
        self.assertEqual(scene_transcript["display_script"], "오늘만 할인")
        self.assertNotIn("display_script_source", scene_transcript)

        api_scene = result["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(api_scene["spoken_transcript"], "오늘부터 시작합니다")
        self.assertEqual(api_scene["display_script"], "오늘만 할인")
        self.assertNotIn("display_script_source", api_scene)

    def test_scene_display_script_marks_none_when_scene_has_no_assigned_text(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "structure": {
                        "scenes": [
                            {
                                "scene_number": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 2.0,
                                "scene_transcript": {
                                    "spoken_transcript": "",
                                    "on_screen_text": [],
                                    "display_script": "",
                                    "transcript_availability": "NO_SPEECH_OR_TEXT",
                                    "confidence": "UNAVAILABLE",
                                    "notes": "",
                                },
                            },
                            {
                                "scene_number": 2,
                                "start_time_sec": 2.0,
                                "end_time_sec": 5.0,
                                "scene_transcript": {
                                    "spoken_transcript": "",
                                    "on_screen_text": [],
                                    "display_script": "",
                                    "transcript_availability": "NO_SPEECH_OR_TEXT",
                                    "confidence": "UNAVAILABLE",
                                    "notes": "",
                                },
                            },
                        ]
                    }
                }
            },
            {
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "type": "SPEECH",
                        "text": "첫 장면 발화",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        empty_scene = result["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_transcript"]
        self.assertEqual(empty_scene["display_script"], "")
        self.assertNotIn("display_script_source", empty_scene)

    def test_clips_scene_transcript_copy_but_keeps_canonical_transcript_full(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 20.0,
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        long_text = " ".join([f"문장{i}" for i in range(80)])
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "type": "SPEECH",
                    "text": long_text,
                    "confidence": "OBSERVED",
                    "notes": "",
                },
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scene = result["normalized_analysis_tabs"]["structure"]["scenes"][0]

        self.assertLess(len(scene["scene_transcript"]["spoken_transcript"]), len(long_text))
        self.assertEqual(result["benchmark_transcript"]["full_spoken_transcript"], long_text)
        self.assertEqual(result["benchmark_scene_transcripts"]["scenes"][0]["spoken_transcript"], long_text)

    def test_narrated_video_uses_scene_level_subtitle_display_fallback(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "problem",
                            "visual_summary": "문제를 말로 제기하는 장면",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "proof",
                            "visual_summary": "제품 질감과 사용 장면을 말 없이 보여주는 장면",
                        },
                    ]
                }
            },
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "왜 바르면 답답한 선크림만 있을까요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 3,
                        "end_time_sec": 5,
                        "text": "끈적임 없이 산뜻하게",
                        "confidence": "OBSERVED",
                    },
                ]
            },
        )

        transcript = result["benchmark_transcript"]
        self.assertEqual(transcript["script"], "왜 바르면 답답한 선크림만 있을까요")
        self.assertNotIn("script_source", transcript)

        scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(scenes[0]["script"], "왜 바르면 답답한 선크림만 있을까요")
        self.assertNotIn("script_source", scenes[0])
        self.assertNotIn("script_source", scenes[1])
        self.assertEqual(scenes[1]["script"], "끈적임 없이 산뜻하게")
        self.assertEqual(scenes[1]["display_script"], "끈적임 없이 산뜻하게")
        self.assertNotIn("display_script_source", scenes[1])
        self.assertIn("말 없이 보여주는 장면", scenes[1]["visual_summary"])

    def test_subtitle_source_weak_reaction_speech_with_screen_text_becomes_mixed(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "start_time_sec": 0,
                            "end_time_sec": 3,
                            "visual_summary": "반응음과 화면 자막이 함께 나오는 장면",
                        }
                    ]
                }
            },
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "와 하하하",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scene = result["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(scene["spoken_transcript"], "와 하하하")
        self.assertEqual(scene["display_script"], "3초 만에 흡수되는 선크림")
        self.assertEqual(scene["script"], "3초 만에 흡수되는 선크림")
        self.assertNotIn("display_script_source", scene)
        self.assertNotIn("script_source", scene)

    def test_subtitle_source_meaningful_scene_speech_still_becomes_display_narration(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "start_time_sec": 0,
                            "end_time_sec": 3,
                            "visual_summary": "하단 자막과 인물 라벨이 함께 나오는 장면",
                        }
                    ]
                }
            },
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "IXTJ",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "이거 백퍼 도믿걸이네",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "이거 백퍼 도믿걸이네",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scene = result["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(scene["spoken_transcript"], "이거 백퍼 도믿걸이네")
        self.assertEqual(set(scene["on_screen_text"]), {"IXTJ", "이거 백퍼 도믿걸이네"})
        self.assertEqual(scene["display_script"], "이거 백퍼 도믿걸이네, IXTJ")
        self.assertNotIn("display_script_source", scene)
        self.assertNotIn("script_source", scene)

    def test_builds_api_transcript_scenes_from_analysis_scene_count(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "start_time_sec": 0.0,
                            "end_time_sec": 3.0,
                            "visual_summary": "완성 컷 훅",
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "proof_or_demo",
                            "start_time_sec": 3.0,
                            "end_time_sec": 38.0,
                            "visual_summary": "레시피 시연 전체",
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        transcript = {
            "segments": [
                {
                    "index": index,
                    "start_time_sec": start,
                    "end_time_sec": end,
                    "type": "SPEECH",
                    "text": text,
                    "confidence": "OBSERVED",
                    "notes": "",
                }
                for index, (start, end, text) in enumerate(
                    [
                        (0.0, 3.0, "훅 발화"),
                        (3.0, 7.0, "레시피 소개"),
                        (7.0, 12.0, "물과 면을 넣어요"),
                        (12.0, 17.0, "면수를 버려요"),
                        (17.0, 22.0, "소스를 넣어요"),
                        (22.0, 28.0, "치즈를 넣어요"),
                        (28.0, 33.0, "김가루와 참기름"),
                        (33.0, 38.0, "완성 CTA"),
                    ],
                    1,
                )
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]

        self.assertEqual(len(api_scenes), len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]))
        self.assertEqual(api_scenes[0]["time_range"], "00:00 - 00:03")
        self.assertEqual(api_scenes[1]["time_range"], "00:03 - 00:38")
        self.assertEqual(api_scenes[1]["duration_sec"], 35.0)
        self.assertEqual(api_scenes[0]["scene_role"], "hook")
        self.assertEqual(api_scenes[1]["scene_role"], "proof_or_demo")
        self.assertEqual(api_scenes[1]["visual_summary"], "레시피 시연 전체")
        self.assertIn("레시피 소개", api_scenes[1]["spoken_transcript"])
        self.assertIn("완성 CTA", api_scenes[1]["spoken_transcript"])

    def test_merges_overlapping_chunks_with_full_text_preferred(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 22.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.5,
                                "end_time_sec": 21.0,
                                "type": "SPEECH",
                                "text": "이 제품을 쓰면",
                                "confidence": "PARTIAL",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.0,
                                "end_time_sec": 21.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "촬영 시간 단축",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.7,
                                "end_time_sec": 23.2,
                                "type": "SPEECH",
                                "text": "이 제품을 쓰면 촬영 시간이 줄어요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.1,
                                "end_time_sec": 21.1,
                                "type": "ON_SCREEN_TEXT",
                                "text": "촬영 시간 단축",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["segments"][0]["type"], "SPEECH")
        self.assertEqual(payload["segments"][0]["text"], "이 제품을 쓰면 촬영 시간이 줄어요")
        self.assertEqual(payload["segments"][1]["type"], "ON_SCREEN_TEXT")
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 2)
        self.assertEqual(payload["coverage_report"]["raw_segment_count"], 4)
        self.assertEqual(payload["coverage_report"]["merged_segment_count"], 2)

    def test_merge_orders_subrange_retry_chunks_by_timeline_and_preserves_order_metadata(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 2,
                    "parent_chunk_index": 2,
                    "subchunk_index": 2,
                    "retry_depth": 1,
                    "start_time_sec": 18.0,
                    "end_time_sec": 25.0,
                    "parent_start_time_sec": 10.0,
                    "parent_end_time_sec": 25.0,
                    "payload": {
                        "script_source": "narration",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.0,
                                "end_time_sec": 20.0,
                                "type": "SPEECH",
                                "text": "두 번째 합성 발화",
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "parent_chunk_index": 2,
                    "subchunk_index": 1,
                    "retry_depth": 1,
                    "start_time_sec": 10.0,
                    "end_time_sec": 18.0,
                    "parent_start_time_sec": 10.0,
                    "parent_end_time_sec": 25.0,
                    "payload": {
                        "script_source": "narration",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 10.0,
                                "end_time_sec": 12.0,
                                "type": "SPEECH",
                                "text": "첫 번째 합성 발화",
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ],
                    },
                },
            ],
            duration_sec=30.0,
        )

        self.assertEqual(
            [segment["text"] for segment in payload["segments"]],
            ["첫 번째 합성 발화", "두 번째 합성 발화"],
        )
        self.assertEqual([segment["subchunk_index"] for segment in payload["segments"]], [1, 2])
        self.assertEqual([segment["parent_chunk_index"] for segment in payload["segments"]], [2, 2])
        self.assertEqual(payload["full_spoken_transcript"], "첫 번째 합성 발화 두 번째 합성 발화")

    def test_overlap_dedupes_same_type_but_not_speech_against_on_screen_text(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "SPEECH",
                                "text": "지금 저장하세요",
                                "confidence": "PARTIAL",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "지금 저장하세요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 1.1,
                                "end_time_sec": 3.1,
                                "type": "SPEECH",
                                "text": "지금 저장하세요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=10.0,
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual({segment["type"] for segment in payload["segments"]}, {"SPEECH", "ON_SCREEN_TEXT"})
        self.assertEqual(payload["full_spoken_transcript"], "지금 저장하세요")
        self.assertEqual(payload["full_on_screen_text"], ["지금 저장하세요"])
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 1)

    def test_preserves_true_repeated_speech_lines_after_non_overlap_gap(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "type": "SPEECH",
                        "text": "지금 저장하세요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "index": 2,
                        "start_time_sec": 2.4,
                        "end_time_sec": 3.4,
                        "type": "SPEECH",
                        "text": "지금 저장하세요",
                        "confidence": "OBSERVED",
                    },
                ],
            }
        )

        self.assertEqual(payload["full_spoken_transcript"], "지금 저장하세요 지금 저장하세요")
        self.assertEqual(payload["segments"][0]["text"], "지금 저장하세요")
        self.assertEqual(payload["segments"][1]["text"], "지금 저장하세요")

    def test_builds_sentence_end_boundary_candidates_from_fw_timing_only(self):
        from src.platform.benchmark.transcript_chunk_boundaries import build_transcript_boundary_candidates

        words = [
            {"text": "이런", "start_time_sec": 18.4, "end_time_sec": 18.72},
            {"text": "옷", "start_time_sec": 18.72, "end_time_sec": 18.92},
            {"text": "절대", "start_time_sec": 18.92, "end_time_sec": 19.08},
            {"text": "안", "start_time_sec": 19.08, "end_time_sec": 19.32},
            {"text": "입습니다.", "start_time_sec": 19.32, "end_time_sec": 19.6},
            {"text": "여러분이", "start_time_sec": 19.9, "end_time_sec": 20.66},
        ]

        candidates = build_transcript_boundary_candidates(words, target_sec=20.0)

        self.assertEqual(candidates[0]["time_sec"], 19.6)
        self.assertEqual(candidates[0]["safe_cut_sec"], 19.78)
        self.assertEqual(candidates[0]["next_speech_start_sec"], 19.9)
        self.assertEqual(candidates[0]["padding_sec"], 0.18)
        self.assertEqual(candidates[0]["reason"], "speech_sentence_end")
        self.assertEqual(candidates[0]["source"], "faster_whisper_timing")
        self.assertNotIn("sentence_text", candidates[0])

    def test_resolves_safe_cut_from_selected_sentence_boundary(self):
        from src.platform.benchmark.transcript_chunk_boundaries import (
            build_transcript_boundary_candidates,
            safe_cut_for_boundary,
        )

        words = [
            {"text": "안", "start_time_sec": 19.08, "end_time_sec": 19.32},
            {"text": "입습니다.", "start_time_sec": 19.32, "end_time_sec": 19.6},
            {"text": "여러분이", "start_time_sec": 19.9, "end_time_sec": 20.66},
        ]

        candidates = build_transcript_boundary_candidates(words, target_sec=20.0)

        self.assertEqual(
            safe_cut_for_boundary(candidates, selected_boundary_sec=19.6, hard_end_sec=27.884),
            19.78,
        )

    def test_safe_cut_does_not_expand_into_large_silence_gap(self):
        from src.platform.benchmark.transcript_chunk_boundaries import build_transcript_boundary_candidates

        words = [
            {"text": "입습니다.", "start_time_sec": 19.32, "end_time_sec": 19.6},
            {"text": "다음은", "start_time_sec": 22.0, "end_time_sec": 22.4},
        ]

        candidates = build_transcript_boundary_candidates(words, target_sec=20.0)

        self.assertEqual(candidates[0]["safe_cut_sec"], 19.9)
        self.assertEqual(candidates[0]["padding_sec"], 0.3)

    def test_builds_zero_overlap_chunk_ranges_from_selected_boundaries(self):
        from src.platform.benchmark.transcript_chunk_boundaries import build_chunk_ranges_from_boundaries

        ranges = build_chunk_ranges_from_boundaries(duration_sec=27.884, selected_boundaries=[19.6])

        self.assertEqual(ranges, [(0.0, 19.6), (19.6, 27.884)])

    def test_boundary_prompt_forbids_fw_wording_as_tail_source(self):
        from src.platform.benchmark.prompts.gemini_transcript_boundary_prompt import (
            build_gemini_transcript_boundary_prompt,
        )

        prompt = build_gemini_transcript_boundary_prompt(
            target_sec=20.0,
            candidates=[{"time_sec": 19.6, "reason": "speech_sentence_end"}],
            previous_tail={"text": "이런 옷 절대 안 입습니다.", "source": "previous_chunk_llm_narration"},
            nearby_display_texts=["이런 옷 절대 안 입습니다", "여러분이 생각하는 특징이"],
        )

        self.assertIn("previous_chunk_llm_narration", prompt)
        self.assertIn("Faster Whisper", prompt)
        self.assertIn("타이밍 후보", prompt)
        self.assertIn("safe_cut_sec", prompt)
        self.assertIn("직접 고르지 마세요", prompt)
        self.assertIn("문장 텍스트 source로 사용하지 마세요", prompt)

    def test_narration_chunk_prompt_excludes_previous_llm_tail(self):
        prompt = build_gemini_benchmark_narration_chunk_prompt(
            speech_payload={},
            speech_trace={},
            start_time_sec=19.6,
            end_time_sec=27.884,
            previous_narration_tail={
                "text": "이런 옷 절대 안 입습니다.",
                "source": "previous_chunk_llm_narration",
                "end_time_sec": 19.6,
            },
        )

        self.assertIn("이전 청크 LLM 나레이션", prompt)
        self.assertIn("이런 옷 절대 안 입습니다.", prompt)
        self.assertIn("꼬리 fragment", prompt)
        self.assertIn("다시 출력하지 마세요", prompt)

    def test_drops_boundary_tail_fragment_replayed_after_previous_llm_sentence(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 19.6,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.4,
                                "end_time_sec": 19.6,
                                "type": "SPEECH",
                                "text": "이런 옷 절대 안 입습니다.",
                                "confidence": "OBSERVED",
                                "notes": "",
                            }
                        ]
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 19.6,
                    "end_time_sec": 27.884,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 19.6,
                                "end_time_sec": 19.8,
                                "type": "SPEECH",
                                "text": "입습니다.",
                                "confidence": "PARTIAL",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.9,
                                "end_time_sec": 23.34,
                                "type": "SPEECH",
                                "text": "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ]
                    },
                },
            ],
            duration_sec=27.884,
        )

        self.assertEqual(
            payload["full_spoken_transcript"],
            "이런 옷 절대 안 입습니다. 여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
        )
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 1)

    def test_concatenates_short_boundary_suffix_fragment_without_space(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 19.6,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.4,
                                "end_time_sec": 19.6,
                                "type": "SPEECH",
                                "text": "이런 옷 절대 안 입",
                                "confidence": "PARTIAL",
                                "notes": "Segment truncated at the 19.6s limit.",
                            }
                        ]
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 19.6,
                    "end_time_sec": 27.884,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 19.6,
                                "end_time_sec": 19.8,
                                "type": "SPEECH",
                                "text": "습니다.",
                                "confidence": "PARTIAL",
                                "notes": "Completes the sentence fragment from the previous chunk.",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.9,
                                "end_time_sec": 23.34,
                                "type": "SPEECH",
                                "text": "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ]
                    },
                },
            ],
            duration_sec=27.884,
        )

        speech_segments = [segment for segment in payload["segments"] if segment["type"] == "SPEECH"]
        self.assertEqual(
            payload["full_spoken_transcript"],
            "이런 옷 절대 안 입습니다. 여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
        )
        self.assertEqual(speech_segments[0]["text"], "이런 옷 절대 안 입습니다.")
        self.assertEqual(speech_segments[1]["text"], "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.")

    def test_merges_chunk_script_source_without_promoting_reaction_audio(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "script_source": "subtitle",
                        "script_source_confidence": "high",
                        "script_source_reason": "no meaningful narration; using on-screen text",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 1.0,
                                "type": "SPEECH",
                                "text": "와 하하하",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "3초 만에 흡수되는 선크림",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=10.0,
        )

        self.assertEqual(payload["script"], "3초 만에 흡수되는 선크림")
        self.assertNotIn("script_source", payload)
        self.assertNotIn("script_source_confidence", payload)

    def test_offsets_local_chunk_times_before_merge(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 0.5,
                                "end_time_sec": 2.0,
                                "type": "SPEECH",
                                "text": "경계 근처 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(payload["segments"][0]["start_time_sec"], 18.5)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 20.0)

    def test_offsets_clipped_chunk_times_even_when_relative_start_exceeds_chunk_start(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 2,
                    "start_time_sec": 6.0,
                    "end_time_sec": 30.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 7.0,
                                "end_time_sec": 9.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "clip 내부 상대 시간 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=30.0,
        )

        self.assertEqual(payload["segments"][0]["start_time_sec"], 13.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 15.0)

    def test_keeps_clipped_chunk_global_times_when_segment_exceeds_clip_duration(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 2,
                    "start_time_sec": 6.0,
                    "end_time_sec": 30.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 28.0,
                                "end_time_sec": 29.0,
                                "type": "SPEECH",
                                "text": "이미 원본 시간인 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=30.0,
        )

        self.assertEqual(payload["segments"][0]["start_time_sec"], 28.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 29.0)

    def test_drops_later_chunk_replay_from_previous_overlap_window(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.0,
                                "end_time_sec": 19.5,
                                "type": "ON_SCREEN_TEXT",
                                "text": "경계에 걸린 자막",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 16.0,
                    "end_time_sec": 36.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 2.1,
                                "end_time_sec": 3.6,
                                "type": "ON_SCREEN_TEXT",
                                "text": "경계에 걸린 자막",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 5.0,
                                "end_time_sec": 6.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "뒤 청크 고유 자막",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=36.0,
        )

        self.assertEqual([segment["text"] for segment in payload["segments"]], ["경계에 걸린 자막", "뒤 청크 고유 자막"])
        self.assertEqual(payload["coverage_report"]["replayed_non_owned_segment_count"], 1)

    def test_keeps_same_text_when_later_chunk_owns_later_time_range(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.0,
                                "end_time_sec": 19.0,
                                "type": "SPEECH",
                                "text": "다시 보여드릴게요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 16.0,
                    "end_time_sec": 36.0,
                    "clipped": True,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 8.0,
                                "end_time_sec": 9.0,
                                "type": "SPEECH",
                                "text": "다시 보여드릴게요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=36.0,
        )

        self.assertEqual([segment["text"] for segment in payload["segments"]], ["다시 보여드릴게요", "다시 보여드릴게요"])
        self.assertEqual(payload["coverage_report"]["replayed_non_owned_segment_count"], 0)

    def test_keeps_ambiguous_overlap_segments_instead_of_merging(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 22.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.5,
                                "end_time_sec": 21.0,
                                "type": "SPEECH",
                                "text": "가격을 먼저 보여줘요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.8,
                                "end_time_sec": 21.2,
                                "type": "SPEECH",
                                "text": "재료를 먼저 보여줘요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 0)

    def test_reports_failed_chunk_as_uncovered_range(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "SPEECH",
                                "text": "첫 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=40.0,
            failed_chunks=[
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 40.0,
                    "status": "max_tokens",
                }
            ],
        )

        report = payload["coverage_report"]
        self.assertEqual(report["chunk_count"], 2)
        self.assertEqual(report["failed_chunk_count"], 1)
        self.assertEqual(report["uncovered_ranges"][0]["reason"], "max_tokens")


if __name__ == "__main__":
    unittest.main()
