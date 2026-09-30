import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from src.platform.generation.generation_llm_guide import (
    GenerationGuideLLMError,
    _build_generation_context_dump,
    _build_generation_context_dump_v2,
    _build_reference_template_contract,
    _build_reference_transfer_contract,
    _normalize_llm_guide,
    _response_schema,
    build_llm_filming_guide,
)
from src.platform.generation.generation_artifacts import build_script_markdown
from src.platform.generation.generation_runtime import render_generation_result_async as build_generation_result_async
from src.utils.settings import settings


def _llm_response() -> dict:
    return {
        "hook_strategy": "완성 비주얼 선공개",
        "viral_point": "3분 안에 완성되는 마라샹궈 비주얼",
        "benchmark_rationale": "레퍼런스의 결과 선공개와 리액션 구조를 3분 레시피로 전이",
        "camera_guide": {
            "primary_angle": "팬과 완성 접시 클로즈업",
            "movement": "빠른 하드컷",
            "face_instruction": "얼굴 대신 손과 한입 리액션 중심",
        },
        "layout_guide": {
            "subtitle_zone": "상단 안전영역",
            "text_density": "짧은 키워드 자막",
        },
        "differentiation": {
            "inspired_from_reference": "완성 비주얼을 먼저 보여주는 구조",
            "unique_to_creator": "냉동재료로 3분 만에 볶는 마라샹궈",
            "target_audience": "요리 시간이 부족한 사람",
            "core_message": "간편하지만 파는 맛처럼 진한 마라샹궈",
            "cta": "저장하고 오늘 저녁에 따라 하기",
        },
        "delivery_strategy": {
            "visual_motif": "빨간 소스와 팬의 지글거림",
            "transition_motif": "재료 투입마다 하드컷",
            "retention_devices": ["3분 타이머", "완성 비주얼"],
            "performance_notes": ["젓가락으로 들어 올리는 장면은 1초 이상 유지"],
            "subtitle_keywords": ["3분컷", "냉동재료", "마라샹궈"],
            "proof_bridge_lines": ["팬에 붓고 볶기만 하면 됩니다"],
            "cta_close_variants": ["저장하고 오늘 해보기"],
            "tone_anchors": ["빠르게", "맛있게"],
            "execution_guardrails": ["레퍼런스 문구 복제 금지"],
        },
        "duration_check": {
            "max_duration_sec": 30,
            "scene_duration_sum_sec": 21,
            "scene_count": 5,
            "coverage_complete": True,
            "reasoning": "5개 씬, 21초 안에 완성 훅, 간편함 증명, 맛 증명, 저장 CTA가 모두 전달되어 30초를 채우지 않았습니다.",
        },
        "scenes": [
            {
                "beat_id": "scene_1_result_hook",
                "scene_role": "결과 선공개",
                "role_purpose": "초반 이탈 방지",
                "duration_sec": 3.0,
                "shot_type": "익스트림 클로즈업",
                "camera_action": "젓가락으로 완성된 마라샹궈를 들어 올림",
                "subject": "완성된 마라샹궈를 젓가락으로 들어 올리는 클로즈업",
                "narration": "냉동재료로 이 비주얼, 3분이면 충분합니다.",
                "subtitle_text": "3분 컷 마라샹궈",
                "transition": "hard_cut",
                "reference_dimensions": ["hook"],
                "proof_insertion": "",
                "must_show": ["완성 비주얼", "3분 타이머"],
                "must_say": ["3분이면 충분합니다"],
                "emotion_target": "식욕",
                "retention_trigger": "완성샷 선공개",
                "proof_requirement": "",
                "forbidden_moves": ["레퍼런스 문구 복제 금지"],
                "line_budget_chars": 42,
                "subtitle_budget_chars": 24,
                "scene_emphasis": "완성 비주얼",
                "planning_rationale": "레퍼런스의 완성샷 선공개와 사용자 입력의 3분 레시피를 결합합니다.",
                "reference_mapping": "결과 먼저 보여주는 구조를 마라샹궈 완성샷으로 변환합니다.",
                "director_note": "첫 컷은 음식 질감이 보이도록 접시를 화면 중앙에 둡니다.",
            },
            {
                "beat_id": "scene_2_prep",
                "scene_role": "간편함 증명",
                "role_purpose": "기존 방식 대비 간편함 제시",
                "duration_sec": 4.0,
                "shot_type": "클로즈업",
                "camera_action": "냉동재료를 팬에 바로 붓는 손동작",
                "subject": "냉동재료를 팬에 바로 붓고 볶기 시작하는 장면",
                "narration": "손질 없이 팬에 붓고 볶기만 하면 됩니다.",
                "subtitle_text": "손질 없이 바로 팬으로",
                "transition": "hard_cut",
                "reference_dimensions": ["demo"],
                "proof_insertion": "냉동재료 투입",
                "must_show": ["냉동재료", "팬", "볶는 손동작"],
                "must_say": ["손질 없이"],
                "emotion_target": "납득",
                "retention_trigger": "과정 압축",
                "proof_requirement": "냉동재료를 실제로 보여줄 것",
                "forbidden_moves": ["긴 설명 금지"],
                "line_budget_chars": 42,
                "subtitle_budget_chars": 24,
                "scene_emphasis": "간편함",
                "planning_rationale": "사용자가 입력한 냉동재료와 간편함을 실제 조리 행동으로 보여줍니다.",
                "reference_mapping": "레퍼런스의 빠른 데모 구조를 재료 투입 컷으로 변환합니다.",
                "director_note": "봉지에서 팬으로 바로 들어가는 동작을 끊지 말고 보여줍니다.",
            },
            {
                "beat_id": "scene_3_proof",
                "scene_role": "소스 증명",
                "role_purpose": "맛의 근거를 시각적으로 제시",
                "duration_sec": 5.0,
                "shot_type": "클로즈업",
                "camera_action": "소스가 재료에 코팅되는 팬을 클로즈업",
                "subject": "소스가 재료에 코팅되는 팬 클로즈업",
                "narration": "핵심은 간편한데도 파는 맛처럼 진하게 올라오는 소스입니다.",
                "subtitle_text": "3분인데 맛은 진하게",
                "transition": "hard_cut",
                "reference_dimensions": ["proof"],
                "proof_insertion": "소스 코팅 클로즈업",
                "must_show": ["소스 코팅", "팬", "재료 질감"],
                "must_say": ["파는 맛처럼"],
                "emotion_target": "신뢰",
                "retention_trigger": "질감 클로즈업",
                "proof_requirement": "소스가 실제로 코팅되는 장면",
                "forbidden_moves": ["근거 없는 과장 금지"],
                "line_budget_chars": 46,
                "subtitle_budget_chars": 24,
                "scene_emphasis": "소스 질감 증명",
                "planning_rationale": "레퍼런스의 증명 구간은 말보다 화면 근거로 설득력을 만듭니다. 사용자 입력의 간편하지만 진한 맛이라는 메시지를 소스 코팅 클로즈업으로 반영합니다. 이 scene은 맛 주장을 실제 조리 화면으로 뒷받침하는 역할을 합니다.",
                "reference_mapping": "레퍼런스의 제품 근거 클로즈업을 소스가 재료에 붙는 팬 클로즈업으로 전이합니다.",
                "director_note": "팬을 화면 중앙에 두고 소스가 재료 표면에 붙는 순간을 5초 안에 보여주세요. 자막은 하단 안전영역에 고정하고, 불필요한 손동작이나 긴 팬 이동은 넣지 마세요.",
            },
            {
                "beat_id": "scene_4_reaction",
                "scene_role": "리액션 증명",
                "role_purpose": "직접 먹는 반응으로 신뢰 확보",
                "duration_sec": 5.0,
                "shot_type": "미디엄 클로즈업",
                "camera_action": "한입 먹고 손짓으로 감탄하는 리액션",
                "subject": "한입 먹고 감탄하는 손짓 리액션",
                "narration": "한입 먹으면 배달 생각이 바로 줄어듭니다.",
                "subtitle_text": "배달 대신 이 한입",
                "transition": "hard_cut",
                "reference_dimensions": ["payoff"],
                "proof_insertion": "먹고 감탄하는 리액션",
                "must_show": ["한입 리액션", "젓가락", "완성 음식"],
                "must_say": ["배달 대신"],
                "emotion_target": "식욕",
                "retention_trigger": "리액션",
                "proof_requirement": "직접 먹는 반응",
                "forbidden_moves": ["과장된 표정 연기 금지"],
                "line_budget_chars": 42,
                "subtitle_budget_chars": 22,
                "scene_emphasis": "맛 payoff",
                "planning_rationale": "레퍼런스의 payoff는 결과를 체감하는 반응으로 시청자의 납득을 만듭니다. 사용자 입력의 파는 맛 같은 만족감을 실제 한입 반응으로 바꿔 보여줍니다. 이 scene은 조리 증명 뒤 감정적 확신을 붙이는 역할을 합니다.",
                "reference_mapping": "시식 반응 구조를 직접 먹고 감탄하는 손짓 리액션으로 전이합니다.",
                "director_note": "음식을 입에 넣은 뒤 1초 안에 고개 끄덕임이나 엄지 손짓을 보여주세요. 얼굴 노출이 부담되면 입 아래와 손만 잡고, 다음 컷은 완성 접시로 하드컷 전환하세요.",
            },
            {
                "beat_id": "scene_5_cta",
                "scene_role": "저장 유도",
                "role_purpose": "행동 유도",
                "duration_sec": 4.0,
                "shot_type": "미디엄 클로즈업",
                "camera_action": "완성 접시를 고정하고 저장 자막을 올림",
                "subject": "완성 접시와 저장하고 오늘 저녁에 따라 하기 자막",
                "narration": "오늘 저녁 메뉴로 저장해두세요.",
                "subtitle_text": "저장하고 오늘 해보기",
                "transition": "hold",
                "reference_dimensions": ["cta"],
                "proof_insertion": "",
                "must_show": ["완성 접시", "저장 CTA"],
                "must_say": ["저장"],
                "emotion_target": "즉시 행동",
                "retention_trigger": "저장 유도",
                "proof_requirement": "",
                "forbidden_moves": ["모호한 CTA 금지"],
                "line_budget_chars": 38,
                "subtitle_budget_chars": 22,
                "scene_emphasis": "CTA",
                "planning_rationale": "사용자의 저장 CTA를 레퍼런스의 암시형 마무리 구조로 닫습니다.",
                "reference_mapping": "직접 구독 요청 대신 따라 하고 싶게 만드는 저장 유도로 변환합니다.",
                "director_note": "마지막 1초는 자막과 완성 접시가 동시에 보이게 유지합니다.",
            },
        ],
    }


