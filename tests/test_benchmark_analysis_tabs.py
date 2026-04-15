import unittest

from src.pipeline.benchmark_analysis_tabs import build_normalized_analysis_tabs
from src.pipeline.downloader import SourceDownloadResult


class BenchmarkAnalysisTabsTest(unittest.TestCase):
    def test_build_normalized_analysis_tabs_exposes_four_frontend_tabs(self):
        tabs = build_normalized_analysis_tabs(
            source_metadata=SourceDownloadResult(
                source_url="https://www.instagram.com/reel/demo",
                platform_type="Instagram",
                local_video_path="/tmp/demo.mp4",
                thumbnail_url="https://cdn.example/original.jpg",
                like_count=100,
                comment_count=12,
                view_count=1000,
            ),
            source_asset={"status": "published", "public_url": "https://cdn.example/video.mp4"},
            thumbnail_asset={
                "status": "published",
                "source": "metadata_thumbnail",
                "public_url": "https://cdn.example/thumb.jpg",
                "dominant_colors": ["#111111", "#eeeeee"],
                "attempted_sources": ["ytdlp_thumbnail", "opengraph_image"],
                "fallback_used": False,
            },
            thumbnail_analysis={
                "status": "ready",
                "mainText": "썸네일 메인 카피",
                "textRatio": 0.31,
                "layoutComposition": "좌측 인물, 우측 큰 텍스트",
                "ctrGrade": "A",
                "facePresence": "있음",
                "numberEmphasis": False,
                "emotionTrigger": "호기심",
                "coreAnalysis": "썸네일 이미지 자체의 텍스트와 인물 대비가 강합니다.",
                "evidence": ["이미지에서 큰 흰색 텍스트가 보임"],
                "visualElements": ["인물", "큰 텍스트"],
            },
            benchmark_breakdown={
                "overview": {
                    "core_summary": "제품 문제를 빠르게 보여주는 숏폼",
                    "story_structure": "hook > problem > demo > cta",
                    "viral_elements": ["문제 제기"],
                },
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "visual_summary": "처음부터 문제 화면을 보여주는 장면",
                        "capture": {"public_url": "https://cdn.example/scene-1.jpg"},
                        "object_summary": "제품/핸드헬드 오브젝트는 1개 프레임에서 보이고 최대 비중은 0.32입니다.",
                    }
                ],
            },
            benchmark_profile={
                "hook_summary": "문제 제기형 훅",
                "edit_pace": "fast",
                "subtitle_density": "high",
                "target_audience_guess": "1인가구",
                "profile_summary": "빠른 문제 해결형 영상",
            },
            benchmark_dna={"hook_model": "문제 제기형 훅", "cta_style": "soft_engagement"},
            clip_classification={
                "clip_category": "상품홍보",
                "clip_frame_count": 6,
                "clip_evidence_summary": {
                    "dominant_label": "상품홍보",
                    "dominant_frame_count": 4,
                    "hook_frame_count": 2,
                    "scene_label_summaries": [
                        {
                            "scene_number": 1,
                            "dominant_label": "상품홍보",
                            "summary_line": "1번 씬은 대표 프레임 2장 중 2장이 '상품홍보'로 읽힙니다.",
                        }
                    ],
                    "visual_motif_clusters": [
                        {
                            "label": "상품홍보",
                            "frame_count": 4,
                        }
                    ],
                    "representative_frames": [
                        {"timestamp_sec": 0.6, "top_label": "상품홍보", "top_confidence": 0.91},
                    ],
                },
            },
            content_classification={"content_category": "상품홍보"},
            text_rhythm_metrics={"text_density_level": "high", "dominant_text_zone": "mid"},
            voice_style_metrics={"speech_rhythm_type": "dense"},
            hook_signal_metrics={"hook_window_sec": 3.0, "hook_cut_count": 2, "hook_avg_cut_duration_sec": 1.2},
            scene_pacing_metrics={"avg_cut_duration_sec": 1.8, "cut_density_per_10_sec": 5.5},
            face_presence={"face_appears_in_video": False},
            text_events=[
                {
                    "time_sec": 0.5,
                    "start_time_sec": 0.5,
                    "end_time_sec": 1.2,
                    "duration_sec": 0.7,
                    "text": "이거 아직도 불편하세요?",
                    "emphasis": "hook",
                    "occurrence_count": 2,
                    "area_ratio_max": 0.14,
                    "large_text": True,
                    "has_number": False,
                    "number_tokens": [],
                },
                {
                    "time_sec": 3.4,
                    "start_time_sec": 3.4,
                    "end_time_sec": 4.0,
                    "duration_sec": 0.6,
                    "text": "먼지통 원터치",
                    "emphasis": "body",
                    "occurrence_count": 1,
                    "area_ratio_max": 0.05,
                    "large_text": False,
                    "has_number": False,
                    "number_tokens": [],
                },
                {
                    "time_sec": 8.1,
                    "start_time_sec": 8.1,
                    "end_time_sec": 9.0,
                    "duration_sec": 0.9,
                    "text": "지금 30% 할인 확인",
                    "emphasis": "cta",
                    "occurrence_count": 2,
                    "area_ratio_max": 0.11,
                    "large_text": True,
                    "has_number": True,
                    "number_tokens": ["30%"],
                },
            ],
            transcript_segments=[{"start": 0.1, "end": 1.0, "text": "이거 아직도 불편하세요?"}],
        )

        self.assertEqual(tabs["version"], "benchmark_analysis_tabs.v1")
        self.assertEqual(tabs["thumbnail"]["imageUrl"], "https://cdn.example/thumb.jpg")
        self.assertEqual(tabs["thumbnail"]["mainText"], "썸네일 메인 카피")
        self.assertEqual(tabs["thumbnail"]["textRatio"], 0.31)
        self.assertEqual(tabs["thumbnail"]["facePresence"], "있음")
        self.assertEqual(tabs["thumbnail"]["source"], "metadata_thumbnail")
        self.assertEqual(tabs["thumbnail"]["attemptedSources"], ["ytdlp_thumbnail", "opengraph_image"])
        self.assertFalse(tabs["thumbnail"]["fallbackUsed"])
        self.assertNotIn("crossValidation", tabs["thumbnail"])
        self.assertEqual(tabs["hook"]["coreCard"]["openingType"], "문제 제기형 훅")
        self.assertNotIn("crossValidation", tabs["hook"])
        self.assertNotIn("comment", tabs)
        self.assertIn("훅 → 문제 제기 → 사용 장면/데모 → 행동 유도", tabs["structure"]["storyStructure"])
        self.assertIn("빠른 템포", tabs["structure"]["overview"])
        self.assertIn("높은 자막 밀도", tabs["structure"]["trendContext"])
        self.assertIn("초반 자막이 단독 훅 보조 역할", tabs["hook"]["coreAnalysis"])
        self.assertIn("화면 점유율은 최대 약 14.0%", tabs["hook"]["coreAnalysis"])
        self.assertIn("초반/전환 프레임 2장도 '상품홍보' 문법", tabs["hook"]["coreAnalysis"])
        self.assertIn("제품/핸드헬드 오브젝트는 1개 프레임", tabs["hook"]["coreAnalysis"])
        self.assertIn("초반 시각 문법: 상품홍보 반복 (2장)", tabs["hook"]["evidence"])
        self.assertIn("초반 오브젝트 신호: 제품/핸드헬드 오브젝트는 1개 프레임", tabs["hook"]["evidence"][-1])
        self.assertIn("초반 자막 이벤트: 1개", tabs["hook"]["evidence"])
        self.assertIn("초반에는 훅 자막 이벤트 1개", tabs["structure"]["overview"])
        self.assertIn("대형 자막 이벤트 2개", tabs["structure"]["overview"])
        self.assertIn("숫자 강조 자막 이벤트 1개", tabs["structure"]["overview"])
        self.assertIn("시각 프레임 기준으로는 '상품홍보' 문법이 우세합니다.", tabs["structure"]["overview"])
        self.assertIn("씬 단위로는 1개 구간 라벨이 정리되며", tabs["structure"]["overview"])
        self.assertIn("오브젝트 타임라인 기준", tabs["structure"]["overview"])
        self.assertIn("중반에는 설명/근거 자막 이벤트 1개", tabs["structure"]["editingPoints"])
        self.assertIn("자막 밀도 지표는 10초당", tabs["structure"]["editingPoints"])
        self.assertIn("대표 프레임 6장 중 4장이 같은 방향으로 수렴합니다.", tabs["structure"]["editingPoints"])
        self.assertIn("반복 모티프는 '상품홍보' 계열", tabs["structure"]["editingPoints"])
        self.assertIn("제품/핸드헬드 오브젝트는 1개 프레임", tabs["structure"]["editingPoints"])
        self.assertIn("마지막에는 CTA 자막 이벤트 1개", tabs["structure"]["trendContext"])
        self.assertTrue(any("시각 문법 반복" in point for point in tabs["structure"]["viralPoints"]))
        self.assertTrue(any("오브젝트 반복" in point for point in tabs["structure"]["viralPoints"]))
        self.assertIn("지금 30% 할인 확인", tabs["structure"]["ctaStrategy"])
        self.assertIn("숫자 강조가 포함됩니다", tabs["structure"]["ctaStrategy"])
        self.assertNotIn("hook > problem > demo > cta", tabs["structure"]["storyStructure"])
        self.assertEqual(tabs["structure"]["scenes"][0]["capture"]["public_url"], "https://cdn.example/scene-1.jpg")


if __name__ == "__main__":
    unittest.main()
