import unittest

from src.platform.benchmark.normalizers.gemini_frontend_analysis import (
    GeminiFrontendAnalysisNormalizationError,
    build_gemini_direct_analysis_raw_payload,
    normalize_gemini_frontend_analysis,
    validate_gemini_frontend_analysis_scene_contract,
)
from src.platform.benchmark.prompts.gemini_direct_analysis_prompt import (
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT,
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA,
)


class GeminiFrontendAnalysisNormalizerTest(unittest.TestCase):
    def test_gemini_direct_prompt_requires_full_timeline_scene_coverage(self):
        scenes_schema = GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA["properties"]["normalized_analysis_tabs"][
            "properties"
        ]["structure"]["properties"]["scenes"]

        self.assertNotIn("minItems", scenes_schema)
        self.assertNotIn("scenes 배열은 반드시 최소 2개 이상", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("영상 0초부터 마지막 초까지 빠짐없이 시간 순서대로 전체 타임라인", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("scene_role은 장면의 실제 기능을 설명하는 한국어 자유 텍스트", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)
        self.assertIn("scene_title", scenes_schema["items"]["properties"])
        self.assertIn("scene_title", scenes_schema["items"]["required"])
        self.assertNotIn("duration_sec는 반드시 10초 이하여야", GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT)

    def test_normalizes_gemini_payload_to_existing_frontend_contract_values(self):
        payload = normalize_gemini_frontend_analysis(
            _sample_payload(),
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )

        tabs = payload["normalized_analysis_tabs"]
        self.assertEqual(payload["analysisVersion"], "temporal.benchmark.v3")
        self.assertEqual(tabs["version"], "benchmark_analysis_tabs.v1")
        self.assertEqual(tabs["source"]["metadata"]["source_url"], "https://www.youtube.com/shorts/ayRk_P7BMnM")
        self.assertEqual(tabs["source"]["metadata"]["platform_type"], "YOUTUBE")
        self.assertEqual(tabs["hook"]["coreCard"]["hookRange"], "0~1초")
        self.assertEqual(tabs["hook"]["coreCard"]["pacing"], "빠름")
        self.assertEqual(payload["editPace"], "빠름")
        self.assertEqual(payload["benchmarkProfile"]["edit_pace"], "빠름")
        self.assertIn("따라 하고 싶게", tabs["structure"]["ctaStrategy"])
        self.assertFalse(any("평균 컷 길이" in item for item in tabs["hook"]["evidence"]))
        self.assertEqual(tabs["structure"]["editingDirections"][0]["key"], "visual_focus")
        self.assertEqual(tabs["structure"]["scenes"][0]["scene_role"], "hook")
        self.assertEqual(
            tabs["structure"]["scenes"][0]["scene_transcript"]["spoken_transcript"],
            "와, 진짜 한번만 이렇게 먹어보세요",
        )
        self.assertEqual(len(tabs["structure"]["viralPointCards"]), 4)

    def test_preserves_free_form_korean_scene_role_and_title(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_role"] = "문제의 핵심을 먼저 보여주는 도입"
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_role"] = "손동작으로 사용 방법을 증명하는 구간"

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )

        scenes = normalized["normalized_analysis_tabs"]["structure"]["scenes"]
        self.assertEqual(scenes[0]["scene_role"], "문제의 핵심을 먼저 보여주는 도입")
        self.assertEqual(scenes[1]["scene_role"], "손동작으로 사용 방법을 증명하는 구간")
        self.assertEqual(scenes[0]["scene_title"], "완성 비주얼 도입")

    def test_builds_analysis_raw_payload_with_runtime_compatibility_keys(self):
        normalized = normalize_gemini_frontend_analysis(
            _sample_payload(),
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )
        normalized["scene_script_resolution_debug"] = {
            "last_llm_response": {"scenes": [{"scene_number": 1, "display_script": "LLM 자막"}]},
            "validation_failures": [],
            "unit_catalog_summary": {"display_unit_count": 1},
        }
        raw = build_gemini_direct_analysis_raw_payload(
            normalized,
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
            token_probe={"input_token_count": 1959},
        )

        self.assertEqual(raw["platform_type"], "YOUTUBE")
        self.assertIn("normalized_analysis_tabs", raw)
        self.assertIn("benchmark_breakdown", raw)
        self.assertIn("analysis_evidence_summary", raw)
        self.assertIn("skeleton_data", raw)
        self.assertIn("generation_validation_context", raw)
        self.assertIn("benchmark_scene_transcripts", raw)
        self.assertNotIn("source_metadata", raw)
        self.assertNotIn("content_classification", raw)
        self.assertNotIn("benchmark_profile", raw)
        self.assertNotIn("benchmark_dna", raw)
        self.assertNotIn("risk_report", raw)
        self.assertNotIn("gemini_direct_frontend_analysis", raw)
        self.assertNotIn("normalized_analysis_tabs", raw["skeleton_data"])
        self.assertNotIn("analysis_evidence_summary", raw["skeleton_data"])
        self.assertNotIn("scene_pacing_metrics", raw["skeleton_data"])
        self.assertEqual(raw["generation_validation_context"]["total_cuts"], 3)
        self.assertEqual(raw["benchmark_scene_transcripts"]["scene_count"], 3)
        self.assertEqual(
            raw["benchmark_scene_transcripts"]["scenes"][0]["spoken_transcript"],
            "와, 진짜 한번만 이렇게 먹어보세요",
        )
        self.assertEqual(raw["scene_pacing_metrics"]["avg_cut_duration_sec"], 4.333)
        self.assertEqual(raw["scene_pacing_metrics"]["cut_density_per_10_sec"], 2.308)
        self.assertEqual(
            raw["normalized_analysis_tabs"]["structure"]["pacingMetrics"]["avgCutDurationSec"],
            4.333,
        )
        self.assertIn("hook_summary", raw["analysis_evidence_summary"])
        self.assertEqual(raw["token_probe"]["input_token_count"], 1959)
        self.assertEqual(
            raw["scene_script_resolution_debug"]["last_llm_response"]["scenes"][0]["display_script"],
            "LLM 자막",
        )

    def test_raw_payload_preserves_benchmark_script_tracks(self):
        normalized = normalize_gemini_frontend_analysis(
            _sample_payload(),
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )
        tracks = {
            "version": "benchmark_script_tracks.v1",
            "transcript_mode": "mixed_narration_subtitle",
            "fixed_overlays": [],
            "narration_segments": [],
            "screen_text_events": [],
        }

        raw = build_gemini_direct_analysis_raw_payload(
            normalized,
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
            benchmark_script_tracks=tracks,
        )

        self.assertEqual(raw["benchmark_script_tracks"], tracks)

    def test_derives_average_cut_from_story_segment_scene_counts_when_available(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["storySegments"] = [
            {
                "role": "hook",
                "label": "훅",
                "startSec": 0,
                "endSec": 1,
                "sceneCount": 2,
                "representativeTexts": ["진짜 한번만"],
                "summary": "초반 후킹 구간",
            },
            {
                "role": "proof_or_demo",
                "label": "증명",
                "startSec": 1,
                "endSec": 13,
                "sceneCount": 11,
                "representativeTexts": ["조리 과정"],
                "summary": "조리 과정을 압축해 보여주는 구간",
            },
        ]
        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )
        raw = build_gemini_direct_analysis_raw_payload(
            normalized,
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )

        self.assertEqual(raw["scene_pacing_metrics"]["cut_count"], 13)
        self.assertEqual(raw["scene_pacing_metrics"]["basis"], "story_segments")
        self.assertEqual(raw["scene_pacing_metrics"]["avg_cut_duration_sec"], 1.0)
        self.assertEqual(raw["generation_validation_context"]["total_cuts"], 13)
        self.assertIn("평균 컷 길이: 1.0초", normalized["normalized_analysis_tabs"]["hook"]["evidence"])

    def test_rejects_average_cut_claim_without_story_segment_cut_count(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["evidence"].append("평균 컷 길이: 0.8초")

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "average cut length evidence requires"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_average_cut_claim_that_conflicts_with_story_segments(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["storySegments"] = [
            {
                "role": "hook",
                "label": "훅",
                "startSec": 0,
                "endSec": 13,
                "sceneCount": 13,
                "representativeTexts": ["진짜 한번만"],
                "summary": "실제 컷 수를 확인한 주요 전개 구간입니다.",
            }
        ]
        payload["normalized_analysis_tabs"]["hook"]["evidence"].append("평균 컷 길이: 0.3초")

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "average cut length evidence is inconsistent"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_allows_generic_short_analysis_text_at_normalization_boundary(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreAnalysis"] = "시각적 자극으로 호기심을 유발합니다."

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/demo",
        )

        self.assertEqual(
            normalized["normalized_analysis_tabs"]["hook"]["coreAnalysis"],
            "시각적 자극으로 호기심을 유발합니다.",
        )

    def test_allows_concise_scene_point_when_scene_evidence_is_dense(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1][
            "scene_point"
        ] = "재료를 넣고 섞는 실제 조리 과정을 보여줍니다."
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1][
            "why_it_works"
        ] = "실제 손동작이 보여 따라 하기 장벽을 낮춥니다."
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1][
            "transfer_note"
        ] = "새 콘텐츠에서는 실제 사용 장면으로 바꿉니다."

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/demo",
        )

        self.assertEqual(
            normalized["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_point"],
            "재료를 넣고 섞는 실제 조리 과정을 보여줍니다.",
        )
        self.assertEqual(
            normalized["normalized_analysis_tabs"]["structure"]["scenes"][1]["why_it_works"],
            "실제 손동작이 보여 따라 하기 장벽을 낮춥니다.",
        )

    def test_allows_two_scene_structure_for_short_simple_sources(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = payload["normalized_analysis_tabs"]["structure"][
            "scenes"
        ][:2]
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["time_range"] = "00:00-00:06"
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["start_time_sec"] = 0
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["end_time_sec"] = 6
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["duration_sec"] = 6
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["time_range"] = "00:06-00:13"
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["start_time_sec"] = 6
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["end_time_sec"] = 13
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["duration_sec"] = 7

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )
        raw = build_gemini_direct_analysis_raw_payload(
            normalized,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertEqual(len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]), 2)
        self.assertEqual(raw["benchmark_scene_transcripts"]["scene_count"], 2)

    def test_allows_single_scene_structure_when_it_covers_source(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = payload["normalized_analysis_tabs"]["structure"][
            "scenes"
        ][:1]
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0].update(
            {"end_time_sec": 13, "duration_sec": 13, "time_range": "00:00-00:13"}
        )

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )
        self.assertEqual(len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]), 1)

    def test_benchmark_scene_transcript_builder_preserves_scene_identity_fields(self):
        payload = _sample_payload()
        scene = payload["normalized_analysis_tabs"]["structure"]["scenes"][0]
        scene.update(
            {
                "scene_id": "source_scene_001",
                "scene_title": "첫 장면",
                "scene_point": "문제를 바로 보여줌",
            }
        )

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )
        raw = build_gemini_direct_analysis_raw_payload(
            normalized,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertEqual(
            {
                key: raw["benchmark_scene_transcripts"]["scenes"][0][key]
                for key in ("scene_id", "scene_title", "scene_point")
            },
            {
                "scene_id": "source_scene_001",
                "scene_title": "첫 장면",
                "scene_point": "문제를 바로 보여줌",
            },
        )

    def test_rejects_scene_timeline_that_ends_more_than_two_seconds_before_source_duration(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 60
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=57.8,
            scene_count=8,
        )

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertFalse(validation.passed)
        self.assertIn("coverage_end", [issue.kind for issue in validation.issues])
        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "must cover source duration"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.tiktok.com/@demo/video/1")

    def test_allows_scene_timeline_that_ends_within_source_duration_tolerance(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 60
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=58.8,
            scene_count=8,
        )

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertEqual(len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]), 8)

    def test_rejects_scene_timeline_that_ends_beyond_source_duration_tolerance(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 60
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=62.1,
            scene_count=8,
        )

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertFalse(validation.passed)
        self.assertIn("coverage_end_after_source", [issue.kind for issue in validation.issues])

    def test_rejects_non_finite_scene_time_bounds(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 10
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=10,
            scene_count=2,
        )
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["end_time_sec"] = float("nan")

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertFalse(validation.passed)
        self.assertIn("scene_time_non_finite", [issue.kind for issue in validation.issues])

    def test_allows_shorter_video_with_two_meaningful_role_scenes(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 39
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = _timeline_scenes(
            end_time_sec=39,
            scene_count=2,
        )

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertTrue(validation.passed)
        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.tiktok.com/@demo/video/1")
        self.assertEqual(len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]), 2)

    def test_rejects_scene_timeline_with_middle_gap_over_tolerance(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 19
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene_fixture(scene_number=1, start_time_sec=0, end_time_sec=5, duration_sec=5),
            _scene_fixture(scene_number=2, start_time_sec=10, end_time_sec=19, duration_sec=9),
        ]

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertFalse(validation.passed)
        self.assertIn("timeline_gap", [issue.kind for issue in validation.issues])
        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "uncovered timeline gap"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.tiktok.com/@demo/video/1")

    def test_allows_dense_long_role_scene_when_timeline_is_valid(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        packed_scene = _sample_payload()["normalized_analysis_tabs"]["structure"]["scenes"][0]
        packed_scene.update(
            {
                "scene_number": 1,
                "time_range": "00:00-00:19",
                "start_time_sec": 0,
                "end_time_sec": 19,
                "duration_sec": 19,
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
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            packed_scene,
            _scene_fixture(scene_number=2, start_time_sec=19, end_time_sec=24, duration_sec=5),
        ]

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertTrue(validation.passed)
        self.assertNotIn("dense_scene", [issue.kind for issue in validation.issues])
        self.assertNotIn("scene_duration", [issue.kind for issue in validation.issues])

    def test_does_not_reject_dense_scene_from_transcript_density(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 24
        sparse_scene = _scene_fixture(scene_number=1, start_time_sec=0, end_time_sec=24, duration_sec=24)
        sparse_scene["scene_transcript"] = {
            "spoken_transcript": "",
            "on_screen_text": [],
            "display_script": "",
            "transcript_availability": "UNCLEAR",
            "confidence": "PARTIAL",
            "notes": "",
        }
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            sparse_scene,
            _scene_fixture(scene_number=2, start_time_sec=24, end_time_sec=24.1, duration_sec=0.1),
        ]
        transcript_payload = {
            "segments": [
                {"type": "SPEECH", "start_time_sec": 1, "end_time_sec": 3, "text": "첫 문장입니다."},
                {"type": "SPEECH", "start_time_sec": 4, "end_time_sec": 6, "text": "두 번째 문장입니다."},
                {"type": "SPEECH", "start_time_sec": 7, "end_time_sec": 9, "text": "세 번째 문장입니다."},
                {"type": "SPEECH", "start_time_sec": 10, "end_time_sec": 12, "text": "네 번째 문장입니다."},
                {"type": "ON_SCREEN_TEXT", "start_time_sec": 13, "end_time_sec": 15, "text": "첫 자막"},
            ]
        }

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
            transcript_payload=transcript_payload,
        )

        self.assertTrue(validation.passed)
        self.assertNotIn("dense_scene", [issue.kind for issue in validation.issues])

    def test_does_not_mark_short_empty_scene_dense_for_persistent_overlay_only(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 10
        empty_scene = _scene_fixture(scene_number=1, start_time_sec=0, end_time_sec=5, duration_sec=5)
        empty_scene["scene_transcript"] = {
            "spoken_transcript": "",
            "on_screen_text": [],
            "display_script": "",
            "transcript_availability": "UNCLEAR",
            "confidence": "PARTIAL",
            "notes": "",
        }
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            empty_scene,
            _scene_fixture(scene_number=2, start_time_sec=5, end_time_sec=10, duration_sec=5),
        ]
        transcript_payload = {
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0,
                    "end_time_sec": 5,
                    "text": "<고정 제목>",
                    "is_overlay": True,
                    "subtitle_role": "persistent_title",
                    "overlay_type": "persistent",
                }
            ]
        }

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
            transcript_payload=transcript_payload,
        )

        self.assertNotIn("dense_scene", [issue.kind for issue in validation.issues])

    def test_allows_scene_longer_than_ten_seconds(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["source"]["metadata"]["duration_sec"] = 31
        payload["normalized_analysis_tabs"]["structure"]["scenes"] = [
            _scene_fixture(scene_number=1, start_time_sec=0, end_time_sec=10, duration_sec=10),
            _scene_fixture(scene_number=2, start_time_sec=10, end_time_sec=21, duration_sec=11),
            _scene_fixture(scene_number=3, start_time_sec=21, end_time_sec=31, duration_sec=10),
        ]

        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
        )

        self.assertTrue(validation.passed)
        self.assertNotIn("scene_duration", [issue.kind for issue in validation.issues])

    def test_rejects_reversed_scene_order(self):
        payload = _sample_payload()
        scenes = payload["normalized_analysis_tabs"]["structure"]["scenes"]
        scenes[0]["start_time_sec"] = 5
        scenes[0]["end_time_sec"] = 8
        scenes[0]["duration_sec"] = 3
        scenes[1]["start_time_sec"] = 3
        scenes[1]["end_time_sec"] = 13
        scenes[1]["duration_sec"] = 10
        validation = validate_gemini_frontend_analysis_scene_contract(
            payload,
            source_url="https://www.tiktok.com/@demo/video/1",
            source_duration_sec=13,
        )
        self.assertFalse(validation.passed)
        self.assertIn("scene_order", [issue.kind for issue in validation.issues])

    def test_rejects_missing_scene_title_and_role(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_title"] = ""
        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "scene_title"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.tiktok.com/@demo/video/1")

    def test_allows_overview_as_concise_summary_without_visible_evidence(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"][
            "overview"
        ] = "가성비와 편의성을 앞세운 실사용 리뷰로 신뢰와 구매 욕구를 함께 만들고, 마지막에는 상세 확인 행동까지 유도하는 문제 해결형 숏폼입니다."

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/demo",
        )

        self.assertIn("가성비와 편의성", normalized["normalized_analysis_tabs"]["structure"]["overview"])

    def test_allows_concise_editing_direction_summary(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["editingDirections"][3][
            "summary"
        ] = "빠른 컷 전환으로 제품 기능을 짧게 보여주고, 반복 설명 없이 시청 흐름을 끝까지 유지합니다."

        normalized = normalize_gemini_frontend_analysis(
            payload,
            source_url="https://www.youtube.com/shorts/demo",
        )

        self.assertIn(
            "빠른 컷 전환",
            normalized["normalized_analysis_tabs"]["structure"]["editingDirections"][3]["summary"],
        )

    def test_allows_director_comment_without_rule_based_transfer_language(self):
        payload = _sample_payload()
        comment = (
            "첫 화면은 완성 비주얼과 추천 문장을 함께 보여줍니다. "
            "조리 장면은 손동작과 자막이 붙어 무음 시청자도 흐름을 이해할 수 있습니다. "
            "마지막 시식 장면은 결과 보상을 보여주며 저장 행동을 떠올리게 합니다. "
            "이 분석은 화면 근거와 시청자 행동을 설명하지만 이후 제작 방향은 말하지 않습니다."
        )
        payload["directorComment"] = comment
        payload["normalized_analysis_tabs"]["structure"]["directorComment"] = comment

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["directorComment"], comment)

    def test_allows_top_level_director_comment_without_rule_based_transfer_language(self):
        payload = _sample_payload()
        payload["directorComment"] = (
            "첫 화면은 완성 비주얼과 추천 문장을 함께 보여줍니다. "
            "조리 장면은 손동작과 자막이 붙어 무음 시청자도 흐름을 이해할 수 있습니다. "
            "마지막 시식 장면은 결과 보상을 보여주며 저장 행동을 떠올리게 합니다. "
            "이 분석은 화면 근거와 시청자 행동을 설명하지만 이후 제작 방향은 말하지 않습니다."
        )

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["directorComment"], payload["directorComment"])

    def test_rejects_empty_cta_strategy_instead_of_fallback_success(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["ctaStrategy"] = ""

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "structure.ctaStrategy is required"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_missing_scene_transcript(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0].pop("scene_transcript")

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "scene_transcript is required"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_present_scene_transcript_without_observed_text(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"] = {
            "spoken_transcript": "",
            "on_screen_text": [],
            "display_script": "",
            "transcript_availability": "PRESENT",
            "confidence": "OBSERVED",
            "notes": "",
        }

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "PRESENT requires"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_normalizes_common_scene_transcript_availability_alias(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"][
            "transcript_availability"
        ] = "AVAILABLE"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(
            normalized["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"][
                "transcript_availability"
            ],
            "PRESENT",
        )

    def test_rejects_missing_director_comment(self):
        payload = _sample_payload()
        payload["directorComment"] = ""
        payload["normalized_analysis_tabs"]["structure"]["directorComment"] = ""

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "structure.directorComment is required"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_too_few_editing_directions(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["editingDirections"] = [
            payload["normalized_analysis_tabs"]["structure"]["editingDirections"][0]
        ]

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "editingDirections requires at least 5"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_hidden_detail_objects_are_not_required(self):
        payload = _sample_payload()
        structure = payload["normalized_analysis_tabs"]["structure"]
        for key in ("ctaAnalysis", "editingAnalysis", "subtitleAnalysis", "audioNarrationAnalysis"):
            structure.pop(key, None)

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertNotIn("ctaAnalysis", normalized["normalized_analysis_tabs"]["structure"])
        self.assertIn("따라 하고 싶게", normalized["normalized_analysis_tabs"]["structure"]["ctaStrategy"])

    def test_preserves_unknown_pacing_text(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"] = "알 수 없음"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"], "알 수 없음")

    def test_preserves_pacing_display_labels(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"] = "빠른 전개"
        payload["benchmarkProfile"]["edit_pace"] = "중간 템포"
        payload["editPace"] = "느린 전개"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"], "빠른 전개")
        self.assertEqual(normalized["benchmarkProfile"]["edit_pace"], "중간 템포")
        self.assertEqual(normalized["editPace"], "느린 전개")

    def test_preserves_pacing_descriptions(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"] = "빠른 템포의 컷 편집"
        payload["benchmarkProfile"]["edit_pace"] = "중간 템포의 컷 편집"
        payload["editPace"] = "느린 템포의 컷 편집"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"], "빠른 템포의 컷 편집")
        self.assertEqual(normalized["benchmarkProfile"]["edit_pace"], "중간 템포의 컷 편집")
        self.assertEqual(normalized["editPace"], "느린 템포의 컷 편집")

    def test_preserves_pacing_descriptions_with_extra_editing_terms(self):
        payload = _sample_payload()
        payload["editPace"] = "빠른 템포의 컷 편집과 자막 강조"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["editPace"], "빠른 템포의 컷 편집과 자막 강조")

    def test_translates_known_english_display_labels_to_korean(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["thumbnail"]["emotionTrigger"] = "Curiosity"
        payload["normalized_analysis_tabs"]["thumbnail"]["facePresence"] = "None"
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["openingType"] = "Result-First"
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["emotionTrigger"] = "Appetite"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")
        tabs = normalized["normalized_analysis_tabs"]

        self.assertEqual(tabs["thumbnail"]["colors"], ["#EF4444", "#FFFFFF"])
        self.assertEqual(tabs["thumbnail"]["emotionTrigger"], "호기심 자극")
        self.assertEqual(tabs["thumbnail"]["facePresence"], "없음")
        self.assertEqual(tabs["hook"]["coreCard"]["openingType"], "결과 선공개형")
        self.assertEqual(tabs["hook"]["coreCard"]["emotionTrigger"], "식욕 자극")


def _timeline_scenes(*, end_time_sec: float, scene_count: int) -> list[dict]:
    scenes = []
    start_time_sec = 0.0
    step = end_time_sec / scene_count
    for index in range(scene_count):
        scene_end_time_sec = end_time_sec if index == scene_count - 1 else round(start_time_sec + step, 3)
        scenes.append(
            _scene_fixture(
                scene_number=index + 1,
                start_time_sec=round(start_time_sec, 3),
                end_time_sec=round(scene_end_time_sec, 3),
                duration_sec=round(scene_end_time_sec - start_time_sec, 3),
            )
        )
        start_time_sec = scene_end_time_sec
    return scenes


def _scene_fixture(
    *,
    scene_number: int,
    start_time_sec: float,
    end_time_sec: float,
    duration_sec: float,
) -> dict:
    return {
        "scene_number": scene_number,
        "scene_role": "proof_or_demo" if scene_number > 1 else "hook",
        "scene_title": f"{scene_number}번 장면",
        "time_range": f"00:{int(start_time_sec):02d}-00:{int(end_time_sec):02d}",
        "scene_point": f"{scene_number}번 장면의 관찰 가능한 전개를 설명합니다.",
        "why_it_works": f"{scene_number}번 장면은 이전 장면 다음의 정보 단계를 보여줍니다.",
        "transfer_note": f"{scene_number}번 장면의 전개 방식을 새 콘텐츠에 적용합니다.",
        "duration_sec": duration_sec,
        "start_time_sec": start_time_sec,
        "end_time_sec": end_time_sec,
        "visual_summary": f"{scene_number}번 장면",
        "narration_excerpt": f"{scene_number}번 설명",
        "editing_takeaway": "시간 순서 컷 전환",
        "scene_transcript": {
            "spoken_transcript": f"{scene_number}번 설명",
            "on_screen_text": [f"{scene_number}번 자막"],
            "display_script": f"{scene_number}번 설명",
            "transcript_availability": "PRESENT",
            "confidence": "OBSERVED",
            "notes": "",
        },
    }


def _sample_payload():
    return {
        "analysisVersion": "1.0",
        "videoTypeGuess": "레시피 숏폼",
        "hookSummary": "완성된 요리의 비주얼을 클로즈업하여 시선을 잡음",
        "editPace": "빠름",
        "subtitleStyleSummary": "중앙 정렬 흰색 자막",
        "narrationStyleSummary": "명확한 내레이션",
        "persuasionStructureSummary": "결과 -> 과정 -> 마무리",
        "targetAudienceGuess": "간편 레시피를 찾는 사용자",
        "directorComment": "첫 화면은 완성 라면을 들어 올리는 장면으로 결과를 먼저 보여줍니다. 조리 장면은 손동작과 자막이 함께 움직여 무음 시청자도 순서를 이해하게 만듭니다. 다음 기획에서는 결과 비주얼을 첫 컷에 두고, 과정은 행동 단위로 짧게 끊는 구조를 가져가야 합니다. 그대로 복제하면 안 되는 부분은 원본의 문구와 브랜드 노출이며, 새 소재의 실제 조리 근거로 바꿔야 합니다.",
        "adaptableElements": ["클로즈업"],
        "doNotCopyElements": ["브랜드 로고 과다 노출"],
        "benchmarkProfile": {
            "profile_summary": "라면 레시피 숏폼",
            "content_category": "푸드/레시피",
            "edit_pace": "빠름",
            "hook_summary": "완성 비주얼 훅",
            "editing_summary": "짧은 컷과 클로즈업 중심 편집",
            "subtitle_summary": "핵심 조리 포인트 중심 자막",
            "narration_summary": "조리 순서를 설명하는 내레이션",
            "narration_mode": "voiceover",
            "persuasion_structure": ["시각적 유혹", "단계 설명"],
            "target_audience_guess": "라면을 즐겨 먹는 사용자",
        },
        "benchmarkDna": {
            "hook_model": "비주얼 후킹",
            "cta_style": "implicit_closing",
            "story_arc": ["완성", "과정", "시식"],
            "transfer_notes": ["짧은 컷"],
        },
        "riskReport": {
            "do_not_copy": ["브랜드 로고"],
            "adaptation_risks": ["독창성 부족"],
        },
        "normalized_analysis_tabs": {
            "version": "1.0",
            "source": {
                "video": {"status": "active", "public_url": ""},
                "metadata": {
                    "title": "라면 맛있게 먹는 법",
                    "uploader": "알 수 없음",
                    "source_url": "",
                    "duration_sec": 13,
                    "platform_type": "short-form",
                    "thumbnail_url": "",
                    "view_count": 0,
                    "like_count": 0,
                    "comment_count": 0,
                },
            },
            "thumbnail": {
                "status": "analyzed",
                "imageUrl": "",
                "source": "video_frame",
                "mainText": "진짜 한번만",
                "textRatio": 0.1,
                "layoutComposition": "중앙 집중형",
                "ctrGrade": "A",
                "colors": ["빨간색", "흰색"],
                "facePresence": "none",
                "numberEmphasis": False,
                "emotionTrigger": "식욕 자극",
                "coreAnalysis": "첫 화면은 완성된 라면과 젓가락 동작을 중앙에 크게 둡니다. 사용자는 어떤 음식을 보게 될지 바로 이해하고, 붉은 음식 색과 흰 자막 대비로 클릭 판단을 빠르게 할 수 있습니다.",
                "evidence": ["화면 중앙에 라면 클로즈업이 크게 배치됨", "젓가락으로 면을 들어 올리는 손동작이 보임", "빨간 음식 색과 흰색 자막이 대비됨"],
                "visualElements": ["라면", "젓가락"],
            },
            "hook": {
                "status": "analyzed",
                "coreCard": {
                    "hookRange": "00:00-00:01",
                    "openingType": "비주얼 강조",
                    "emotionTrigger": "식욕",
                    "pacing": "빠름",
                },
                "insightBox": {
                    "viewerPositioning": "레시피를 따라 하고 싶은 시청자",
                    "visualHook": "라면을 들어 올리는 장면",
                    "firstSentence": "와, 진짜 한번만 이렇게 먹어보세요",
                },
                "coreAnalysis": "초반 1초에 완성된 라면을 먼저 보여줘 조리 과정을 기다릴 이유를 만듭니다. 첫 내레이션이 추천형 문장으로 붙어 화면의 음식 비주얼과 행동 요청이 동시에 전달됩니다.",
                "evidence": ["00:00에 라면을 들어 올리는 장면이 먼저 나옴", "첫 문장이 '와, 진짜 한번만 이렇게 먹어보세요'로 시작함", "음식이 화면 중앙에 크게 잡혀 결과물을 바로 보여줌"],
            },
            "structure": {
                "status": "analyzed",
                "overview": "완성 비주얼로 식욕을 먼저 자극한 뒤 조리 과정과 시식 보상으로 저장 행동을 유도하는 레시피 숏폼입니다.",
                "directorComment": "첫 화면은 완성 라면을 들어 올리는 장면으로 결과를 먼저 보여줍니다. 조리 장면은 손동작과 자막이 함께 움직여 무음 시청자도 순서를 이해하게 만듭니다. 다음 기획에서는 결과 비주얼을 첫 컷에 두고, 과정은 행동 단위로 짧게 끊는 구조를 가져가야 합니다. 그대로 복제하면 안 되는 부분은 원본의 문구와 브랜드 노출이며, 새 소재의 실제 조리 근거로 바꿔야 합니다.",
                "storyStructure": "결과 비주얼을 먼저 보여준 뒤 조리 행동을 압축하고 마지막 시식 반응으로 보상을 제공하는 구조입니다.",
                "storySegments": [],
                "editingPoints": "빠른 컷 전환",
                "editingDirections": [
                    {
                        "key": "visual_focus",
                        "title": "비주얼 강조",
                        "summary": "첫 장면에서 면을 들어 올리는 클로즈업을 크게 배치해 질감과 식욕 자극을 동시에 만듭니다.",
                    },
                    {
                        "key": "cut",
                        "title": "짧은 컷",
                        "summary": "재료 투입과 섞는 행동마다 컷을 짧게 끊어 조리 과정의 대기감을 줄이고 속도감을 유지합니다.",
                    },
                    {
                        "key": "graphic",
                        "title": "조리 자막",
                        "summary": "재료명과 행동 지시를 짧은 자막으로 고정해 소리를 끄고 봐도 레시피 순서를 따라가게 합니다.",
                    },
                    {
                        "key": "bgm",
                        "title": "내레이션 보조",
                        "summary": "보이스오버가 화면에서 벌어지는 조리 행동을 바로 설명해 장면 이해와 기대감을 동시에 보조합니다.",
                    },
                    {
                        "key": "camera",
                        "title": "중앙 클로즈업 구도",
                        "summary": "음식과 손동작을 화면 중앙에 크게 두어 조리 핵심을 놓치지 않게 만들고, 배경보다 재료 변화에 시선이 머물게 합니다.",
                    },
                ],
                "targetAudience": "라면을 즐겨 먹는 사용자",
                "targetAudienceKeywords": ["라면", "레시피"],
                "viralPoints": ["시각적 자극"],
                "viralPointCards": [
                    {
                        "title": "비주얼 후킹",
                        "summary": "첫 화면부터 라면을 들어 올리는 장면을 크게 보여줘 식욕 자극을 만들고, 조리 과정을 계속 보게 할 이유를 먼저 제공합니다.",
                        "mechanism": "시각 자극",
                        "evidence": "00:00 화면",
                    },
                    {
                        "title": "조리 과정 증명",
                        "summary": "재료를 넣고 섞는 행동을 화면으로 보여줘 따라 할 수 있다는 확신을 주고, 말뿐인 추천이 아니라 실제 가능한 조합으로 보이게 만듭니다.",
                    },
                    {
                        "title": "암시형 CTA",
                        "summary": "마지막 시식 장면과 추천 문장을 결합해 직접 요청 없이도 저장과 따라 하기 행동을 자연스럽게 떠올리게 만듭니다.",
                    },
                    {
                        "title": "무음 시청 대응",
                        "summary": "자막이 재료와 행동을 동시에 설명해 소리를 끈 상태에서도 핵심 조리 순서를 이해하게 만들고 저장 가치를 높입니다.",
                    },
                ],
                "trendContext": "초간단 레시피 숏폼은 짧은 시간 안에 완성 비주얼, 조리 과정, 시식 보상을 모두 보여줘 저장 가치를 만듭니다. 이 영상은 라면이라는 익숙한 소재에 새로운 조합을 더해 따라 하기 쉬운 실험처럼 보이게 만듭니다.",
                "ctaStrategy": "직접 요청보다 마지막 문장과 결과 장면으로 행동을 암시하는 CTA입니다. 시식 장면과 추천 멘트로 따라 하고 싶게 마무리하며, 레시피 저장 행동을 기대하게 만듭니다.",
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "scene_title": "완성 비주얼 도입",
                        "time_range": "00:00-00:01",
                        "scene_point": "완성된 라면을 들어 올리는 클로즈업으로 시작해 첫 화면부터 식욕을 자극합니다. 짧은 추천 내레이션이 붙어 시청자가 바로 조합의 결과를 궁금해하게 만듭니다.",
                        "why_it_works": "결과물을 먼저 보여주면 조리 과정을 기다릴 이유가 생깁니다. 실제 면의 질감과 클로즈업 구도가 보상 이미지를 먼저 제공해 초반 이탈을 줄이고 저장 욕구를 만듭니다.",
                        "transfer_note": "다음 기획에서도 결과 비주얼을 첫 컷에 크게 배치합니다.",
                        "duration_sec": 1,
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "visual_summary": "라면을 들어 올리는 장면",
                        "narration_excerpt": "와, 진짜 한번만 이렇게 먹어보세요",
                        "editing_takeaway": "빠른 컷 전환",
                        "scene_transcript": {
                            "spoken_transcript": "와, 진짜 한번만 이렇게 먹어보세요",
                            "on_screen_text": ["진짜 한번만"],
                            "display_script": "와, 진짜 한번만 이렇게 먹어보세요 / 진짜 한번만",
                            "transcript_availability": "PRESENT",
                            "confidence": "OBSERVED",
                            "notes": "",
                        },
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "proof_or_demo",
                        "scene_title": "조리 과정 증명",
                        "time_range": "00:01-00:10",
                        "scene_point": "재료를 넣고 섞는 과정을 클로즈업으로 보여주며, 자막과 내레이션이 조리 행동을 동시에 안내합니다. 이 구간은 따라 할 수 있다는 확신을 만드는 증명 구간입니다.",
                        "why_it_works": "말로만 설명하지 않고 실제 조리 행동을 보여줘 레시피의 실현 가능성을 증명합니다. 재료가 섞이는 화면 근거가 따라 하기 장벽을 낮춥니다.",
                        "transfer_note": "새 콘텐츠에서는 핵심 기능이나 방법을 실제 사용 장면으로 증명하는 구간으로 전환합니다.",
                        "duration_sec": 9,
                        "start_time_sec": 1,
                        "end_time_sec": 10,
                        "visual_summary": "재료를 넣고 섞는 장면",
                        "narration_excerpt": "면 삶는 동안 소스를 섞으세요",
                        "editing_takeaway": "행동 단위 컷 전환",
                        "scene_transcript": {
                            "spoken_transcript": "면 삶는 동안 소스를 섞으세요",
                            "on_screen_text": ["소스 섞기", "면 넣기"],
                            "display_script": "면 삶는 동안 소스를 섞으세요 / 소스 섞기 / 면 넣기",
                            "transcript_availability": "PRESENT",
                            "confidence": "OBSERVED",
                            "notes": "",
                        },
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "cta",
                        "scene_title": "시식과 마무리",
                        "time_range": "00:10-00:13",
                        "scene_point": "완성된 라면을 먹는 장면으로 마무리하고, 마지막 추천 문장으로 저장과 따라 하기 행동을 암시합니다.",
                        "why_it_works": "완성 비주얼과 시식 반응이 보상을 제공해 시청자가 직접 해보고 싶게 만듭니다. 마지막 추천 문장은 저장과 재시도 행동을 암시합니다.",
                        "transfer_note": "새 콘텐츠에서는 사용 후 결과와 기대 행동을 마지막 컷에 함께 배치합니다.",
                        "duration_sec": 3,
                        "start_time_sec": 10,
                        "end_time_sec": 13,
                        "visual_summary": "완성 라면 시식 장면",
                        "narration_excerpt": "저 앞으로 이렇게 먹으려고요",
                        "editing_takeaway": "결과 컷으로 마무리",
                        "scene_transcript": {
                            "spoken_transcript": "저 앞으로 이렇게 먹으려고요",
                            "on_screen_text": [],
                            "display_script": "저 앞으로 이렇게 먹으려고요",
                            "transcript_availability": "PRESENT",
                            "confidence": "OBSERVED",
                            "notes": "",
                        },
                    },
                ],
            },
        },
    }


if __name__ == "__main__":
    unittest.main()