class GenerationLLMGuideTest(unittest.TestCase):
    def test_generation_prompt_requires_deep_rationale_and_directing(self):
        prompt = Path("src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml").read_text(encoding="utf-8")

        self.assertIn("planning_rationale은 반드시 3문장 이상", prompt)
        self.assertIn("레퍼런스에서 관찰한 구조/장면/편집/CTA", prompt)
        self.assertIn("사용자 입력 또는 PT1/PT2 답변", prompt)
        self.assertIn("director_note에는 아래 요소 중 최소 5개", prompt)
        self.assertIn("CTA는 단순 행동명으로 끝내지 말고", prompt)
        self.assertIn("target_duration_sec는 최종 영상의 최대 길이", prompt)
        self.assertIn("duration_check.scene_duration_sum_sec는 실제 scenes[].duration_sec 합계", prompt)
        self.assertIn("reference_template_contract.mode가 `reference_template`", prompt)
        self.assertIn("shot_type은 촬영 용어만 쓰지 말고", prompt)

    def test_reference_template_contract_compacts_generation_payload_for_llm(self):
        contract = _build_reference_template_contract(
            {
                "referenceTemplatePreparationId": "prep-1",
                "displayFrameworkSummary": {"sceneCount": 1},
                "slots": [{"slotId": "slot_1", "value": "새 훅", "originalText": "원본 훅"}],
                "sourceMappings": [{"slotId": "slot_1", "sceneId": "scene_1"}],
                "generationContext": {"sceneOutline": [{"sceneId": "scene_1", "spokenTranscript": "원본 훅"}]},
            }
        )

        self.assertEqual(contract["mode"], "reference_template")
        self.assertEqual(contract["preparation_id"], "prep-1")
        self.assertEqual(contract["slots"][0]["value"], "새 훅")

    def test_reference_template_contract_uses_adapted_scenes_as_source_of_truth(self):
        contract = _build_reference_template_contract(
            {
                "referenceTemplatePreparationId": "prep-1",
                "adaptedScenes": [
                    {
                        "sceneNumber": 1,
                        "sceneCore": "갑질 시작",
                        "referenceScript": "5만 2천원 나오셨습니다.",
                        "finalScript": "신발 수선비 5만원입니다.",
                        "visualReference": {
                            "subjectFocus": "손님과 직원",
                            "avoidCopyingSpecifics": ["순옥이"],
                        },
                    }
                ],
                "slots": [{"slotId": "legacy", "value": "쓰면 안 됨"}],
                "sourceMappings": [{"slotId": "legacy"}],
            }
        )

        self.assertEqual(contract["mode"], "reference_template")
        self.assertIn("adapted_scenes", contract)
        self.assertNotIn("slots", contract)
        self.assertNotIn("source_mappings", contract)
        self.assertTrue(any("Do not use replacementDirectives" in rule for rule in contract["strict_rules"]))

    def test_reference_template_contract_describes_visual_reference_as_filming_pattern_only(self):
        reference_template = {
            "adaptedScenes": [
                {
                    "sceneNumber": 1,
                    "sceneCore": "질문으로 훅을 만든다",
                    "finalScript": "오늘 바로 고칠 수 있나요?",
                    "visualReference": {
                        "subjectFocus": "말하는 인물",
                        "shotComposition": "정면 투샷",
                        "cameraDistance": "미디엄 샷",
                        "cameraMovement": "짧은 반응 컷",
                        "keyAction": "질문 후 반응",
                        "pacingNote": "빠른 컷",
                        "avoidCopyingSpecifics": ["순옥이"],
                    },
                }
            ]
        }

        contract = _build_reference_template_contract(reference_template)

        self.assertEqual(contract["mode"], "reference_template")
        self.assertIn("visualReference is a filming-pattern hint", contract["instruction"])
        self.assertTrue(any("Do not treat visualReference as source content" in rule for rule in contract["strict_rules"]))

    def test_generation_context_dump_includes_coverage_and_visible_field_contracts(self):
        dump = _build_generation_context_dump(
            context={
                "projectBrief": {
                    "hook_direction": "퍽퍽한 닭가슴살의 불편함",
                    "core_message": "가성비와 품질",
                    "cta_direction": "상세페이지에서 혜택 확인하기",
                    "target_audience": "식단 관리가 귀찮은 직장인",
                },
                "productFactSheet": {
                    "product_name": "에리카 닭가슴살",
                    "core_benefits": ["30종류 맛"],
                    "price_or_offer": "저렴함",
                    "proof_points": ["단면의 촉촉함"],
                },
                "benchmarkProfile": {"structure_summary": "상하 2분할 리액션 구조"},
            },
            validation_context={"total_cuts": 5},
            strategy_context={
                "filled_slots": {
                    "story_direction": "결과 먼저 보여주기",
                    "proof_source": "단면의 촉촉함을 보여주는 클로즈업",
                },
                "product_facts": {},
            },
            benchmark_breakdown={"scenes": [{"role": "hook", "description": "리액션과 완성 비주얼"}]},
            seed_guide={"meta": {"target_duration_sec": 30}, "scenes": [{"subject": "seed"}]},
        )

        coverage = dump["user_input_coverage_requirements"]
        self.assertEqual(coverage["product_name"], "에리카 닭가슴살")
        self.assertIn("30종류 맛", coverage["core_features_or_benefits"])
        self.assertEqual(coverage["proof_source"], "단면의 촉촉함을 보여주는 클로즈업")
        self.assertIn("planning_rationale", dump["visible_field_contract"])
        self.assertIn("촬영자가 바로 이해할 수 있게 풀어서", dump["visible_field_contract"]["shot_type"])
        self.assertIn("reference_transfer_requirements", dump)

    def test_reference_transfer_contract_includes_exact_ordered_mapping_sequence(self):
        contract = _build_reference_transfer_contract(
            {
                "reference_usage_mode": "structure_transfer",
                "reference_timeline": [{"scene_number": 1}, {"scene_number": 2}],
                "silent_gap_beats": [
                    {
                        "beat_id": "silent_gap_after_scene_1",
                        "from_scene_number": 1,
                        "to_scene_number": 2,
                    }
                ],
            },
            {"silent_gap_strategy": "무음 유지"},
        )

        self.assertEqual(contract["required_total_scene_count"], 3)
        self.assertEqual(
            contract["required_ordered_mapping_sequence"],
            [
                {"type": "reference_scene", "scene_number": 1},
                {
                    "type": "silent_gap",
                    "beat_id": "silent_gap_after_scene_1",
                    "from_scene_number": 1,
                    "to_scene_number": 2,
                    "narration_rule": "empty_unless_silent_gap_strategy_requests_voiceover",
                },
                {"type": "reference_scene", "scene_number": 2},
            ],
        )
        self.assertEqual(contract["silent_gap_strategy"], "무음 유지")

    def test_generation_context_dump_v2_removes_duplicates_and_preserves_user_inputs(self):
        scenes = [
            {
                "time_range": f"00:{index:02d}-00:{index + 1:02d}",
                "role": "증명/데모" if index else "훅",
                "description": f"레퍼런스 장면 {index} 설명 " * 20,
                "evidence": f"레퍼런스 근거 {index} " * 20,
            }
            for index in range(12)
        ]
        storyboard = [
            {
                "beat_id": f"beat_{index}",
                "beat_goal": f"목표 {index}",
                "visual_intent": f"비주얼 {index}",
                "spoken_intent": f"멘트 {index}",
                "subtitle_intent": f"자막 {index}",
            }
            for index in range(10)
        ]

        dump = _build_generation_context_dump_v2(
            context={
                "projectBrief": {
                    "hook_direction": "완성된 마라탕 비주얼 선공개",
                    "story_direction": "결과 먼저 보여주고 과정 설명",
                    "core_message": "5분 만에 전문점 맛",
                    "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                    "target_audience": "배달비가 부담스러운 자취생",
                    "storyboard_rewrite_plan": storyboard,
                    "script_blueprint": {"beat_script_outline": storyboard, "cta_variants": ["저장하고 따라 하기"]},
                    "filming_guide_blueprint": {"must_capture_shots": ["완성 비주얼", "소스 투입"]},
                },
                "productFactSheet": {
                    "product_name": "5분 마라탕 레시피",
                    "core_benefits": ["간편함", "짧은 조리 시간"],
                    "proof_points": ["완성된 비주얼"],
                    "cta_goal": "저장",
                },
                "canonicalSlotState": {
                    "filled_slots": {
                        "promotion_subject_type": "recipe",
                        "promotion_subject_reason": "레시피 홍보",
                        "proof_source": "완성된 비주얼",
                    },
                    "slot_readiness": {"proof_source": {"reason": "길게 반복되는 readiness 설명"}},
                    "priority_slots": ["core_subject", "proof_source"],
                },
                "benchmarkProfile": {"structure_summary": "결과 선공개 후 빠른 조리 데모"},
                "benchmarkDna": {"cta": "저장 유도"},
                "analysisRawPayload": {
                    "thumbnail": {"mainText": "이거 미치는 맛"},
                    "hook": {"coreAnalysis": "완성 비주얼로 초반 고정"},
                    "structure": {"ctaStrategy": "저장 유도"},
                },
            },
            validation_context={"total_cuts": 12, "target_duration_sec": 30, "face_exposure_plan": "얼굴 포함 직접 출연"},
            strategy_context={
                "filled_slots": {"core_message": "5분 만에 전문점 맛"},
                "product_facts": {"promotion_subject_type": "recipe", "product_name": "5분 마라탕 레시피"},
            },
            benchmark_breakdown={
                "overview": {"summary": "레퍼런스 요약"},
                "scenes": scenes,
                "scene_evidence": scenes,
            },
            seed_guide={
                "meta": {
                    "target_duration_sec": 45,
                    "target_duration_min_sec": 30,
                    "target_duration_range_label": "30~45초",
                },
                "scenes": [{"subject": "seed"}],
            },
        )

        self.assertEqual(dump["prompt_budget_version"], "2026.05.generation-context-v2")
        self.assertIn("user_answer_pack", dump)
        self.assertIn("reference_video_pack", dump)
        self.assertNotIn("benchmark_breakdown", dump)
        self.assertNotIn("project_brief", dump)
        self.assertNotIn("canonical_slot_state", dump)
        self.assertNotIn("reference_transfer_requirements", dump)
        self.assertEqual(dump["user_answer_pack"]["promotion_subject_type"], "recipe")
        self.assertEqual(dump["user_answer_pack"]["coverage_requirements"]["product_name"], "5분 마라탕 레시피")
        duration_contract = dump["generation_contract"]["duration_contract"]
        self.assertEqual(duration_contract["min_duration_sec"], 30)
        self.assertEqual(duration_contract["max_duration_sec"], 45)
        self.assertIn("simple", duration_contract["recommended_scene_count_by_density"])
        self.assertGreaterEqual(sum(duration_contract["valid_examples"][0]), 30)
        self.assertLessEqual(sum(duration_contract["valid_examples"][0]), 45)
        self.assertLessEqual(len(dump["reference_video_pack"]["story_beats"]), 8)
        self.assertLessEqual(len(dump["reference_video_pack"]["evidence_beats"]), 6)
        self.assertLessEqual(len(dump["planning_pack"]["planning_blueprint"]["storyboard_rewrite_plan"]), 8)

    def test_normalize_llm_guide_keeps_llm_scene_roles_and_non_even_durations(self):
        guide = _normalize_llm_guide(
            response=_llm_response(),
            seed_guide={
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 4,
                },
                "camera_guide": {},
                "layout_guide": {},
                "differentiation": {},
                "delivery_strategy": {},
                "scenes": [],
            },
            max_duration_sec=30,
        )

        scenes = guide["scenes"]
        self.assertEqual([scene["scene_role"] for scene in scenes], ["결과 선공개", "간편함 증명", "소스 증명", "리액션 증명", "저장 유도"])
        self.assertEqual([scene["duration_sec"] for scene in scenes], [3.0, 4.0, 5.0, 5.0, 4.0])
        self.assertEqual(guide["duration_check"]["scene_duration_sum_sec"], 21.0)
        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 5)
        self.assertNotIn("기존 방식의 번거로움 지적", scenes[0]["subject"])

    def test_normalize_llm_guide_rejects_below_selected_duration_range(self):
        response = _llm_response()
        response["duration_check"]["max_duration_sec"] = 45

        with self.assertRaisesRegex(GenerationGuideLLMError, "below requested range"):
            _normalize_llm_guide(
                response=response,
                seed_guide={
                    "meta": {"target_duration_sec": 45, "target_duration_min_sec": 30},
                    "production_specs": {},
                    "scenes": [],
                },
                max_duration_sec=45,
                min_duration_sec=30,
            )

    def test_normalize_llm_guide_rejects_duration_over_max(self):
        response = _llm_response()
        response["scenes"][0]["duration_sec"] = 30
        response["duration_check"]["scene_duration_sum_sec"] = 48
        with self.assertRaises(GenerationGuideLLMError):
            _normalize_llm_guide(
                response=response,
                seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
                max_duration_sec=30,
            )

    def test_normalize_llm_guide_rejects_duration_check_mismatch(self):
        response = _llm_response()
        response["duration_check"]["scene_duration_sum_sec"] = 30
        with self.assertRaises(GenerationGuideLLMError):
            _normalize_llm_guide(
                response=response,
                seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
                max_duration_sec=30,
            )

    def test_normalize_llm_guide_rejects_incomplete_duration_coverage(self):
        response = _llm_response()
        response["duration_check"]["coverage_complete"] = False
        with self.assertRaises(GenerationGuideLLMError):
            _normalize_llm_guide(
                response=response,
                seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
                max_duration_sec=30,
            )

    def test_normalize_llm_guide_rejects_english_subject(self):
        response = _llm_response()
        response["scenes"][0]["subject"] = "Disheveled creator looking at a failed morning planner and snack wrappers"

        with self.assertRaisesRegex(GenerationGuideLLMError, r"scenes\[1\]\.subject"):
            _normalize_llm_guide(
                response=response,
                seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
                max_duration_sec=30,
            )

    def test_normalize_llm_guide_rejects_english_director_note(self):
        response = _llm_response()
        response["scenes"][0]["director_note"] = (
            "Frame the shot tightly on the creator's face and use natural indoor lighting."
        )

        with self.assertRaisesRegex(GenerationGuideLLMError, r"scenes\[1\]\.director_note"):
            _normalize_llm_guide(
                response=response,
                seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
                max_duration_sec=30,
            )

    def test_normalize_llm_guide_allows_korean_with_technical_tokens(self):
        response = _llm_response()
        response["scenes"][0]["subject"] = "iPhone 화면과 USB-C 케이블을 제품 옆에 놓는 클로즈업"
        response["scenes"][0]["director_note"] = (
            "AI TTS는 낮은 톤으로 두고 BGM은 1초 뒤부터 낮게 깔아 주세요. "
            "참고 URL은 https://example.com 입니다."
        )

        guide = _normalize_llm_guide(
            response=response,
            seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
            max_duration_sec=30,
        )

        self.assertIn("USB-C", guide["scenes"][0]["subject"])
        self.assertIn("AI TTS", guide["scenes"][0]["director_note"])

    def test_response_schema_requires_duration_check(self):
        schema = _response_schema()

        self.assertIn("duration_check", schema["required"])
        self.assertEqual(schema["properties"]["duration_check"]["type"], "object")
        self.assertIn("scene_duration_sum_sec", schema["properties"]["duration_check"]["required"])
        self.assertEqual(schema["properties"]["scenes"]["items"]["properties"]["duration_sec"]["maximum"], 8.0)

    def test_build_llm_filming_guide_uses_structured_prompt_response(self):
        async def run_test():
            with patch(
                "src.platform.generation.generation_llm_guide.llm_client.generate_json_structured_async",
                new=AsyncMock(return_value=_llm_response()),
            ) as generate_json:
                guide = await build_llm_filming_guide(
                    context={
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "기존 방식의 번거로움 지적",
                            "core_message": "누구나 5분 만에 파는 맛을 낸다",
                            "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                        },
                        "productFactSheet": {
                            "product_name": "3분완성 마라샹궈",
                            "target_duration_sec": 30,
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    validation_context={
                        "total_cuts": 5,
                        "cps": 5.0,
                        "silence_ratio": 0.0,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                    strategy_context={
                        "video_type": "상품홍보",
                        "filled_slots": {
                            "hook_point": "기존 방식의 번거로움 지적",
                            "story_direction": "결과 먼저 보여주고 과정 설명",
                            "proof_source": "직접 먹어보고 감탄하는 리얼 반응",
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    benchmark_breakdown={"scenes": []},
                )
                self.assertTrue(generate_json.await_count)
                self.assertEqual(guide["scenes"][0]["duration_sec"], 3.0)
                self.assertIn("마라샹궈", guide["scenes"][0]["subject"])

        import asyncio

        asyncio.run(run_test())

    def test_build_llm_filming_guide_defaults_to_sixty_second_max_duration(self):
        async def run_test():
            response = _llm_response()
            response["duration_check"]["max_duration_sec"] = 60

            with patch(
                "src.platform.generation.generation_llm_guide.llm_client.generate_json_structured_async",
                new=AsyncMock(return_value=response),
            ) as generate_json:
                guide = await build_llm_filming_guide(
                    context={
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "완성 비주얼 선공개",
                            "core_message": "누구나 5분 만에 파는 맛을 낸다",
                            "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                        },
                        "productFactSheet": {
                            "product_name": "3분완성 마라샹궈",
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    validation_context={
                        "total_cuts": 5,
                        "cps": 5.0,
                        "silence_ratio": 0.0,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                    strategy_context={"video_type": "상품홍보"},
                    benchmark_breakdown={"scenes": []},
                )

            prompt = generate_json.await_args.kwargs["prompt"]
            self.assertIn('"max_duration_sec": 60', prompt)
            self.assertEqual(guide["duration_check"]["max_duration_sec"], 60)

        import asyncio

        asyncio.run(run_test())

    def test_build_llm_filming_guide_repairs_english_user_facing_fields(self):
        async def run_test():
            invalid_response = _llm_response()
            invalid_response["scenes"][0]["subject"] = (
                "Disheveled creator looking at a failed morning planner and snack wrappers"
            )
            invalid_response["scenes"][0]["director_note"] = (
                "Frame the shot tightly on the creator's face and use natural indoor lighting."
            )
            repaired_response = _llm_response()

            with patch(
                "src.platform.generation.generation_llm_guide.llm_client.generate_json_structured_async",
                new=AsyncMock(side_effect=[invalid_response, repaired_response]),
            ) as generate_json:
                guide = await build_llm_filming_guide(
                    context={
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "완성 비주얼 선공개",
                            "core_message": "누구나 5분 만에 파는 맛을 낸다",
                            "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                        },
                        "productFactSheet": {
                            "product_name": "3분완성 마라샹궈",
                            "target_duration_sec": 30,
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    validation_context={
                        "total_cuts": 5,
                        "cps": 5.0,
                        "silence_ratio": 0.0,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                    strategy_context={
                        "video_type": "상품홍보",
                        "filled_slots": {
                            "hook_point": "완성 비주얼 선공개",
                            "proof_source": "직접 먹어보고 감탄하는 리얼 반응",
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    benchmark_breakdown={"scenes": []},
                )

            self.assertEqual(generate_json.await_count, 2)
            repair_prompt = generate_json.await_args_list[1].kwargs["prompt"]
            self.assertIn("user-facing text must be Korean", repair_prompt)
            self.assertIn("마라샹궈", guide["scenes"][0]["subject"])

        import asyncio

        asyncio.run(run_test())

    def test_build_llm_filming_guide_repairs_invalid_duration_contract_with_llm(self):
        async def run_test():
            invalid_response = _llm_response()
            invalid_response["duration_check"]["scene_duration_sum_sec"] = 30
            with patch(
                "src.platform.generation.generation_llm_guide.llm_client.generate_json_structured_async",
                new=AsyncMock(side_effect=[invalid_response, _llm_response()]),
            ) as generate_json:
                guide = await build_llm_filming_guide(
                    context={
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "완성 비주얼 선공개",
                            "core_message": "누구나 5분 만에 파는 맛을 낸다",
                            "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                        },
                        "productFactSheet": {
                            "product_name": "3분완성 마라샹궈",
                            "target_duration_sec": 30,
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    validation_context={
                        "total_cuts": 5,
                        "cps": 5.0,
                        "silence_ratio": 0.0,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    },
                    strategy_context={
                        "video_type": "상품홍보",
                        "filled_slots": {
                            "hook_point": "완성 비주얼 선공개",
                            "proof_source": "직접 먹어보고 감탄하는 리얼 반응",
                            "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                        },
                    },
                    benchmark_breakdown={"scenes": []},
                )

            self.assertEqual(generate_json.await_count, 2)
            self.assertEqual(guide["duration_check"]["scene_duration_sum_sec"], 21.0)

        import asyncio

        asyncio.run(run_test())

    def test_generation_script_markdown_has_no_obvious_english_director_instruction(self):
        guide = _normalize_llm_guide(
            response=_llm_response(),
            seed_guide={"meta": {"target_duration_sec": 30}, "production_specs": {}, "scenes": []},
            max_duration_sec=30,
        )

        script_markdown = build_script_markdown(guide)

        self.assertNotIn("Frame the shot", script_markdown)
        self.assertNotIn("Use natural lighting", script_markdown)
        self.assertIn("첫 컷은 음식 질감", script_markdown)

    def test_async_generation_runtime_uses_llm_guide_when_enabled(self):
        async def run_test():
            seed_guide = _normalize_llm_guide(
                response=_llm_response(),
                seed_guide={
                    "meta": {"target_duration_sec": 30, "aspect_ratio": "9:16", "narration_type": "AI_TTS"},
                    "hook_strategy": "",
                    "viral_point": "",
                    "benchmark_rationale": "",
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 4,
                        "person_appears": False,
                    },
                    "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                    "layout_guide": {},
                    "differentiation": {"cta": "저장하고 오늘 저녁에 따라 하기", "core_message": "3분 마라샹궈"},
                    "delivery_strategy": {},
                    "planning_blueprint": {},
                    "scenes": [],
                },
                max_duration_sec=30,
            )
            context = {
                "projectId": "project-llm-generation",
                "category": "PRODUCT_PROMOTION",
                "projectBrief": {
                    "hook_direction": "기존 방식의 번거로움 지적",
                    "core_message": "누구나 5분 만에 파는 맛을 낸다",
                    "cta_direction": "저장하고 오늘 저녁에 따라 하기",
                    "target_audience": "요리 시간이 부족한 사람",
                },
                "benchmarkProfile": {"edit_pace": "fast", "narration_mode": "voiceover"},
                "benchmarkDna": {},
                "analysisRawPayload": {
                    "generation_validation_context": {
                        "total_cuts": 4,
                        "cps": 5.0,
                        "silence_ratio": 0.2,
                        "face_appears_in_video": False,
                        "video_type": "상품홍보",
                    }
                },
                "productFactSheet": {
                    "product_name": "3분완성 마라샹궈",
                    "one_line_intro": "3분 마라샹궈",
                    "target_duration_sec": 30,
                    "cta_goal": "저장하고 오늘 저녁에 따라 하기",
                },
                "riskReport": {"risk_items": [], "claim_risk_level": "low"},
            }
            with patch.object(settings, "generation_llm_guide_enabled", True):
                with patch(
                    "src.platform.generation.generation_runtime.build_llm_filming_guide",
                    new=AsyncMock(return_value=seed_guide),
                ) as build_llm:
                    result = await build_generation_result_async(context)
            self.assertTrue(build_llm.await_count)
            scenes = result["guideContent"]["filming_guide"]["scenes"]
            self.assertEqual(scenes[0]["scene_role"], "결과 선공개")
            self.assertEqual([scene["duration_sec"] for scene in scenes], [3.0, 4.0, 5.0, 5.0, 4.0])

        import asyncio

        asyncio.run(run_test())


if __name__ == "__main__":
    unittest.main()
