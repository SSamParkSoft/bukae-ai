import unittest

from src.platform.generation.generation_context import (
    build_filled_slots_from_context,
    build_generation_creative_brief_payload,
    build_generation_revision_hints,
    derive_generation_validation_context,
    normalize_generation_validation_context,
    to_claim_safety_report,
    to_generation_product_facts,
    to_generation_product_facts_with_slots,
    video_type_label_from_context,
)


class GenerationContextTest(unittest.TestCase):
    def test_generation_creative_brief_and_product_facts_normalize_fields(self):
        project_brief = {
            "target_audience": "1인가구",
            "core_message": "가볍게 꺼내 바로 쓰는 경험",
            "hook_direction": "문제 제기형",
            "tone_direction": "담백한 데모형",
            "cta_direction": "상세페이지 클릭 유도",
        }
        fact_sheet = {
            "product_name": "테스트 상품",
            "product_url": "https://example.com/product",
            "target_customer": "대체 타겟",
            "one_line_intro": "소개 문장",
            "core_problem": "무거워서 자주 못 씀",
            "proof_points": ["초경량 설계"],
            "core_benefits": ["가볍다", "보관이 쉽다"],
            "price_or_offer": "런칭 특가",
            "cta_goal": "지금 확인하기",
            "face_exposure_plan": "face_on",
            "narration_style": "human_voice",
            "target_duration_sec": 30,
            "upload_platforms": ["YOUTUBE", "INSTAGRAM"],
            "shoot_environment": "집",
        }

        creative_brief = build_generation_creative_brief_payload(project_brief, fact_sheet)
        product_facts = to_generation_product_facts(fact_sheet)

        self.assertEqual(creative_brief["product_name"], "테스트 상품")
        self.assertEqual(creative_brief["product_proof"], "초경량 설계")
        self.assertEqual(creative_brief["target_audience"], "1인가구")
        self.assertEqual(creative_brief["upload_platforms"], ["YOUTUBE", "INSTAGRAM"])
        self.assertNotIn("shoot_planned", creative_brief)
        self.assertEqual(product_facts["primary_benefits"], ["가볍다", "보관이 쉽다"])
        self.assertEqual(product_facts["price_points"], ["런칭 특가"])
        self.assertEqual(product_facts["shoot_environment"], "집")

    def test_generation_context_preserves_promotion_subject_type_from_prefill(self):
        canonical_slot_state = {
            "source_prefill": {
                "subject_card": {
                    "promotion_subject_type": "recipe",
                    "promotion_subject_reason": "레시피와 3분 조리 표현이 있음",
                    "product_name": "돈코츠라멘 레시피",
                },
                "slot_prefill": {"cta_goal": "저장 후 따라 하기"},
            }
        }

        creative_brief = build_generation_creative_brief_payload({}, {}, canonical_slot_state)
        product_facts = to_generation_product_facts_with_slots({}, canonical_slot_state)
        slots = build_filled_slots_from_context({"canonicalSlotState": canonical_slot_state})

        self.assertEqual(creative_brief["promotion_subject_type"], "recipe")
        self.assertEqual(product_facts["promotion_subject_type"], "recipe")
        self.assertEqual(slots["promotion_subject_type"], "recipe")
        self.assertEqual(product_facts["product_name"], "돈코츠라멘 레시피")
        self.assertEqual(product_facts["cta_goal"], "저장 후 따라 하기")

    def test_generation_context_strips_internal_planning_answer_markers(self):
        context_text = (
            "질문 맥락: 영상을 본 시청자가 최종적으로 이동하길 원하는 곳은 자사몰 구매 페이지인가요? "
            "/ 사용자 답변: 자사몰 링크 / 질문 의도: CTA 문구 작성 / 대상 슬롯: cta_goal"
        )

        creative_brief = build_generation_creative_brief_payload(
            {"cta_direction": context_text},
            {"product_name": "테스트 상품"},
        )
        slots = build_filled_slots_from_context(
            {
                "projectBrief": {"cta_direction": context_text},
                "productFactSheet": {"product_name": "테스트 상품"},
            }
        )

        self.assertEqual(creative_brief["cta_goal"], "자사몰 링크")
        self.assertEqual(slots["cta_goal"], "자사몰 링크")

    def test_build_filled_slots_and_claim_safety_report(self):
        context = {
            "referenceUsageMode": "structure_transfer",
            "referenceFocusPoint": "무음 전환",
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "1인가구",
                "one_line_intro": "핵심 메시지",
                "cta_goal": "지금 확인하기",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 25,
                "upload_platforms": ["YOUTUBE", "TIKTOK"],
            },
            "projectBrief": {
                "target_audience": "20대 자취생",
                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                "cta_direction": "상세페이지 클릭 유도",
                "tone_direction": "문제 해결형",
            },
        }
        risk_report = {
            "claim_risk_level": "medium",
            "risk_items": [
                {"type": "claim_risk", "description": "평생 사용 가능"},
                {"type": "other", "description": "무시"},
            ],
            "safe_borrowing_rules": ["과장 표현 금지"],
        }

        slots = build_filled_slots_from_context(context)
        safety = to_claim_safety_report(risk_report)

        self.assertEqual(slots["product_name"], "테스트 상품")
        self.assertEqual(slots["target_audience"], "20대 자취생")
        self.assertEqual(slots["face_plan"], "face_off")
        self.assertEqual(slots["upload_platforms"], "YOUTUBE, TIKTOK")
        self.assertEqual(slots["reference_usage_mode"], "structure_transfer")
        self.assertEqual(slots["reference_focus_point"], "무음 전환")
        self.assertNotIn("shoot_planned", slots)
        self.assertEqual(safety["risk_level"], "medium")
        self.assertEqual(safety["risky_claims"], ["평생 사용 가능"])
        self.assertEqual(safety["safe_usage_instruction"], "과장 표현 금지")

    def test_build_filled_slots_keeps_silent_gap_strategy_only_for_structure_transfer_gaps(self):
        no_gap_slots = build_filled_slots_from_context(
            {
                "referenceUsageMode": "structure_transfer",
                "projectBrief": {"silent_gap_strategy": "무음 유지"},
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {"sceneNumber": 1, "startSec": 0, "endSec": 2},
                            {"sceneNumber": 2, "startSec": 2.5, "endSec": 4},
                        ]
                    }
                },
            }
        )
        inspiration_slots = build_filled_slots_from_context(
            {
                "referenceUsageMode": "inspiration_only",
                "projectBrief": {"silent_gap_strategy": "무음 유지"},
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {"sceneNumber": 1, "startSec": 0, "endSec": 2},
                            {"sceneNumber": 2, "startSec": 4, "endSec": 6},
                        ]
                    }
                },
            }
        )
        gap_slots = build_filled_slots_from_context(
            {
                "referenceUsageMode": "structure_transfer",
                "projectBrief": {"silent_gap_strategy": "무음 유지"},
                "analysisRawPayload": {
                    "benchmark_scene_transcripts": {
                        "scenes": [
                            {"sceneNumber": 1, "startSec": 0, "endSec": 2},
                            {"sceneNumber": 2, "startSec": 4, "endSec": 6},
                        ]
                    }
                },
            }
        )

        self.assertNotIn("silent_gap_strategy", no_gap_slots)
        self.assertNotIn("silent_gap_strategy", inspiration_slots)
        self.assertEqual(gap_slots["silent_gap_strategy"], "무음 유지")

    def test_build_generation_revision_hints_maps_slots_to_scene_and_script_targets(self):
        revision_hints = build_generation_revision_hints(
            project_brief={
                "revision_note": "CTA를 더 직접적으로 바꾸고 첫 장면도 세게 잡아줘",
                "storyboard_rewrite_plan": [
                    {"beat_id": "beat_1_hook", "beat_goal": "첫 장면 후킹 강화", "visual_intent": "강한 문제 제기"},
                    {"beat_id": "beat_3_cta", "beat_goal": "직접 행동 유도", "visual_intent": "버튼 클릭 유도"},
                ],
                "script_blueprint": {
                    "hook_line_candidates": ["지금도 이거 꺼내기 귀찮으신가요?"],
                    "cta_variants": ["지금 바로 확인해 보세요."],
                    "beat_script_outline": [{"beat_id": "beat_1_hook"}],
                },
            },
            adaptation_rules={"selection_policy": {"priority_dimensions": ["hook_idea", "cta"]}},
            canonical_slot_state={
                "reopened_slots": ["hook_point", "cta_goal"],
                "priority_slots": ["cta_goal", "hook_point"],
                "revision_target_slots": ["cta_goal", "hook_point"],
                "requested_values": {"cta_goal": "더 직접적인 구매 유도"},
                "revision_summary": "CTA와 첫 장면 후킹을 다시 조정 중",
            },
        )

        self.assertEqual(revision_hints["reopened_slots"], ["hook_point", "cta_goal"])
        self.assertEqual(revision_hints["scene_rewrite_targets"][0]["slot"], "hook_point")
        self.assertEqual(revision_hints["scene_rewrite_targets"][1]["slot"], "cta_goal")
        self.assertEqual(revision_hints["script_rewrite_targets"][0]["blueprint_field"], "hook_line_candidates")
        self.assertEqual(revision_hints["script_rewrite_targets"][1]["blueprint_field"], "cta_variants")
        self.assertEqual(revision_hints["requested_values"]["cta_goal"], "더 직접적인 구매 유도")

    def test_video_type_label_and_validation_context(self):
        context = {
            "category": "PRODUCT_PROMOTION",
            "benchmarkProfile": {
                "edit_pace": "fast",
                "narration_mode": "voiceover",
                "content_category": "정보전달",
            },
            "benchmarkDna": {"face_presence_model": "face-led"},
            "productFactSheet": {"face_exposure_plan": "얼굴 포함 직접 출연"},
        }

        self.assertEqual(video_type_label_from_context(context, {}), "상품홍보")

        validation = derive_generation_validation_context(context)
        self.assertEqual(validation["total_cuts"], 6)
        self.assertEqual(validation["video_type"], "상품홍보")
        self.assertTrue(validation["face_appears_in_video"])
        self.assertEqual(validation["face_exposure_plan"], "얼굴 포함 직접 출연")

    def test_normalize_generation_validation_context_replaces_zero_metrics(self):
        context = {
            "category": "PRODUCT_PROMOTION",
            "benchmarkProfile": {
                "edit_pace": "fast",
                "narration_mode": "voiceover",
            },
            "benchmarkDna": {"face_presence_model": "face-led"},
            "productFactSheet": {"face_exposure_plan": "face_on"},
        }

        validation = normalize_generation_validation_context(
            context,
            {
                "total_cuts": 11,
                "cps": 0.0,
                "silence_ratio": 0.0,
                "face_appears_in_video": False,
                "video_type": "제품 리뷰/홍보",
            },
        )

        self.assertEqual(validation["total_cuts"], 11)
        self.assertEqual(validation["cps"], 5.0)
        self.assertEqual(validation["silence_ratio"], 0.12)
        self.assertFalse(validation["face_appears_in_video"])
        self.assertEqual(validation["video_type"], "제품 리뷰/홍보")
        self.assertEqual(validation["face_exposure_plan"], "face_on")


if __name__ == "__main__":
    unittest.main()
