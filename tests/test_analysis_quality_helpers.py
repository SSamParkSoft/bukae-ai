import unittest

from src.pipeline.analysis_quality import (
    build_benchmark_profile,
    build_hook_signal_metrics,
    build_scene_pacing_metrics,
    build_sequence_pattern_metrics,
    summarize_analysis_evidence,
    build_text_rhythm_metrics,
    build_voice_style_metrics,
    build_windowed_hook_metrics,
    infer_face_presence,
)
from src.engine.vision.content_classifier import classify_content_category


class AnalysisQualityHelpersTest(unittest.TestCase):
    def test_build_scene_pacing_metrics_returns_expected_ratios(self):
        cuts = [
            {"start_time_sec": 0.0, "end_time_sec": 0.8, "duration_sec": 0.8},
            {"start_time_sec": 0.8, "end_time_sec": 1.7, "duration_sec": 0.9},
            {"start_time_sec": 3.2, "end_time_sec": 5.2, "duration_sec": 2.0},
        ]

        metrics = build_scene_pacing_metrics(cuts)

        self.assertEqual(metrics["hook_cut_count_first_3_sec"], 2)
        self.assertEqual(metrics["hook_cut_density_per_3_sec"], 0.667)
        self.assertEqual(metrics["avg_cut_duration_sec"], 1.233)
        self.assertEqual(metrics["cut_density_per_10_sec"], 5.769)

    def test_content_classifier_uses_ocr_texts_when_transcript_is_empty(self):
        result = classify_content_category(
            transcript_preview="",
            ocr_texts=["메이크업 꿀팁", "스킨케어 루틴", "beauty tutorial"],
        )

        self.assertEqual(result["content_category"], "뷰티·패션")
        self.assertGreater(result["category_confidence"], 0.0)
        self.assertEqual(result["signal_sources"], ["ocr"])
        self.assertIn("메이크업", result["matched_ocr_keywords"])

    def test_content_classifier_applies_clip_signal_to_final_score(self):
        result = classify_content_category(
            transcript_preview="오늘은 솔랭 이야기",
            ocr_texts=[],
            clip_category="게임",
            clip_confidence=0.9,
        )

        self.assertEqual(result["content_category"], "게임")
        self.assertIn("clip", result["signal_sources"])
        self.assertGreater(result["clip_boost"], 0.0)

    def test_content_classifier_prefers_strong_concert_clip_over_generic_promo_keywords(self):
        result = classify_content_category(
            transcript_preview="추천 링크는 댓글 확인",
            ocr_texts=[],
            clip_category="콘서트·공연",
            clip_confidence=0.93,
        )

        self.assertEqual(result["content_category"], "콘서트·공연")
        self.assertIn("clip", result["signal_sources"])
        self.assertGreater(result["clip_boost"], 2.0)

    def test_content_classifier_does_not_treat_short_ascii_substring_as_sports_signal(self):
        result = classify_content_category(
            transcript_preview="전직 대통령 연설 하이라이트와 supporters 반응",
            ocr_texts=["다시 출마할까요?"],
            clip_category="콘서트·공연",
            clip_confidence=0.7,
        )

        self.assertNotEqual(result["content_category"], "스포츠·운동")
        self.assertNotIn("pt", result["detected_keywords"])

    def test_build_hook_signal_metrics_reflects_fast_hook_and_speech(self):
        metrics = build_hook_signal_metrics(
            cuts=[
                {"start_time_sec": 0.0, "duration_sec": 0.7},
                {"start_time_sec": 0.7, "duration_sec": 0.8},
                {"start_time_sec": 2.1, "duration_sec": 0.6},
                {"start_time_sec": 4.0, "duration_sec": 1.4},
            ],
            speech_intervals=[
                {"start": 0.2, "end": 1.1},
                {"start": 1.6, "end": 2.8},
            ],
        )

        self.assertEqual(metrics["hook_cut_count"], 3)
        self.assertEqual(metrics["hook_avg_cut_duration_sec"], 0.7)
        self.assertEqual(metrics["hook_speech_coverage_ratio"], 0.7)
        self.assertTrue(metrics["hook_is_fast_paced"])

    def test_infer_face_presence_uses_persistence_and_peak_ratio(self):
        present, evidence = infer_face_presence(
            {
                "person_ratio": 0.01,
                "person_detected_frame_ratio": 0.2,
                "max_person_ratio": 0.05,
            }
        )

        self.assertTrue(present)
        self.assertEqual(evidence["person_detected_frame_ratio"], 0.2)

    def test_infer_face_presence_returns_false_for_sparse_noise(self):
        present, evidence = infer_face_presence(
            {
                "person_ratio": 0.005,
                "person_detected_frame_ratio": 0.05,
                "max_person_ratio": 0.02,
            }
        )

        self.assertFalse(present)
        self.assertEqual(evidence["avg_person_ratio"], 0.005)

    def test_build_sequence_pattern_metrics_returns_temporal_ratios(self):
        metrics = build_sequence_pattern_metrics(
            [
                {"duration_sec": 0.6},
                {"duration_sec": 0.9},
                {"duration_sec": 2.8},
                {"duration_sec": 3.1},
            ]
        )

        self.assertEqual(metrics["micro_cut_ratio"], 0.5)
        self.assertEqual(metrics["long_take_ratio"], 0.5)
        self.assertGreater(metrics["cut_duration_stddev_sec"], 0.0)
        self.assertGreater(metrics["pace_change_score"], 0.0)

    def test_build_text_rhythm_metrics_returns_density_and_zone(self):
        metrics = build_text_rhythm_metrics(
            ["초특가 한정 세일", "오늘만 할인", "링크 클릭"],
            top_ratio=0.2,
            mid_ratio=0.1,
            bottom_ratio=0.7,
            total_detected_texts=9,
        )

        self.assertEqual(metrics["dominant_text_zone"], "bottom")
        self.assertEqual(metrics["text_density_level"], "medium")
        self.assertGreater(metrics["avg_text_length"], 0.0)

    def test_build_text_rhythm_metrics_uses_event_density_and_screen_pressure(self):
        metrics = build_text_rhythm_metrics(
            ["짧은 문구"],
            top_ratio=0.0,
            mid_ratio=1.0,
            bottom_ratio=0.0,
            total_detected_texts=1,
            text_events=[
                {
                    "text": "50% 할인",
                    "time_sec": 0.2,
                    "end_time_sec": 0.7,
                    "duration_sec": 0.5,
                    "area_ratio_max": 0.18,
                    "area_ratio_avg": 0.14,
                    "large_text": True,
                    "has_number": True,
                },
                {
                    "text": "오늘만",
                    "time_sec": 1.0,
                    "end_time_sec": 1.4,
                    "duration_sec": 0.4,
                    "area_ratio_max": 0.12,
                    "area_ratio_avg": 0.1,
                    "large_text": True,
                },
            ],
        )

        self.assertEqual(metrics["text_density_level"], "high")
        self.assertEqual(metrics["text_event_count"], 2)
        self.assertGreater(metrics["text_event_density_per_10_sec"], 4.0)
        self.assertEqual(metrics["max_text_area_ratio"], 0.18)
        self.assertEqual(metrics["large_text_event_ratio"], 1.0)
        self.assertEqual(metrics["number_emphasis_ratio"], 0.5)

    def test_build_voice_style_metrics_returns_rhythm_summary(self):
        metrics = build_voice_style_metrics(
            [{"start": 0.2, "end": 1.1}, {"start": 1.4, "end": 2.6}],
            cps=6.2,
            silence_ratio=0.18,
            avg_segment_duration_sec=1.2,
            voice_type="human_voice",
        )

        self.assertEqual(metrics["voice_type"], "human_voice")
        self.assertEqual(metrics["speech_interval_count"], 2)
        self.assertEqual(metrics["speech_rhythm_type"], "dense")
        self.assertEqual(metrics["speech_onset_sec"], 0.2)

    def test_build_windowed_hook_metrics_returns_multi_window_summary(self):
        metrics = build_windowed_hook_metrics(
            cuts=[
                {"start_time_sec": 0.0, "duration_sec": 0.5},
                {"start_time_sec": 1.2, "duration_sec": 0.7},
                {"start_time_sec": 4.1, "duration_sec": 1.0},
            ],
            speech_intervals=[
                {"start": 0.1, "end": 0.9},
                {"start": 2.0, "end": 2.8},
            ],
            detected_texts=["한정 특가", "오늘만"],
        )

        self.assertIn("first_1_sec", metrics)
        self.assertIn("first_3_sec", metrics)
        self.assertIn("first_5_sec", metrics)
        self.assertEqual(metrics["first_5_sec"]["text_hint_count"], 2)

    def test_build_benchmark_profile_summarizes_cluster(self):
        profile = build_benchmark_profile(
            {
                "content_category": "게임",
            },
            {
                "hook_cut_density_per_3_sec": 1.4,
                "cut_density_per_10_sec": 6.0,
            },
            {
                "micro_cut_ratio": 0.6,
                "long_take_ratio": 0.1,
            },
            {
                "text_density_level": "high",
                "dominant_text_zone": "bottom",
            },
            {
                "speech_rhythm_type": "dense",
            },
            {
                "face_appears_in_video": False,
            },
        )

        self.assertEqual(profile["pacing_cluster"], "fast_hook")
        self.assertEqual(profile["subtitle_cluster"], "text_driven")
        self.assertEqual(profile["narration_cluster"], "dense_voiceover")
        self.assertIn("게임", profile["benchmark_cluster"])

    def test_summarize_analysis_evidence_returns_human_readable_lines(self):
        summary = summarize_analysis_evidence(
            {
                "benchmark_profile": {
                    "benchmark_cluster": "게임::fast_hook",
                    "profile_summary": "게임 기반 빠른 훅 영상",
                    "recommended_focus_points": ["hook_density=1.4"],
                },
                "hook_signal_metrics": {"hook_cut_count": 3},
                "text_rhythm_metrics": {"text_density_level": "high"},
                "voice_style_metrics": {"speech_rhythm_type": "dense"},
                "content_classification": {"content_category": "게임"},
                "clip_classification": {
                    "clip_category": "게임",
                    "clip_confidence": 0.8123,
                    "clip_evidence_summary": {
                        "summary_line": "대표 프레임 6장 중 4장이 '게임'으로 수렴했습니다.",
                    },
                },
                "benchmark_breakdown": {
                    "scene_evidence": [
                        {
                            "scene_number": 1,
                            "object_summary": "인물은 1개 프레임에서 보이고 최대 화면 비중은 0.25입니다.",
                        }
                    ]
                },
                "audio_metrics": {
                    "text_events": [
                        {
                            "text": "지금 확인",
                            "emphasis": "hook",
                            "area_ratio_max": 0.12,
                            "large_text": True,
                        },
                        {"text": "핵심 설명", "emphasis": "body"},
                        {
                            "text": "지금 30% 구매",
                            "emphasis": "cta",
                            "has_number": True,
                            "number_tokens": ["30%"],
                        },
                    ]
                },
            }
        )

        self.assertEqual(summary["headline"], "게임 기반 빠른 훅 영상")
        self.assertIn("콘텐츠 카테고리: 게임", summary["summary_lines"])
        self.assertIn("시각 프레임 분류: 게임 (0.8123)", summary["summary_lines"])
        self.assertIn("초반 훅 자막 이벤트: 1개", summary["summary_lines"])
        self.assertTrue(any("대형 자막 이벤트: 1개" in line for line in summary["summary_lines"]))
        self.assertTrue(any("숫자 강조 자막 이벤트: 1개" in line for line in summary["summary_lines"]))
        self.assertTrue(any("오브젝트 타임라인 근거: 1번 씬: 인물은 1개 프레임" in line for line in summary["summary_lines"]))
        self.assertIn("대표 훅 자막은 '지금 확인'입니다.", summary["key_points"])
        self.assertEqual(summary["visual_summary"], "대표 프레임 6장 중 4장이 '게임'으로 수렴했습니다.")
        self.assertIn("인물은 1개 프레임", summary["object_summary"])
        self.assertEqual(summary["text_area_summary"]["number_tokens"], ["30%"])
        self.assertIn("지금 30% 구매", summary["cta_summary"])


if __name__ == "__main__":
    unittest.main()
