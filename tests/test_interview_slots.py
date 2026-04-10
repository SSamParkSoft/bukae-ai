import unittest

from src.agent.interview_slots import (
    analyze_answer_signals,
    build_decision_cards,
    build_interview_strategy_context,
    build_creative_brief,
    count_slot_question_turns,
    count_substantive_interview_turns,
    determine_question_slots,
    is_brief_confirmation_answer,
    is_confirmation_accept_answer,
    is_confirmation_reject_answer,
    is_final_confirmation_answer,
    summarize_creative_brief,
    parse_answer_into_slots,
)


class InterviewSlotsTest(unittest.TestCase):
    def test_determine_question_slots_prioritizes_phase1_slots(self):
        mode, slots = determine_question_slots(
            video_type="상품홍보",
            required_slots=["product_name", "product_url", "core_message", "product_problem", "product_proof", "target_duration_sec", "target_audience"],
            filled_slots={},
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["product_name"])

    def test_determine_question_slots_promotes_product_detail_after_foundation(self):
        mode, slots = determine_question_slots(
            video_type="상품홍보",
            required_slots=["product_name", "core_message", "product_problem", "product_proof", "cta_intent", "target_duration_sec"],
            filled_slots={
                "product_name": "태양열 청소기",
                "core_message": "72시간 자동 충전",
            },
        )

        self.assertEqual(mode, "phase2_product_detail")
        self.assertEqual(slots, ["product_problem"])

    def test_determine_question_slots_uses_video_type_for_phase0(self):
        mode, slots = determine_question_slots(
            video_type="미분류",
            required_slots=["target_duration_sec", "target_audience", "style_preference"],
            filled_slots={},
        )

        self.assertEqual(mode, "phase0_purpose")
        self.assertEqual(slots, ["video_type"])

    def test_determine_question_slots_moves_past_phase0_once_video_type_is_known(self):
        mode, slots = determine_question_slots(
            video_type="상품홍보",
            required_slots=["target_duration_sec", "target_audience", "core_message", "style_preference"],
            filled_slots={"style_preference": "편집 구조만 참고"},
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["core_message"])

    def test_determine_question_slots_batches_phase1_technical_slots(self):
        mode, slots = determine_question_slots(
            video_type="정보튜토리얼",
            required_slots=["target_duration_sec", "target_audience", "narration_type", "face_plan", "style_preference"],
            filled_slots={},
        )

        self.assertEqual(mode, "phase1_batch")
        self.assertEqual(slots, ["target_duration_sec", "target_audience", "narration_type"])

    def test_determine_question_slots_batches_phase2_content_slots(self):
        mode, slots = determine_question_slots(
            video_type="정보튜토리얼",
            required_slots=["style_preference", "cta_intent"],
            filled_slots={},
        )

        self.assertEqual(mode, "phase2_content")
        self.assertEqual(slots, ["style_preference", "cta_intent"])

    def test_count_substantive_interview_turns_ignores_confirmation_events(self):
        count = count_substantive_interview_turns(
            [
                {"event_type": "INTERVIEW_QUESTION", "interview_mode": "phase0_purpose"},
                {"event_type": "INTERVIEW_CONFIRM_REQUESTED", "interview_mode": "answer_confirm"},
                {"event_type": "INTERVIEW_QUESTION", "interview_mode": "phase1_batch"},
                {"event_type": "INTERVIEW_CONFIRM_ACCEPTED", "interview_mode": "answer_confirm"},
            ]
        )

        self.assertEqual(count, 2)

    def test_count_slot_question_turns_counts_slot_occurrences(self):
        count = count_slot_question_turns(
            [
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point"]},
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point", "story_direction"]},
                {"event_type": "INTERVIEW_CONFIRM_REQUESTED", "target_slots": ["hook_point"]},
            ],
            "hook_point",
        )

        self.assertEqual(count, 2)

    def test_determine_question_slots_skips_slot_after_two_follow_ups(self):
        mode, slots = determine_question_slots(
            video_type="개인브랜딩",
            required_slots=["hook_point", "story_direction", "core_message"],
            filled_slots={},
            trace_log=[
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point"]},
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point"]},
            ],
        )

        self.assertEqual(mode, "phase2_content")
        self.assertEqual(slots, ["story_direction"])

    def test_build_decision_cards_marks_confirmed_and_suggested_status(self):
        cards = build_decision_cards(
            required_slots=["product_name", "target_audience"],
            filled_slots={"product_name": "무선 청소기"},
            open_decisions=[{"slot": "target_audience", "reason": "타겟 시청자가 필요합니다.", "priority": 20}],
            slot_preferences={"target_audience": {"decision_mode": "agent_suggested"}},
        )

        by_slot = {card["slot"]: card for card in cards}
        self.assertEqual(by_slot["product_name"]["status"], "confirmed")
        self.assertEqual(by_slot["target_audience"]["status"], "suggested")
        self.assertEqual(by_slot["target_audience"]["source"], "agent")

    def test_parse_answer_into_slots_extracts_duration_and_narration(self):
        extracted = parse_answer_into_slots(
            "30초 정도로 하고 AI 보이스로 진행할게요",
            ["target_duration_sec", "narration_type"],
        )

        self.assertEqual(extracted["target_duration_sec"], 30)
        self.assertEqual(extracted["narration_type"], "AI_TTS")

    def test_parse_answer_into_slots_accepts_ai_voice_alias_for_narration(self):
        extracted = parse_answer_into_slots(
            "AI_voice로 갈게요",
            ["narration_type"],
        )

        self.assertEqual(extracted["narration_type"], "AI_TTS")

    def test_parse_answer_into_slots_accepts_plain_duration_number(self):
        extracted = parse_answer_into_slots(
            "40",
            ["target_duration_sec"],
        )

        self.assertEqual(extracted["target_duration_sec"], 40)

    def test_parse_answer_into_slots_accepts_colloquial_duration_phrase(self):
        extracted = parse_answer_into_slots(
            "한 40초정도?",
            ["target_duration_sec"],
        )

        self.assertEqual(extracted["target_duration_sec"], 40)

    def test_parse_answer_into_slots_ignores_non_answer_passthrough_values(self):
        extracted = parse_answer_into_slots(
            "잘 모르겠어요",
            ["target_audience", "core_message"],
        )

        self.assertEqual(extracted, {})

    def test_parse_answer_into_slots_extracts_url_without_forcing_product_name(self):
        extracted = parse_answer_into_slots(
            "링크만 보낼게요 https://example.com/item",
            ["product_name", "product_url"],
        )

        self.assertEqual(extracted["product_url"], "https://example.com/item")
        self.assertNotIn("product_name", extracted)

    def test_is_final_confirmation_answer_detects_completion_intent(self):
        self.assertTrue(is_final_confirmation_answer("없어요. 이대로 충분해요"))
        self.assertFalse(is_final_confirmation_answer("타겟은 20대 직장인이에요"))

    def test_parse_answer_into_slots_maps_numbered_answers_to_target_slots(self):
        extracted = parse_answer_into_slots(
            "① 25초 정도로 갈게요 ② 20대 직장인 여성분들이요 ③ AI 보이스로 할게요",
            ["target_duration_sec", "target_audience", "narration_type"],
        )

        self.assertEqual(extracted["target_duration_sec"], 25)
        self.assertEqual(extracted["target_audience"], "20대 직장인 여성분들이요")
        self.assertEqual(extracted["narration_type"], "AI_TTS")

    def test_parse_answer_into_slots_extracts_face_plan_from_colloquial_phrase(self):
        extracted = parse_answer_into_slots(
            "얼굴 나올거고 tts사용하고 한 30초로 할거고 타겟 시청자는 너가 선별해줘",
            ["face_plan", "narration_type", "target_duration_sec", "target_audience"],
        )

        self.assertEqual(extracted["face_plan"], "얼굴 노출")
        self.assertEqual(extracted["narration_type"], "AI_TTS")
        self.assertEqual(extracted["target_duration_sec"], 30)
        self.assertNotIn("target_audience", extracted)

    def test_parse_answer_into_slots_reads_affirmative_face_answer_from_context(self):
        extracted = parse_answer_into_slots(
            "응 그럴거야",
            ["face_plan"],
        )

        self.assertEqual(extracted["face_plan"], "얼굴 노출")

    def test_parse_answer_into_slots_reads_affirmative_face_answer_from_polite_context(self):
        extracted = parse_answer_into_slots(
            "괜찮아요",
            ["face_plan"],
        )

        self.assertEqual(extracted["face_plan"], "얼굴 노출")

    def test_parse_answer_into_slots_cleans_target_audience_when_duration_is_mixed(self):
        extracted = parse_answer_into_slots(
            "40-60대 주부이고 한 40초정도?",
            ["target_audience", "target_duration_sec"],
        )

        self.assertEqual(extracted["target_duration_sec"], 40)
        self.assertEqual(extracted["target_audience"], "40-60대 주부")

    def test_parse_answer_into_slots_extracts_product_foundation_and_keeps_delegation_out(self):
        extracted = parse_answer_into_slots(
            "태양열 자동 충전 청소기고 72시간 동안 배터리가 자동 충전돼. 나머진 알아서 해줘",
            ["product_name", "core_message", "style_preference"],
        )

        self.assertEqual(extracted["product_name"], "태양열 자동 충전 청소기")
        self.assertIn("72시간 동안 배터리가 자동 충전돼", extracted["core_message"])
        self.assertNotIn("style_preference", extracted)

    def test_parse_answer_into_slots_normalizes_video_type_for_phase0(self):
        extracted = parse_answer_into_slots(
            "내 로봇청소기를 홍보하고싶어",
            ["video_type"],
        )

        self.assertEqual(extracted["video_type"], "상품홍보")

    def test_parse_answer_into_slots_rejects_control_phrase_as_target_audience(self):
        extracted = parse_answer_into_slots(
            "이대로 진행ㅎ",
            ["target_audience"],
        )

        self.assertEqual(extracted, {})

    def test_parse_answer_into_slots_does_not_treat_discount_as_core_message(self):
        extracted = parse_answer_into_slots(
            "이 제품 현재 20% 할인중이야",
            ["core_message"],
        )

        self.assertNotIn("core_message", extracted)

    def test_parse_answer_into_slots_extracts_product_problem_and_proof(self):
        extracted = parse_answer_into_slots(
            "① 충전 케이블을 계속 꽂아둬야 해서 귀찮아요 ② 태양열로 72시간 자동 충전되고 KC 인증도 있어요 ③ 구매하러 오게 만들고 싶어요",
            ["product_problem", "product_proof", "cta_intent"],
        )

        self.assertEqual(extracted["product_problem"], "충전 케이블을 계속 꽂아둬야 해서 귀찮아요")
        self.assertIn("72시간 자동 충전", extracted["product_proof"])
        self.assertIn("구매하러 오게", extracted["cta_intent"])

    def test_parse_answer_into_slots_keeps_product_detail_conservative_for_unstructured_answer(self):
        extracted = parse_answer_into_slots(
            "자동으로 청소하는 거고 후기가 좋아",
            ["product_problem", "product_proof", "cta_intent"],
        )

        self.assertNotIn("product_problem", extracted)
        self.assertIn("후기", extracted["product_proof"])
        self.assertNotIn("cta_intent", extracted)

    def test_parse_answer_into_slots_accepts_single_product_problem_answer(self):
        extracted = parse_answer_into_slots(
            "배터리가 빨리 꺼지는 거요",
            ["product_problem"],
        )

        self.assertIn("배터리가 빨리 꺼지는 거", extracted["product_problem"])

    def test_parse_answer_into_slots_accepts_single_product_proof_answer(self):
        extracted = parse_answer_into_slots(
            "지금 20% 할인 중이고 후기 평점도 좋아요",
            ["product_proof"],
        )

        self.assertIn("20% 할인", extracted["product_proof"])

    def test_parse_answer_into_slots_does_not_treat_benefit_as_problem(self):
        extracted = parse_answer_into_slots(
            "자동으로 청소해줘서 편해요",
            ["product_problem"],
        )

        self.assertNotIn("product_problem", extracted)

    def test_build_interview_strategy_context_reflects_video_type_and_profile(self):
        context = build_interview_strategy_context(
            video_type="상품홍보",
            benchmark_profile={"pacing_cluster": "fast_hook", "subtitle_cluster": "text_driven", "narration_cluster": "dense_voiceover"},
            content_classification={"content_category": "상품홍보"},
            target_slots=["core_message", "cta_intent"],
        )

        self.assertEqual(context["pacing_cluster"], "fast_hook")
        self.assertEqual(context["content_category"], "상품홍보")
        self.assertIn("CTA", context["strategy_hint"])

    def test_analyze_answer_signals_marks_delegated_slot(self):
        result = analyze_answer_signals(
            "얼굴은 나올 거고 30초 정도로 하고 타겟은 네가 선별해줘",
            ["face_plan", "target_duration_sec", "target_audience"],
        )

        self.assertEqual(result["extracted_slots"]["face_plan"], "얼굴 노출")
        self.assertEqual(result["extracted_slots"]["target_duration_sec"], 30)
        self.assertIn("target_audience", result["delegated_slots"])
        self.assertEqual(
            result["slot_preferences"]["target_audience"]["decision_mode"],
            "agent_suggested",
        )

    def test_is_brief_confirmation_answer_detects_acceptance(self):
        self.assertTrue(is_brief_confirmation_answer("좋아요. 이대로 진행해줘"))
        self.assertFalse(is_brief_confirmation_answer("타겟은 20대 직장인이에요"))

    def test_confirmation_answer_helpers(self):
        self.assertTrue(is_confirmation_accept_answer("네"))
        self.assertTrue(is_confirmation_accept_answer("좋아요"))
        self.assertTrue(is_confirmation_reject_answer("아니"))

    def test_build_and_summarize_creative_brief(self):
        creative_brief = build_creative_brief(
            video_type="상품홍보",
            filled_slots={
                "target_audience": "20대 자취생",
                "core_message": "먼지 비움이 쉬운 청소기",
                "target_duration_sec": 30,
            },
            benchmark_dna={"hook_model": "문제 제기형 훅", "edit_rhythm": "fast_hook", "visual_formula": "제품 비교 컷"},
            product_info={"product_name": "무선 청소기"},
            candidate_angles=["불편함 -> 해결 구조"],
        )

        summary = summarize_creative_brief(creative_brief)
        self.assertIn("영상 유형", summary)
        self.assertIn("추천 기획 각도", summary)
        self.assertIn("불편함 -> 해결 구조", summary)


if __name__ == "__main__":
    unittest.main()
