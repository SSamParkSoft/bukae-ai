import unittest

from src.pipeline.benchmark_analysis_tabs import (
    build_normalized_analysis_tabs,
    enrich_normalized_tabs_with_deep_dive_audience,
    enrich_normalized_tabs_with_deep_dive_viral_points,
)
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
        self.assertEqual([item["title"] for item in tabs["structure"]["editingDirections"]], ["컷", "그래픽", "BGM", "강조"])
        self.assertEqual(tabs["structure"]["storySegments"][0]["label"], "HOOK")
        self.assertIn("1인가구", tabs["structure"]["targetAudienceKeywords"])
        self.assertIn("마지막에는 CTA 자막 이벤트 1개", tabs["structure"]["trendContext"])
        self.assertTrue(any("시각 문법 반복" in point for point in tabs["structure"]["viralPoints"]))
        self.assertTrue(any("오브젝트 반복" in point for point in tabs["structure"]["viralPoints"]))
        self.assertIn("지금 30% 할인 확인", tabs["structure"]["ctaStrategy"])
        self.assertIn("숫자 강조가 포함됩니다", tabs["structure"]["ctaStrategy"])
        self.assertNotIn("hook > problem > demo > cta", tabs["structure"]["storyStructure"])
        self.assertEqual(tabs["structure"]["scenes"][0]["capture"]["public_url"], "https://cdn.example/scene-1.jpg")
        self.assertTrue(tabs["structure"]["ctaAnalysis"]["explicit"])
        self.assertEqual(tabs["structure"]["ctaAnalysis"]["type"], "visit_or_purchase")

    def test_structure_tab_compacts_repeated_scene_roles_for_frontend(self):
        scenes = [
            {"scene_role": "hook", "start_time_sec": 0.0, "end_time_sec": 2.0, "scene_point": "TOP2 메시지로 시선 고정"},
            {"scene_role": "problem", "start_time_sec": 2.0, "end_time_sec": 4.0, "scene_point": "나팔바지 문제 제기"},
            {"scene_role": "problem", "start_time_sec": 4.0, "end_time_sec": 6.0, "scene_point": "짧은 기장 문제 반복"},
            {"scene_role": "problem", "start_time_sec": 6.0, "end_time_sec": 8.0, "scene_point": "과거 유행 회상"},
            {"scene_role": "proof", "start_time_sec": 8.0, "end_time_sec": 12.0, "scene_point": "긴 기장 예시"},
            {"scene_role": "proof", "start_time_sec": 12.0, "end_time_sec": 16.0, "scene_point": "넉넉한 핏 데모"},
            {"scene_role": "payoff", "start_time_sec": 16.0, "end_time_sec": 20.0, "scene_point": "올해 트렌드 설명"},
            {"scene_role": "cta", "start_time_sec": 20.0, "end_time_sec": 22.0, "scene_point": "청바지를 풀어 입으라는 행동 유도"},
        ]
        tabs = build_normalized_analysis_tabs(
            source_metadata=SourceDownloadResult(
                source_url="https://www.youtube.com/shorts/demo",
                platform_type="YouTube",
                local_video_path="/tmp/demo.mp4",
            ),
            source_asset={},
            thumbnail_asset={},
            thumbnail_analysis={},
            benchmark_breakdown={
                "overview": {"story_structure": "hook > problem > demo > proof > payoff > cta"},
                "scenes": scenes,
            },
            benchmark_profile={"edit_pace": "fast", "subtitle_density": "high"},
            benchmark_dna={},
            clip_classification={},
            content_classification={"content_category": "information"},
            text_rhythm_metrics={"text_density_level": "high"},
            voice_style_metrics={"speech_rhythm_type": "dense"},
            hook_signal_metrics={},
            scene_pacing_metrics={"avg_cut_duration_sec": 1.4, "cut_density_per_10_sec": 7.0},
            face_presence={},
            text_events=[],
            transcript_segments=[],
        )

        segments = tabs["structure"]["storySegments"]
        self.assertEqual([segment["label"] for segment in segments], ["HOOK", "PROBLEM", "PROOF", "PAYOFF", "CTA"])
        self.assertEqual(segments[1]["sceneCount"], 3)
        self.assertEqual(segments[1]["startSec"], 2.0)
        self.assertEqual(segments[1]["endSec"], 8.0)
        self.assertIn("3개 장면", segments[1]["summary"])
        self.assertEqual(len(tabs["structure"]["scenes"]), len(segments))
        self.assertEqual(len(tabs["structure"]["rawScenes"]), len(scenes))
        self.assertEqual([item["key"] for item in tabs["structure"]["editingDirections"]], ["cut", "graphic", "bgm", "emphasis"])

    def test_food_structure_uses_compact_user_segments_and_implicit_cta(self):
        scenes = [
            {
                "scene_number": 1,
                "scene_role": "hook",
                "start_time_sec": 0.0,
                "end_time_sec": 1.87,
                "scene_point": "진짜 한번만 메시지로 시선을 고정",
                "subtitle_texts": ["진짜 한번만"],
            },
            {
                "scene_number": 2,
                "scene_role": "problem_setup",
                "start_time_sec": 1.87,
                "end_time_sec": 2.67,
                "scene_point": "노른자와 마요네즈를 섞는 조리 준비",
                "subtitle_texts": ["면 삶는 동안 노른자"],
            },
            {
                "scene_number": 3,
                "scene_role": "problem_setup",
                "start_time_sec": 2.67,
                "end_time_sec": 4.03,
                "scene_point": "소스를 넣고 섞는 조리 준비",
                "subtitle_texts": ["마요네즈 한 큰술"],
            },
            {
                "scene_number": 4,
                "scene_role": "proof_or_demo",
                "start_time_sec": 4.03,
                "end_time_sec": 8.33,
                "scene_point": "소스와 면을 섞는 과정",
                "subtitle_texts": ["섞으세요"],
            },
            {
                "scene_number": 5,
                "scene_role": "payoff",
                "start_time_sec": 8.33,
                "end_time_sec": 12.6,
                "scene_point": "완성 풍미를 보여주는 결과 구간",
                "subtitle_texts": ["풍미가"],
            },
            {
                "scene_number": 6,
                "scene_role": "cta",
                "start_time_sec": 12.6,
                "end_time_sec": 13.83,
                "scene_point": "저 앞으로 이렇게 먹으려고요하",
                "narration_summary": "저 앞으로 이렇게 먹으려고요",
                "subtitle_texts": ["이렇계 먹으려고요하"],
            },
        ]
        tabs = build_normalized_analysis_tabs(
            source_metadata=SourceDownloadResult(
                source_url="https://www.youtube.com/shorts/food",
                platform_type="YouTube",
                local_video_path="/tmp/food.mp4",
            ),
            source_asset={},
            thumbnail_asset={},
            thumbnail_analysis={},
            benchmark_breakdown={
                "overview": {"story_structure": "hook > process > payoff > closing"},
                "scenes": scenes,
            },
            benchmark_profile={"edit_pace": "fast", "subtitle_density": "high"},
            benchmark_dna={"cta_style": "soft_engagement"},
            clip_classification={},
            content_classification={"content_category": "음식·먹방"},
            text_rhythm_metrics={"text_density_level": "high"},
            voice_style_metrics={"speech_rhythm_type": "dense"},
            hook_signal_metrics={},
            scene_pacing_metrics={"avg_cut_duration_sec": 1.1, "cut_density_per_10_sec": 8.6},
            face_presence={},
            text_events=[
                {
                    "time_sec": 13.2,
                    "start_time_sec": 13.2,
                    "end_time_sec": 13.2,
                    "duration_sec": 0.0,
                    "text": "이렇계 먹으려고요하",
                    "emphasis": "cta",
                }
            ],
            transcript_segments=[
                {"start": 12.7, "end": 13.6, "text": "저 앞으로 이렇게 먹으려고요"}
            ],
        )

        display_scenes = tabs["structure"]["scenes"]
        self.assertLessEqual(len(display_scenes), 5)
        self.assertNotIn("problem_setup", [scene["scene_role"] for scene in display_scenes])
        self.assertEqual(len(tabs["structure"]["rawScenes"]), len(scenes))
        self.assertFalse(tabs["structure"]["ctaAnalysis"]["explicit"])
        self.assertEqual(tabs["structure"]["ctaAnalysis"]["type"], "implicit_closing")
        self.assertIn("명시적 구매/댓글/저장 요청은 약합니다", tabs["structure"]["ctaStrategy"])
        self.assertNotIn("'이렇계 먹으려고요하' 문구", tabs["structure"]["ctaStrategy"])

    def test_enrich_normalized_tabs_uses_deep_dive_audience_for_structure_tab(self):
        tabs = {
            "version": "benchmark_analysis_tabs.v1",
            "structure": {
                "targetAudience": "기존 타겟 문장",
                "targetAudienceKeywords": ["기존"],
            },
        }
        enriched = enrich_normalized_tabs_with_deep_dive_audience(
            tabs,
            {
                "intrinsic_analysis": {
                    "target_audience_profile": "올해 청바지 핏 트렌드를 빠르게 이해하고 기존 코디 습관을 업데이트하려는 20~30대 패션 관심층",
                    "target_audience_keywords": ["20~30대", "패션 관심층", "청바지 핏 고민", "트렌드 업데이트"],
                }
            },
        )

        self.assertEqual(
            enriched["structure"]["targetAudience"],
            "올해 청바지 핏 트렌드를 빠르게 이해하고 기존 코디 습관을 업데이트하려는 20~30대 패션 관심층에게 가장 잘 맞는 숏폼입니다.",
        )
        self.assertEqual(
            enriched["structure"]["targetAudienceKeywords"],
            ["20~30대", "패션 관심층", "청바지 핏 고민", "트렌드 업데이트"],
        )

    def test_enrich_normalized_tabs_uses_deep_dive_viral_cards_for_structure_tab(self):
        tabs = {
            "version": "benchmark_analysis_tabs.v1",
            "structure": {
                "viralPoints": ["문제 제기: 기존 규칙 기반 포인트"],
            },
        }
        enriched = enrich_normalized_tabs_with_deep_dive_viral_points(
            tabs,
            {
                "intrinsic_analysis": {
                    "viral_point_cards": [
                        {
                            "title": "자기 점검 훅",
                            "mechanism": "내 상황에 해당되는지 확인하려는 자기진단 욕구",
                            "summary": "시청자가 자신의 청바지 핏과 비교하게 만들어 이탈을 늦춥니다.",
                            "evidence": "초반 TOP2와 나팔바지 키워드를 반복 노출합니다.",
                        }
                    ],
                }
            },
        )

        self.assertEqual(enriched["structure"]["viralPointCards"][0]["title"], "자기 점검 훅")
        self.assertIn("자기진단 욕구", enriched["structure"]["viralPointCards"][0]["mechanism"])
        self.assertEqual(
            enriched["structure"]["viralPoints"],
            ["자기 점검 훅: 시청자가 자신의 청바지 핏과 비교하게 만들어 이탈을 늦춥니다."],
        )


if __name__ == "__main__":
    unittest.main()
