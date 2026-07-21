import unittest
from types import SimpleNamespace

from google.genai import types

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.engines.gemini_direct_engine import GeminiDirectBenchmarkAnalysisEngine
from src.platform.benchmark.prompts.gemini_direct_analysis_prompt import (
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT,
)
from src.platform.benchmark.scene_timeline_builder import finalize_benchmark_scene_timeline
from tests.test_gemini_frontend_analysis_normalizer import _sample_payload, _timeline_scenes


class GeminiDirectEngineRepairLoopTest(unittest.TestCase):
    def test_initial_prompt_assigns_full_timeline_scenes_by_observed_semantic_boundaries(self):
        self.assertIn("영상 0초부터 마지막 초까지 빠짐없이", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("가능하면 각 scene은 10초 안팎", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("7~13초", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("길이와 scene 수만으로 실패 처리하지 않습니다", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("실제 영상에서 관찰한 의미 경계", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("서로 다른 자막, 행동, 구도", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)

    def test_requests_continuation_repair_when_timeline_coverage_is_short(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 60
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=30,
            scene_count=2,
        )
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 60
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=60,
            scene_count=8,
        )
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=60,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=60)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("coverage_end", client.models.last_prompt)
        self.assertIn("현재 마지막으로 분석된 시점 이후", client.models.last_prompt)

    def test_quality_only_duration_issue_repairs_once_then_accepts_valid_timeline(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 25
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene(scene_number=1, start_time_sec=0, end_time_sec=15),
            _scene(scene_number=2, start_time_sec=15, end_time_sec=25),
        ]
        client = _FakeClient(initial_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=25,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=initial_payload, source_duration_sec=25)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)

    def test_finalizer_closes_gap_before_fatal_validation(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 20
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene(scene_number=1, start_time_sec=0, end_time_sec=7),
            _scene(scene_number=2, start_time_sec=10, end_time_sec=20),
        ]
        client = _FakeClient(initial_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=20,
            stage_timings=[],
        )

        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]
        self.assertEqual([(scene["start_time_sec"], scene["end_time_sec"]) for scene in scenes], [(0.0, 10.0), (10.0, 20.0)])
        self.assertEqual(client.models.call_count, 1)

    def test_invalid_initial_scene_starts_enter_existing_repair_loop(self):
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 30
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=30,
            scene_count=3,
        )
        malformed_scene_sets = (
            [
                _scene(scene_number=1, start_time_sec=0, end_time_sec=10),
                _scene(scene_number=2, start_time_sec=10, end_time_sec=20),
                _scene(scene_number=3, start_time_sec=10, end_time_sec=30),
            ],
            [
                _scene(scene_number=1, start_time_sec=0, end_time_sec=10),
                _scene(scene_number=2, start_time_sec=31, end_time_sec=35),
            ],
        )

        for malformed_scenes in malformed_scene_sets:
            with self.subTest(malformed_scenes=malformed_scenes):
                initial_payload = _sample_payload()
                initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 30
                initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = malformed_scenes
                client = _FakeClient(repaired_payload)
                context = BenchmarkAnalysisEngineContext(
                    project_id="project-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://www.tiktok.com/@demo/video/1",
                    platform_type="TIKTOK",
                )

                result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
                    client=client,
                    model_name="gemini-test",
                    video_part=types.Part(text="video"),
                    config=None,
                    parsed_payload=initial_payload,
                    context=context,
                    source_duration_sec=30,
                    stage_timings=[],
                )

                self.assertEqual(
                    result["normalized_analysis_tabs"]["structure"]["scenes"],
                    finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=30)[
                        "normalized_analysis_tabs"
                    ]["structure"]["scenes"],
                )
                self.assertEqual(client.models.call_count, 1)

    def test_returns_only_repaired_payload_after_dense_scene_validation_failure(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        packed_scene = _sample_payload()["normalized_analysis_tabs"]["structure"]["scenes"][0]
        packed_scene.update(
            {
                "scene_number": 1,
                "time_range": "00:00-00:24",
                "start_time_sec": 0,
                "end_time_sec": 24,
                "duration_sec": 24,
            }
        )
        packed_scene["scene_transcript"] = {
            "spoken_transcript": "첫 문장입니다. 두 번째 문장입니다. 세 번째 문장입니다. 네 번째 문장입니다.",
            "on_screen_text": ["첫 자막", "두 번째 자막", "세 번째 자막"],
            "display_script": "",
            "transcript_availability": "PRESENT",
            "confidence": "OBSERVED",
            "notes": "",
        }
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            packed_scene,
            _timeline_scenes(end_time_sec=24, scene_count=2)[1],
        ]
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=24,
            scene_count=4,
        )
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=24,
            stage_timings=[],
        )

        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]
        self.assertEqual(len(scenes), 4)
        self.assertIn("dense_scene", client.models.last_prompt)
        self.assertIn("여러 scene으로 분리", client.models.last_prompt)

    def test_repair_prompt_receives_compact_transcript_evidence_without_raw_payload(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=24,
            scene_count=2,
        )
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=24,
            scene_count=3,
        )
        transcript_payload = {
            "version": "benchmark_transcript.v2",
            "language": "ko",
            "pipeline_route": "subtitle_dominant",
            "chunks": [
                {
                    "chunk_index": 1,
                    "raw_payload": {
                        "segments": [
                            {
                                "type": "SPEECH",
                                "text": "raw payload에는 남아 있지만 보정 prompt에는 들어가면 안 됩니다.",
                                "start_time_sec": 0,
                                "end_time_sec": 1,
                            }
                        ]
                    },
                }
            ],
            "segments": [
                {
                    "type": "SPEECH",
                    "text": "첫 나레이션 문장입니다. 빠진 나레이션 문장입니다.",
                    "start_time_sec": 0,
                    "end_time_sec": 8,
                    "confidence": "OBSERVED",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "text": "첫 자막",
                    "start_time_sec": 0,
                    "end_time_sec": 3,
                    "confidence": "OBSERVED",
                    "subtitle_role": "speech_caption",
                    "is_overlay": False,
                    "overlay_type": "none",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "text": "빠진 자막",
                    "start_time_sec": 3,
                    "end_time_sec": 6,
                    "confidence": "OBSERVED",
                    "subtitle_role": "speech_caption",
                    "is_overlay": False,
                    "overlay_type": "none",
                },
            ],
        }
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=24,
            stage_timings=[],
            transcript_payload=transcript_payload,
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=24)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertIn("앞단 transcript evidence", client.models.last_prompt)
        self.assertIn('"pipeline_route":"subtitle_dominant"', client.models.last_prompt)
        self.assertIn('"sentence_id":"ss_001"', client.models.last_prompt)
        self.assertIn('"sentence_id":"ds_001"', client.models.last_prompt)
        self.assertIn('"unit_ids":["s_001"]', client.models.last_prompt)
        self.assertIn('"unit_ids":["d_001","d_002"]', client.models.last_prompt)
        self.assertIn("빠진 transcript sentence", client.models.last_prompt)
        self.assertIn("한 scene에 여러 transcript sentence", client.models.last_prompt)
        self.assertIn("문장 중간에서 scene을 끊지 마세요", client.models.last_prompt)
        self.assertIn("subtitle_dominant route에서는 display timing을 우선", client.models.last_prompt)
        self.assertNotIn("raw_payload", client.models.last_prompt)
        self.assertNotIn("raw payload에는 남아 있지만", client.models.last_prompt)

    def test_retries_then_fails_when_dense_long_scene_remains_invalid(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 45
        packed_scene = _sample_payload()["normalized_analysis_tabs"]["structure"]["scenes"][0]
        intro_scene = _sample_payload()["normalized_analysis_tabs"]["structure"]["scenes"][0]
        intro_scene.update(
            {
                "scene_number": 1,
                "time_range": "00:00-00:10",
                "start_time_sec": 0,
                "end_time_sec": 10,
                "duration_sec": 10,
            }
        )
        packed_scene.update(
            {
                "scene_number": 2,
                "time_range": "00:10-00:45",
                "start_time_sec": 10,
                "end_time_sec": 45,
                "duration_sec": 35,
            }
        )
        packed_scene["scene_transcript"] = {
            "spoken_transcript": (
                "첫 문장입니다. 두 번째 문장입니다. 세 번째 문장입니다. 네 번째 문장입니다. "
                "다섯 번째 문장입니다. 여섯 번째 문장입니다."
            ),
            "on_screen_text": ["첫 자막", "두 번째 자막", "세 번째 자막", "네 번째 자막", "다섯 번째 자막"],
            "display_script": "",
            "transcript_availability": "PRESENT",
            "confidence": "OBSERVED",
            "notes": "",
        }
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [intro_scene, packed_scene]
        client = _FakeClient(initial_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=45,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=initial_payload, source_duration_sec=45)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("dense_scene", client.models.last_prompt)
        self.assertIn("scene_duration", client.models.last_prompt)

    def test_requests_middle_timeline_gap_repair_without_treating_it_as_tail_continuation(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 70
        first_scene = _timeline_scenes(end_time_sec=25, scene_count=1)[0]
        last_scene = _timeline_scenes(end_time_sec=70, scene_count=1)[0]
        last_scene.update(
            {
                "scene_number": 2,
                "time_range": "00:56-01:10",
                "start_time_sec": 56,
                "end_time_sec": 70,
                "duration_sec": 14,
            }
        )
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [first_scene, last_scene]

        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 70
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=70,
            scene_count=8,
        )
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=70,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=70)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("scene_count", client.models.last_prompt)
        self.assertNotIn("- kind=timeline_gap", client.models.last_prompt)

    def test_requests_repair_when_sub_forty_second_video_is_over_compressed(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 39
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=39,
            scene_count=2,
        )
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 39
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=39,
            scene_count=4,
        )
        client = _FakeClient(repaired_payload)
        progress_events = []
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
            progress_callback=progress_events.append,
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=39,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=39)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("scene_count", client.models.last_prompt)
        self.assertIn("길이와 scene 수만으로 최종 실패", client.models.last_prompt)
        self.assertEqual([event["percent"] for event in progress_events], [84, 88, 92])
        self.assertTrue(all("검증" not in event["stageLabel"] for event in progress_events))

    def test_merges_only_repaired_scenes_when_repair_candidate_breaks_other_structure_fields(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 40.301
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=38,
            scene_count=2,
        )
        original_editing_directions = list(initial_payload["normalized_analysis_tabs"]["structure"]["editingDirections"])
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 40.301
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=40.301,
            scene_count=6,
        )
        repaired_payload["normalized_analysis_tabs"]["structure"]["editingDirections"] = [
            {"key": "visual_focus", "title": "깨진 필드", "summary": "Gemini repair가 줄인 필드"}
        ]
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.youtube.com/shorts/demo",
            platform_type="YOUTUBE",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=40.301,
            stage_timings=[],
        )

        self.assertEqual(len(result["normalized_analysis_tabs"]["structure"]["scenes"]), 6)
        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["editingDirections"],
            original_editing_directions,
        )
        self.assertIn("editingDirections", client.models.last_prompt)

    def test_retries_then_fails_when_repaired_scene_count_remains_invalid(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 116.766667
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=75,
            scene_count=6,
        )
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 116.766667
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=116.766667,
            scene_count=6,
        )
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=116.766667,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=116.766667)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("coverage_end", client.models.last_prompt)

    def test_retries_then_fails_when_repaired_scene_duration_remains_invalid(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 57.816281
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=48,
            scene_count=5,
        )
        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 57.816281
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene(scene_number=1, start_time_sec=0, end_time_sec=7),
            _scene(scene_number=2, start_time_sec=7, end_time_sec=14),
            _scene(scene_number=3, start_time_sec=14, end_time_sec=29),
            _scene(scene_number=4, start_time_sec=29, end_time_sec=35),
            _scene(scene_number=5, start_time_sec=35, end_time_sec=42),
            _scene(scene_number=6, start_time_sec=42, end_time_sec=48),
            _scene(scene_number=7, start_time_sec=48, end_time_sec=54),
            _scene(scene_number=8, start_time_sec=54, end_time_sec=57.816281),
        ]
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.instagram.com/p/demo/",
            platform_type="INSTAGRAM",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=57.816281,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=repaired_payload, source_duration_sec=57.816281)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertIn("scene_duration", client.models.last_prompt)

    def test_finalizer_prevents_second_repair_for_gap(self):
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 70
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=30,
            scene_count=2,
        )
        first_repair_payload = _sample_payload()
        first_repair_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 70
        first_repair_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=40,
            scene_count=4,
        )
        second_repair_payload = _sample_payload()
        second_repair_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 70
        second_repair_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=70,
            scene_count=8,
        )
        client = _FakeClient([first_repair_payload, second_repair_payload])
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        result = GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=70,
            stage_timings=[],
        )

        self.assertEqual(
            result["normalized_analysis_tabs"]["structure"]["scenes"],
            finalize_benchmark_scene_timeline(payload=first_repair_payload, source_duration_sec=70)[
                "normalized_analysis_tabs"
            ]["structure"]["scenes"],
        )
        self.assertEqual(client.models.call_count, 1)
        self.assertNotIn("- kind=timeline_gap", client.models.last_prompt)

    def test_sanitizes_repeated_scene_text_before_building_repair_prompt(self):
        repeated = "오" * 300
        initial_payload = _sample_payload()
        initial_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 45
        initial_payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene(scene_number=1, start_time_sec=0, end_time_sec=10),
            _scene(scene_number=2, start_time_sec=10, end_time_sec=45),
        ]
        packed_scene = initial_payload["normalized_analysis_tabs"]["structure"]["scenes"][1]
        packed_scene["narration_excerpt"] = repeated
        packed_scene["scene_transcript"]["spoken_transcript"] = repeated
        packed_scene["scene_transcript"]["display_script"] = repeated

        repaired_payload = _sample_payload()
        repaired_payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 45
        repaired_payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=45,
            scene_count=6,
        )
        client = _FakeClient(repaired_payload)
        context = BenchmarkAnalysisEngineContext(
            project_id="project-1",
            benchmark_submission_id="submission-1",
            source_url="https://www.tiktok.com/@demo/video/1",
            platform_type="TIKTOK",
        )

        GeminiDirectBenchmarkAnalysisEngine()._repair_analysis_payload_if_needed(
            client=client,
            model_name="gemini-test",
            video_part=types.Part(text="video"),
            config=None,
            parsed_payload=initial_payload,
            context=context,
            source_duration_sec=45,
            stage_timings=[],
        )

        self.assertIn("오오오오오...", client.models.last_prompt)
        self.assertNotIn("오" * 50, client.models.last_prompt)


