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
            content_classification={"content_category": "상품홍보"},
            text_rhythm_metrics={"text_density_level": "high", "dominant_text_zone": "mid"},
            voice_style_metrics={"speech_rhythm_type": "dense"},
            hook_signal_metrics={"hook_window_sec": 3.0, "hook_cut_count": 2, "hook_avg_cut_duration_sec": 1.2},
            scene_pacing_metrics={"avg_cut_duration_sec": 1.8, "cut_density_per_10_sec": 5.5},
            face_presence={"face_appears_in_video": False},
            text_events=[{"time_sec": 0.5, "text": "이거 아직도 불편하세요?"}],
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
        self.assertEqual(tabs["hook"]["coreCard"]["openingType"], "문제 제기형 훅")
        self.assertEqual(tabs["comment"]["status"], "preparing")
        self.assertEqual(tabs["comment"]["availableMetrics"]["commentCount"], 12)
        self.assertEqual(tabs["structure"]["scenes"][0]["capture"]["public_url"], "https://cdn.example/scene-1.jpg")


if __name__ == "__main__":
    unittest.main()
