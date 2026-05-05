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
        self.assertIn("따라 하고 싶게", tabs["structure"]["ctaStrategy"])
        self.assertIn("평균 컷 길이", tabs["hook"]["evidence"][-1])
        self.assertEqual(tabs["structure"]["editingDirections"][0]["key"], "emphasis")
        self.assertEqual(tabs["structure"]["scenes"][0]["scene_role"], "hook")
        self.assertEqual(len(tabs["structure"]["viralPointCards"]), 3)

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
        self.assertEqual(raw["generation_validation_context"]["total_cuts"], 3)
        self.assertEqual(raw["scene_pacing_metrics"]["avg_cut_duration_sec"], 4.333)
        self.assertEqual(raw["scene_pacing_metrics"]["cut_density_per_10_sec"], 2.308)
        self.assertEqual(
            raw["normalized_analysis_tabs"]["structure"]["pacingMetrics"]["avgCutDurationSec"],
            4.333,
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

    def test_rejects_empty_cta_strategy_instead_of_fallback_success(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["ctaStrategy"] = ""

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "structure.ctaStrategy is required"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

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

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "editingDirections requires at least 4"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_hidden_detail_objects_are_not_required(self):
        payload = _sample_payload()
        structure = payload["normalized_analysis_tabs"]["structure"]
        for key in ("ctaAnalysis", "editingAnalysis", "subtitleAnalysis", "audioNarrationAnalysis"):
            structure.pop(key, None)

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertNotIn("ctaAnalysis", normalized["normalized_analysis_tabs"]["structure"])
        self.assertIn("따라 하고 싶게", normalized["normalized_analysis_tabs"]["structure"]["ctaStrategy"])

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

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")
        tabs = normalized["normalized_analysis_tabs"]

        self.assertEqual(tabs["thumbnail"]["emotionTrigger"], "호기심 자극")
        self.assertEqual(tabs["thumbnail"]["facePresence"], "없음")
        self.assertEqual(tabs["hook"]["coreCard"]["openingType"], "결과 선공개형")
        self.assertEqual(tabs["hook"]["coreCard"]["emotionTrigger"], "식욕 자극")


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
                        "summary": "첫 화면부터 라면을 보여줘 식욕 자극으로 이탈을 막습니다.",
                        "mechanism": "시각 자극",
                        "evidence": "00:00 화면",
                    },
                    {
                        "title": "조리 과정 증명",
                        "summary": "재료를 넣고 섞는 행동을 화면으로 보여줘 따라 할 수 있다는 확신을 줍니다.",
                    },
                    {
                        "title": "암시형 CTA",
                        "summary": "마지막 시식과 추천 문장으로 저장과 따라 하기 행동을 자연스럽게 유도합니다.",
                    },
                ],
                "trendContext": "초간단 레시피 숏폼",
                "ctaStrategy": "직접 요청보다 마지막 문장과 결과 장면으로 행동을 암시하는 CTA입니다. 시식 장면과 추천 멘트로 따라 하고 싶게 마무리하며, 레시피 저장 행동을 기대하게 만듭니다.",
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
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "proof_or_demo",
                        "time_range": "00:01-00:10",
                        "scene_point": "재료를 넣고 섞는 과정을 클로즈업으로 보여주며, 자막과 내레이션이 조리 행동을 동시에 안내합니다.",
                        "why_it_works": "말로만 설명하지 않고 실제 조리 행동을 보여줘 레시피의 실현 가능성을 증명합니다.",
                        "transfer_note": "상품 홍보에서는 핵심 기능을 실제 사용 장면으로 보여주는 구간으로 전환합니다.",
                        "duration_sec": 9,
                        "start_time_sec": 1,
                        "end_time_sec": 10,
                        "visual_summary": "재료를 넣고 섞는 장면",
                        "narration_excerpt": "면 삶는 동안 소스를 섞으세요",
                        "editing_takeaway": "행동 단위 컷 전환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "cta",
                        "time_range": "00:10-00:13",
                        "scene_point": "완성된 라면을 먹는 장면으로 마무리하고, 마지막 추천 문장으로 저장과 따라 하기 행동을 암시합니다.",
                        "why_it_works": "완성 비주얼과 시식 반응이 보상을 제공해 시청자가 직접 해보고 싶게 만듭니다.",
                        "transfer_note": "상품 홍보에서는 구매 후 얻게 되는 결과와 CTA를 함께 배치합니다.",
                        "duration_sec": 3,
                        "start_time_sec": 10,
                        "end_time_sec": 13,
                        "visual_summary": "완성 라면 시식 장면",
                        "narration_excerpt": "저 앞으로 이렇게 먹으려고요",
                        "editing_takeaway": "결과 컷으로 마무리",
                    },
                ],
            },
        },
    }


if __name__ == "__main__":
    unittest.main()