class _FakeClient:
    def __init__(self, payload):
        self.models = _FakeModels(payload)


def _scene(*, scene_number: int, start_time_sec: float, end_time_sec: float) -> dict:
    scene = _timeline_scenes(end_time_sec=end_time_sec - start_time_sec, scene_count=1)[0]
    duration_sec = round(end_time_sec - start_time_sec, 3)
    scene.update(
        {
            "scene_number": scene_number,
            "start_time_sec": start_time_sec,
            "end_time_sec": end_time_sec,
            "duration_sec": duration_sec,
            "time_range": f"00:{int(start_time_sec):02d}-00:{int(end_time_sec):02d}",
            "scene_point": f"{scene_number}번 장면",
            "visual_summary": f"{scene_number}번 장면",
            "narration_excerpt": f"{scene_number}번 설명",
        }
    )
    scene["scene_transcript"] = {
        "spoken_transcript": f"{scene_number}번 설명",
        "on_screen_text": [f"{scene_number}번 자막"],
        "display_script": f"{scene_number}번 설명",
        "transcript_availability": "PRESENT",
        "confidence": "OBSERVED",
        "notes": "",
    }
    return scene


class _FakeModels:
    def __init__(self, payload):
        self._payloads = list(payload) if isinstance(payload, list) else [payload]
        self.call_count = 0
        self.last_prompt = ""

    def generate_content(self, *, model, contents, config):
        payload_index = min(self.call_count, len(self._payloads) - 1)
        payload = self._payloads[payload_index]
        self.call_count += 1
        self.last_prompt = str(contents.parts[-1].text)
        return SimpleNamespace(parsed=payload, text="{}")


if __name__ == "__main__":
    unittest.main()
