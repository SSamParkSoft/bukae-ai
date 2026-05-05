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
        self.assertIn("generation_validation_context", raw)
        self.assertEqual(raw["generation_validation_context"]["total_cuts"], 1)
        self.assertEqual(raw["token_probe"]["input_token_count"], 1959)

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
        "adaptableElements": ["클로즈업"],
        "doNotCopyElements": ["브랜드 로고 과다 노출"],
        "benchmarkProfile": {
            "profile_summary": "라면 레시피 숏폼",
            "content_category": "푸드/레시피",
            "edit_pace": "빠름",
            "hook_summary": "완성 비주얼 훅",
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
                "storyStructure": "결과 -> 과정 -> 마무리",
                "storySegments": [],
                "editingPoints": "빠른 컷 전환",
                "editingDirections": [
                    {
                        "key": "visual_focus",
                        "title": "비주얼 강조",
                        "summary": "음식 질감을 살리는 클로즈업",
                    }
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
