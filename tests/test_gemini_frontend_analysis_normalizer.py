import unittest

from src.platform.benchmark.normalizers.gemini_frontend_analysis import (
    GeminiFrontendAnalysisNormalizationError,
    build_gemini_direct_analysis_raw_payload,
    normalize_gemini_frontend_analysis,
)


class GeminiFrontendAnalysisNormalizerTest(unittest.TestCase):
    def test_normalizes_gemini_payload_to_existing_frontend_contract_values(self):
        payload = normalize_gemini_frontend_analysis(
            _sample_payload(),
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )

        tabs = payload["normalized_analysis_tabs"]
        self.assertEqual(tabs["version"], "benchmark_analysis_tabs.v1")
        self.assertEqual(tabs["source"]["metadata"]["source_url"], "https://www.youtube.com/shorts/ayRk_P7BMnM")
        self.assertEqual(tabs["source"]["metadata"]["platform_type"], "YOUTUBE")
        self.assertEqual(tabs["hook"]["coreCard"]["hookRange"], "0~1초")
        self.assertEqual(tabs["hook"]["coreCard"]["pacing"], "fast")
        self.assertEqual(payload["editPace"], "fast")
        self.assertEqual(payload["benchmarkProfile"]["edit_pace"], "fast")
        self.assertEqual(payload["benchmarkDna"]["cta_style"], "implicit_closing")
        self.assertEqual(tabs["structure"]["ctaAnalysis"]["type"], "implicit_closing")
        self.assertFalse(tabs["structure"]["ctaAnalysis"]["explicit"])
        self.assertIn("마지막 문장", tabs["structure"]["ctaStrategy"])
        self.assertEqual(tabs["structure"]["editingDirections"][0]["key"], "emphasis")
        self.assertEqual(tabs["structure"]["scenes"][0]["scene_role"], "hook")

    def test_builds_analysis_raw_payload_with_runtime_compatibility_keys(self):
        normalized = normalize_gemini_frontend_analysis(
            _sample_payload(),
            source_url="https://www.youtube.com/shorts/ayRk_P7BMnM",
        )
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
        self.assertNotIn("source_metadata", raw)
        self.assertNotIn("content_classification", raw)
        self.assertNotIn("benchmark_profile", raw)
        self.assertNotIn("benchmark_dna", raw)
        self.assertNotIn("risk_report", raw)
        self.assertNotIn("gemini_direct_frontend_analysis", raw)
        self.assertNotIn("normalized_analysis_tabs", raw["skeleton_data"])
        self.assertNotIn("analysis_evidence_summary", raw["skeleton_data"])
        self.assertNotIn("scene_pacing_metrics", raw["skeleton_data"])
        self.assertEqual(raw["generation_validation_context"]["total_cuts"], 1)
        self.assertEqual(raw["scene_pacing_metrics"]["avg_cut_duration_sec"], 13.0)
        self.assertEqual(raw["scene_pacing_metrics"]["cut_density_per_10_sec"], 0.769)
        self.assertEqual(
            raw["normalized_analysis_tabs"]["structure"]["pacingMetrics"]["avgCutDurationSec"],
            13.0,
        )
        self.assertIn("hook_summary", raw["analysis_evidence_summary"])
        self.assertEqual(raw["token_probe"]["input_token_count"], 1959)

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

    def test_rejects_unknown_cta_type_instead_of_fallback_success(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["ctaAnalysis"]["type"] = "maybe"

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "unsupported ctaAnalysis.type"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_unknown_pacing_instead_of_fallback_success(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"] = "알 수 없음"

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "unsupported pacing value"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_translates_known_english_display_labels_to_korean(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["thumbnail"]["emotionTrigger"] = "Curiosity"
        payload["normalized_analysis_tabs"]["thumbnail"]["facePresence"] = "None"
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["openingType"] = "Result-First"
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["emotionTrigger"] = "Appetite"
        payload["normalized_analysis_tabs"]["structure"]["audioNarrationAnalysis"]["mode"] = "Voiceover"
        payload["normalized_analysis_tabs"]["structure"]["audioNarrationAnalysis"]["pace"] = "Fast"
        payload["normalized_analysis_tabs"]["structure"]["audioNarrationAnalysis"]["tone"] = "Energetic"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")
        tabs = normalized["normalized_analysis_tabs"]

        self.assertEqual(tabs["thumbnail"]["emotionTrigger"], "호기심 자극")
        self.assertEqual(tabs["thumbnail"]["facePresence"], "없음")
        self.assertEqual(tabs["hook"]["coreCard"]["openingType"], "결과 선공개형")
        self.assertEqual(tabs["hook"]["coreCard"]["emotionTrigger"], "식욕 자극")
        self.assertEqual(tabs["structure"]["audioNarrationAnalysis"]["mode"], "빠른 설명형 내레이션")
        self.assertEqual(tabs["structure"]["audioNarrationAnalysis"]["pace"], "빠른 전개")
        self.assertEqual(tabs["structure"]["audioNarrationAnalysis"]["tone"], "활기찬 추천 톤")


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
        "directorComment": "첫 화면의 완성 비주얼로 시선을 잡고, 곧바로 조리 과정과 시식 장면으로 이어가 따라 하고 싶은 욕구를 만드는 레시피형 구조입니다.",
        "analysisEvidenceSummary": {
            "headline": "완성 비주얼과 조리 과정을 압축해 따라 하고 싶은 욕구를 만드는 영상",
            "hook_summary": "첫 화면에서 라면을 들어 올리는 클로즈업으로 식욕을 자극합니다.",
            "editing_summary": "짧은 컷과 클로즈업 중심 구도로 조리 과정을 빠르게 이해시킵니다.",
            "subtitle_summary": "핵심 조리 포인트를 짧은 자막으로 고정해 무음 시청자도 흐름을 따라가게 합니다.",
            "audio_summary": "내레이션은 조리 행동을 설명하는 역할로 화면 이해를 보조합니다.",
            "proof_summary": "조리 과정과 완성 비주얼이 레시피의 실현 가능성을 증명합니다.",
            "cta_summary": "마지막 문장으로 직접 요청 대신 따라 하고 싶은 행동을 암시합니다.",
            "key_points": ["완성 비주얼 훅", "조리 과정 증명", "암시형 CTA"],
        },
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
                "coreAnalysis": "완성된 라면 비주얼을 강조",
                "evidence": ["라면 클로즈업"],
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
                "coreAnalysis": "시각적 자극으로 호기심을 유발",
                "evidence": ["라면을 들어 올리는 화면"],
            },
            "structure": {
                "status": "analyzed",
                "overview": "라면을 더 맛있게 먹는 간단한 레시피",
                "directorComment": "첫 화면의 완성 비주얼로 시선을 잡고, 곧바로 조리 과정과 시식 장면으로 이어가 따라 하고 싶은 욕구를 만드는 레시피형 구조입니다.",
                "storyStructure": "결과 -> 과정 -> 마무리",
                "storySegments": [],
                "editingPoints": "빠른 컷 전환",
                "editingAnalysis": {
                    "cutRhythm": "짧은 컷으로 조리 단계를 압축해 지루한 대기 시간을 줄입니다.",
                    "cameraComposition": "음식이 화면 중앙에 크게 보이는 클로즈업 구도로 질감을 강조합니다.",
                    "visualFocus": "면과 소스가 섞이는 행동을 가까이 보여줘 레시피의 핵심을 시각화합니다.",
                    "transitionStyle": "완성 비주얼에서 조리 과정으로 빠르게 넘어가 기대와 설명을 연결합니다.",
                    "evidence": ["00:00 라면 클로즈업", "조리 과정 연속 컷"],
                },
                "subtitleAnalysis": {
                    "style": "짧은 조리 지시형 자막으로 화면 행동을 바로 이해시키는 방식입니다.",
                    "density": "짧은 러닝타임 안에 핵심 단어를 반복해 정보 밀도를 높입니다.",
                    "placement": "음식 비주얼을 가리지 않는 위치에 조리 포인트를 배치합니다.",
                    "emphasisMethod": "재료와 행동 단어를 짧게 끊어 읽히도록 강조합니다.",
                    "evidence": ["진짜 한번만", "조리 단계 자막"],
                },
                "audioNarrationAnalysis": {
                    "mode": "voiceover",
                    "pace": "화면 행동을 따라가는 빠른 설명형 속도입니다.",
                    "tone": "따라 해보라고 권하는 친근한 추천형 말투입니다.",
                    "speechRole": "조리 순서와 맛의 기대감을 설명해 화면 이해를 보조합니다.",
                    "soundOrBgmRole": "음식 조리 장면의 리듬을 해치지 않는 보조적 역할입니다.",
                    "evidence": ["와, 진짜 한번만 이렇게 먹어보세요"],
                },
                "editingDirections": [
                    {
                        "key": "visual_focus",
                        "title": "비주얼 강조",
                        "summary": "음식 질감을 살리는 클로즈업",
                    },
                    {
                        "key": "cut",
                        "title": "짧은 컷",
                        "summary": "조리 단계를 빠르게 압축해 보여줌",
                    },
                    {
                        "key": "graphic",
                        "title": "조리 자막",
                        "summary": "재료와 행동을 짧은 자막으로 고정",
                    },
                    {
                        "key": "bgm",
                        "title": "내레이션 보조",
                        "summary": "화면 행동을 설명하는 보이스오버 사용",
                    },
                ],
                "targetAudience": "라면을 즐겨 먹는 사용자",
                "targetAudienceKeywords": ["라면", "레시피"],
                "viralPoints": ["시각적 자극"],
                "viralPointCards": [
                    {
                        "title": "비주얼 후킹",
                        "summary": "첫 화면부터 라면을 보여줌",
                        "mechanism": "시각 자극",
                        "evidence": "00:00 화면",
                    }
                ],
                "trendContext": "초간단 레시피 숏폼",
                "ctaStrategy": "implicit_closing",
                "ctaAnalysis": {
                    "type": "implicit_closing",
                    "explicit": False,
                    "observedText": ["저 앞으로 이렇게 먹으려고요"],
                    "summary": "직접 요청 대신 따라 하고 싶게 마무리함",
                    "recommendedAction": "레시피 저장 유도",
                    "evidence": ["저 앞으로 이렇게 먹으려고요"],
                },
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "time_range": "00:00-00:01",
                        "scene_point": "비주얼 강조",
                        "why_it_works": "시각적 자극",
                        "transfer_note": "클로즈업 활용",
                        "duration_sec": 1,
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "visual_summary": "라면을 들어 올리는 장면",
                        "narration_excerpt": "와, 진짜 한번만 이렇게 먹어보세요",
                        "editing_takeaway": "빠른 컷 전환",
                    }
                ],
            },
        },
    }


if __name__ == "__main__":
    unittest.main()
