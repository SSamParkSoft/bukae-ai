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
        self.assertEqual(len(tabs["structure"]["viralPointCards"]), 4)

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

    def test_rejects_unknown_pacing_instead_of_fallback_success(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["hook"]["coreCard"]["pacing"] = "알 수 없음"

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "unsupported pacing value"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_generic_scene_point_without_observed_evidence(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][0][
            "scene_point"
        ] = "초반에 관심을 끌고 이후 내용을 보게 만드는 구간입니다. 전체 전개의 시작 역할을 하며 시청 지속을 유도합니다."

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "scene_point requires observed"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_problem_setup_without_actual_problem_signal(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_role"] = "problem_setup"

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "problem_setup scene_role requires"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_accepts_problem_setup_when_actual_problem_signal_exists(self):
        payload = _sample_payload()
        scene = payload["normalized_analysis_tabs"]["structure"]["scenes"][1]
        scene["scene_role"] = "problem_setup"
        scene[
            "scene_point"
        ] = "기존 방식으로는 면이 쉽게 불어 맛이 흐려지는 문제를 자막과 팬 화면으로 먼저 보여줍니다. 이 구간은 뒤의 조리법이 필요한 이유를 만들기 위한 문제 제기입니다."
        scene[
            "why_it_works"
        ] = "시청자가 겪는 불편을 먼저 확인시키면 뒤에 나오는 조리 행동이 해결책처럼 보입니다. 실제 팬 화면과 문제 자막이 함께 나오기 때문에 공감과 시청 지속을 유도합니다."
        scene["visual_summary"] = "불은 면과 팬 화면 위에 문제 자막이 함께 보이는 장면"

        normalized = normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

        self.assertEqual(normalized["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_role"], "problem_setup")

    def test_rejects_viral_point_without_observed_evidence(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["viralPointCards"][0][
            "summary"
        ] = "시청자의 보상 심리를 자극하고 다음 내용을 더 보고 싶게 만드는 구조입니다. 전체 전개에서 기대감과 행동 욕구를 높이는 역할을 합니다."

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "viralPointCards.summary requires observed"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_cta_strategy_without_expected_action(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"][
            "ctaStrategy"
        ] = "마지막 장면과 문구로 행동을 암시하는 CTA입니다. 결과 화면이 자연스럽게 마무리되고 시청 지속을 보상합니다. 직접 요청은 없지만 구체 행동은 말하지 않습니다."

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "ctaStrategy requires expected viewer action"):
            normalize_gemini_frontend_analysis(payload, source_url="https://www.youtube.com/shorts/demo")

    def test_rejects_editing_directions_without_required_coverage(self):
        payload = _sample_payload()
        payload["normalized_analysis_tabs"]["structure"]["editingDirections"] = [
            {
                "key": "cut",
                "title": "컷 리듬",
                "summary": "재료 투입과 섞는 장면마다 컷을 짧게 끊어 화면 변화와 시청 지속을 함께 만드는 편집입니다.",
            },
            {
                "key": "graphic",
                "title": "자막",
                "summary": "화면 중앙 자막이 재료와 행동을 짧게 고정해 무음 시청자도 순서를 끝까지 따라가게 합니다.",
            },
            {
                "key": "camera",
                "title": "카메라",
                "summary": "음식을 화면 중앙 클로즈업으로 보여줘 조리 행동과 결과 비주얼에 시선을 묶습니다.",
            },
            {
                "key": "emphasis",
                "title": "강조",
                "summary": "완성 비주얼과 재료 대비를 강조해 첫 장면과 마지막 장면의 보상감을 더 크게 높입니다.",
            },
            {
                "key": "color",
                "title": "색 대비",
                "summary": "밝은 재료와 진한 소스 색을 대비시켜 화면 안에서 핵심 음식이 먼저 보이게 합니다.",
            },
        ]

        with self.assertRaisesRegex(GeminiFrontendAnalysisNormalizationError, "editingDirections missing coverage: audio"):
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
        "directorComment": "첫 화면의 완성 비주얼로 시선을 잡고, 곧바로 조리 과정과 시식 장면으로 이어가 따라 하고 싶은 욕구를 만드는 레시피형 구조입니다. 조리 장면은 화면 행동과 자막이 함께 움직여 무음 시청자도 이해할 수 있고, 마지막 시식은 저장과 따라 하기 행동을 자연스럽게 유도합니다.",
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
                "overview": "완성 비주얼로 식욕을 먼저 자극한 뒤 조리 과정과 시식 보상으로 저장 행동을 유도하는 레시피 숏폼입니다.",
                "directorComment": "첫 화면의 완성 비주얼로 시선을 잡고, 곧바로 조리 과정과 시식 장면으로 이어가 따라 하고 싶은 욕구를 만드는 레시피형 구조입니다. 조리 장면은 화면 행동과 자막이 함께 움직여 무음 시청자도 이해할 수 있고, 마지막 시식은 저장과 따라 하기 행동을 자연스럽게 유도합니다.",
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
                        "summary": "음식과 손동작을 화면 중앙에 크게 두어 조리 핵심을 놓치지 않게 만들고 시선을 분산시키지 않습니다.",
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
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "proof_or_demo",
                        "time_range": "00:01-00:10",
                        "scene_point": "재료를 넣고 섞는 과정을 클로즈업으로 보여주며, 자막과 내레이션이 조리 행동을 동시에 안내합니다.",
                        "why_it_works": "말로만 설명하지 않고 실제 조리 행동을 보여줘 레시피의 실현 가능성을 증명합니다. 재료가 섞이는 화면 근거가 따라 하기 장벽을 낮춥니다.",
                        "transfer_note": "새 콘텐츠에서는 핵심 기능이나 방법을 실제 사용 장면으로 증명하는 구간으로 전환합니다.",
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
                        "why_it_works": "완성 비주얼과 시식 반응이 보상을 제공해 시청자가 직접 해보고 싶게 만듭니다. 마지막 추천 문장은 저장과 재시도 행동을 암시합니다.",
                        "transfer_note": "새 콘텐츠에서는 사용 후 결과와 기대 행동을 마지막 컷에 함께 배치합니다.",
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
