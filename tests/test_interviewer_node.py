import asyncio
import hashlib
import unittest
from unittest.mock import patch

from src.agent.nodes.interviewer_node import (
    _PHASE3_CONFIRM_QUESTION,
    _build_brief_review_question,
    _build_claim_safety_question,
    _build_phase0_purpose_question,
    _build_phase1_batch_question,
    _build_phase1_product_question,
    _build_phase2_content_question,
    _build_phase2_product_detail_question,
    _determine_dialogue_step,
    interview_gap_node,
)


class InterviewerNodeTest(unittest.TestCase):
    def test_build_phase1_batch_question_only_mentions_requested_slots(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["face_plan", "target_duration_sec", "target_audience"],
            decision_cards=[],
        )

        self.assertIn("아래 항목만 정하면", question)
        self.assertIn("① 얼굴이 나와도 괜찮은지 알려주세요.", question)
        self.assertIn("② 원하는 길이를 초 단위로 알려주세요.", question)
        self.assertIn("③ 가장 잘 맞는 시청자를 알려주세요.", question)
        self.assertNotIn("AI 보이스", question)

    def test_build_phase1_batch_question_reflects_known_product_context(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=False,
            target_slots=["target_duration_sec", "narration_type"],
            decision_cards=[],
            filled_slots={
                "product_name": "클린봇 로봇청소기",
                "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            },
            product_facts={},
        )

        self.assertTrue(question.startswith("좋아요. 클린봇 로봇청소기 기준으로 촬영 설정을 맞출게요."))
        self.assertIn("메시지는 '퇴근하고도 바로 돌릴 수 있을 만큼 가볍다' 쪽으로 잡혀 있어요.", question)

    def test_build_phase1_batch_question_surfaces_brief_review_feedback_context(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=False,
            target_slots=["target_audience", "narration_type"],
            decision_cards=[
                {
                    "slot": "target_audience",
                    "why_needed": "브리프 리뷰에서 타겟 시청자 방향을 '30대 맞벌이 부부' 쪽으로 바꾸고 싶다고 했어요. 현재 값 대신 어떤 방향으로 확정할지 다시 확인해야 합니다.",
                }
            ],
            filled_slots={
                "product_name": "클린봇 로봇청소기",
                "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            },
            product_facts={},
        )

        self.assertIn("브리프 리뷰에서 타겟 시청자 방향을 '30대 맞벌이 부부' 쪽으로 바꾸고 싶다고 했어요.", question)
        self.assertIn("가장 잘 맞는 시청자", question)

    def test_build_phase1_batch_question_supports_core_message_first(self):
        question = _build_phase1_batch_question(
            video_type="미분류",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["core_message"],
            decision_cards=[],
        )

        self.assertIn("무엇을 말해야 하는지", question)
        self.assertIn("핵심 메시지", question)

    def test_build_phase1_batch_question_uses_product_aware_opening_for_first_turn(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=True,
            is_first_turn=True,
            target_slots=["target_duration_sec"],
            decision_cards=[],
        )

        self.assertTrue(question.startswith("좋아요. 상품 정보는 확인했어요."))
        self.assertIn("영상 길이부터 정할게요", question)

    def test_phase3_confirm_question_is_exact_fixed_text(self):
        self.assertEqual(
            _PHASE3_CONFIRM_QUESTION,
            "거의 다 왔어요. 꼭 넣고 싶은 내용이 있으면 말해 주세요. "
            "없으면 '없어요'나 '충분해요'라고 답해 주세요.",
        )

    def test_build_phase1_product_question_requests_product_foundation(self):
        question = _build_phase1_product_question(["product_name", "core_message"], [])

        self.assertTrue(question.startswith("좋아요. 상품홍보 영상으로 갈게요."))
        self.assertIn("어떤 제품인지부터 알아야 해요", question)
        self.assertIn("상품 이름이나 제품 종류", question)

    def test_build_phase1_product_question_only_mentions_requested_slots(self):
        question = _build_phase1_product_question(["core_message"], [])

        self.assertIn("한 줄 메시지를 잡을게요", question)
        self.assertIn("기억하게 만들 포인트", question)

    def test_build_phase2_product_detail_question_requests_problem_and_proof(self):
        question = _build_phase2_product_detail_question(["product_problem", "product_proof", "cta_intent"], [])

        self.assertIn("해결하는 불편부터 분명히 할게요", question)
        self.assertIn("가장 답답해하는 순간", question)

    def test_build_phase2_product_detail_question_only_mentions_requested_slots(self):
        question = _build_phase2_product_detail_question(["cta_intent"], [])

        self.assertNotIn("한 번에 알려주세요", question)
        self.assertIn("마지막 행동도 정할게요", question)

    def test_build_phase2_content_question_uses_ack_reason_question_pattern_for_product(self):
        question = _build_phase2_content_question(
            video_type="상품홍보",
            target_slots=["style_preference"],
            filled_slots_summary="- product_name: 로봇청소기",
            decision_cards=[],
        )

        self.assertTrue(question.startswith("좋아요."))
        self.assertIn("어떤 느낌을 가져갈지도 정할게요", question)
        self.assertTrue(question.endswith("없으면 '추천해줘'라고 답해 주세요."))

    def test_build_phase2_content_question_uses_inline_summary_for_non_product(self):
        question = _build_phase2_content_question(
            video_type="정보튜토리얼",
            target_slots=["style_preference", "target_audience"],
            filled_slots_summary="- core_message: 핵심 정리\n- target_duration_sec: 30",
            decision_cards=[],
        )

        self.assertTrue(question.startswith("좋아요. 이제 영상 방향을 맞출게요."))
        self.assertIn("현재까지 정리된 내용은 core_message: 핵심 정리; target_duration_sec: 30", question)
        self.assertIn("아래 항목만 정하면 기획을 닫을 수 있어요.", question)
        self.assertIn("① 참고 영상에서 살리고 싶은 점이나 다르게 가고 싶은 점을 알려주세요.", question)
        self.assertIn("② 이번 영상이 가장 잘 맞아야 하는 시청자를 알려주세요.", question)
        self.assertIn("\n", question)

    def test_build_phase2_content_question_reflects_known_direction_for_product(self):
        question = _build_phase2_content_question(
            video_type="상품홍보",
            target_slots=["style_preference", "cta_intent"],
            filled_slots_summary="- product_name: 클린봇 로봇청소기\n- core_message: 먼지 비움을 더 가볍게 한다\n- target_audience: 30대 맞벌이 부부",
            decision_cards=[],
            filled_slots={
                "product_name": "클린봇 로봇청소기",
                "core_message": "먼지 비움을 더 가볍게 한다",
                "target_audience": "30대 맞벌이 부부",
            },
            product_facts={},
        )

        self.assertTrue(question.startswith("좋아요. 클린봇 로봇청소기 방향은 거의 잡혔어요."))
        self.assertIn("메시지는 '먼지 비움을 더 가볍게 한다' 쪽으로 잡혀 있어요.", question)
        self.assertIn("타겟은 '30대 맞벌이 부부'로 보고 있어요.", question)

    def test_question_builders_use_decision_card_reason(self):
        question = _build_phase1_product_question(
            ["product_name"],
            [{"slot": "product_name", "why_needed": "상품명을 알아야 레퍼런스 문법을 실제 제품에 맞춰 이식할 수 있습니다."}],
        )

        self.assertIn("레퍼런스 문법", question)

    def test_build_claim_safety_question_prefers_report_question(self):
        question = _build_claim_safety_question(
            {"question": "실제 기능인지, 콘셉트 표현인지 먼저 알려주세요."}
        )

        self.assertEqual(question, "실제 기능인지, 콘셉트 표현인지 먼저 알려주세요.")

    def test_build_phase0_purpose_question_uses_conservative_reference_prompt(self):
        question = _build_phase0_purpose_question(
            benchmark_dna={"reference_risk_level": "high"},
            person_identity_hint={"status": "medium"},
        )

        self.assertTrue(question.startswith("좋아요."))
        self.assertIn("공인이나 연설형 문법", question)

    def test_build_phase1_batch_question_uses_ack_reason_question_pattern(self):
        question = _build_phase1_batch_question(
            video_type="상품홍보",
            has_product_info=False,
            is_first_turn=False,
            target_slots=["target_audience"],
            decision_cards=[],
        )

        self.assertIn("좋아요. 이제 촬영 설정을 맞출게요.", question)
        self.assertIn("누구에게 꽂히는 영상인지", question)
        self.assertTrue(question.endswith("가장 잘 맞는 시청자를 알려주세요."))

    def test_determine_dialogue_step_prefers_brief_review_when_brief_ready(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem"],
            filled_slots={
                "product_name": "무선 청소기",
                "target_duration_sec": 30,
                "target_audience": "20대 자취생",
                "core_message": "먼지 비움이 쉬움",
                "product_problem": "먼지 비울 때 손이 더러워짐",
            },
            decision_cards=[],
            open_decisions=[],
            creative_brief={"video_type": "상품홍보", "core_message": "먼지 비움이 쉬움"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "brief_review")
        self.assertEqual(slots, [])

    def test_determine_dialogue_step_keeps_product_foundation_before_brief_review(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem"],
            filled_slots={
                "target_duration_sec": 30,
                "target_audience": "40~60대 주부",
            },
            decision_cards=[{"slot": "product_name", "goal": "상품 이름을 확정한다."}],
            open_decisions=[{"slot": "product_name"}, {"slot": "core_message"}],
            creative_brief={"video_type": "상품홍보"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["product_name"])

    def test_determine_dialogue_step_requires_product_detail_before_brief_review(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "target_duration_sec", "target_audience", "core_message", "product_problem", "product_proof"],
            filled_slots={
                "product_name": "태양열 청소기",
                "target_duration_sec": 40,
                "target_audience": "40~60대 주부",
                "core_message": "72시간 자동 충전",
            },
            decision_cards=[{"slot": "product_problem", "goal": "해결하는 문제를 확정한다."}],
            open_decisions=[{"slot": "product_problem"}, {"slot": "product_proof"}],
            creative_brief={"video_type": "상품홍보", "core_message": "72시간 자동 충전"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase2_product_detail")
        self.assertEqual(slots, ["product_problem"])

    def test_determine_dialogue_step_lets_priority_promote_product_detail_across_phases(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=[
                "product_name",
                "core_message",
                "product_problem",
                "target_duration_sec",
                "target_audience",
                "style_preference",
            ],
            filled_slots={
                "product_name": "최강 로봇청소기",
                "core_message": "청소를 자동으로 맡기자",
                "target_duration_sec": 30,
            },
            decision_cards=[
                {"slot": "product_problem", "status": "open", "goal": "해결하는 문제를 확정한다."},
                {"slot": "target_audience", "status": "open", "goal": "타겟 시청자를 확정한다."},
            ],
            open_decisions=[
                {"slot": "product_problem"},
                {"slot": "target_audience"},
                {"slot": "style_preference"},
            ],
            creative_brief={"video_type": "상품홍보", "core_message": "청소를 자동으로 맡기자"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase2_product_detail")
        self.assertEqual(slots, ["product_problem"])

    def test_determine_dialogue_step_lets_priority_promote_phase1_batch_slot(self):
        mode, slots = _determine_dialogue_step(
            video_type="정보튜토리얼",
            required_slots=["target_duration_sec", "target_audience", "style_preference"],
            filled_slots={},
            decision_cards=[
                {"slot": "target_audience", "status": "open", "goal": "타겟 시청자를 확정한다."},
                {"slot": "style_preference", "status": "open", "goal": "스타일 방향을 확정한다."},
            ],
            open_decisions=[{"slot": "target_audience"}, {"slot": "style_preference"}],
            creative_brief={"video_type": "정보튜토리얼"},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase1_batch")
        self.assertEqual(slots, ["target_audience", "target_duration_sec"])

    def test_determine_dialogue_step_skips_slot_after_two_questions(self):
        mode, slots = _determine_dialogue_step(
            video_type="개인브랜딩",
            required_slots=["hook_point", "story_direction", "core_message"],
            filled_slots={},
            decision_cards=[{"slot": "hook_point", "status": "open"}],
            open_decisions=[{"slot": "hook_point"}, {"slot": "story_direction"}],
            creative_brief={},
            brief_review_done=False,
            claim_safety_report={},
            trace_log=[
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point"]},
                {"event_type": "INTERVIEW_QUESTION", "target_slots": ["hook_point"]},
            ],
        )

        self.assertEqual(mode, "phase2_content")
        self.assertEqual(slots, ["story_direction"])

    def test_determine_dialogue_step_prioritizes_claim_safety(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["product_name", "core_message"],
            filled_slots={"product_name": "로봇청소기"},
            decision_cards=[],
            open_decisions=[],
            creative_brief={"video_type": "상품홍보"},
            brief_review_done=False,
            claim_safety_report={"status": "clarify", "risky_claims": ["핵융합"]},
        )

        self.assertEqual(mode, "claim_safety")
        self.assertEqual(slots, [])

    def test_determine_dialogue_step_uses_video_type_for_phase0(self):
        mode, slots = _determine_dialogue_step(
            video_type="미분류",
            required_slots=["target_duration_sec", "target_audience", "style_preference"],
            filled_slots={},
            decision_cards=[],
            open_decisions=[{"slot": "style_preference"}],
            creative_brief={},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase0_purpose")
        self.assertEqual(slots, ["video_type"])

    def test_determine_dialogue_step_moves_past_phase0_when_video_type_is_known(self):
        mode, slots = _determine_dialogue_step(
            video_type="상품홍보",
            required_slots=["target_duration_sec", "target_audience", "core_message", "style_preference"],
            filled_slots={"style_preference": "편집 구조만 참고"},
            decision_cards=[],
            open_decisions=[{"slot": "core_message"}],
            creative_brief={},
            brief_review_done=False,
            claim_safety_report={},
        )

        self.assertEqual(mode, "phase1_product")
        self.assertEqual(slots, ["core_message"])

    def test_build_brief_review_question_includes_summary_and_confirmation(self):
        question = _build_brief_review_question(
            creative_brief={
                "video_type": "상품홍보",
                "product_name": "클린봇 로봇청소기",
                "lead_angle": "문제 제기 -> 해결",
                "target_audience": "20대 자취생",
            },
            creative_brief_review={
                "confirmed_summary": "- 영상 유형: 상품홍보\n- 타겟 시청자: 20대 자취생",
                "proposed_summary": "문제 제기 뒤 해결책으로 빠르게 수렴하는 방향",
                "pending_summary": "CTA 한 줄만 더 확인하면 돼요.",
                "final_angle": "문제 제기 후 빠른 해결 수렴형",
                "hook_line": "청소 끝났는데 왜 손이 더 가죠?",
                "must_keep_signals": ["문제 공감", "빠른 해결 전환"],
                "risk_checks": ["과장 표현 금지"],
            },
            candidate_angles=["문제 제기 -> 해결", "전/후 비교"],
            decision_cards=[{"slot": "cta_intent", "goal": "마지막 행동 유도를 확정한다."}],
            open_decisions=[{"slot": "cta_intent"}],
            product_facts={"product_name": "클린봇 로봇청소기"},
        )

        self.assertTrue(question.startswith("좋아요. 클린봇 로봇청소기 기준으로"))
        self.assertIn("이렇게 정리했어요", question)
        self.assertIn("제가 추천하는 방향", question)
        self.assertIn("첫 훅은", question)
        self.assertIn("꼭 살릴 신호", question)
        self.assertIn("특히 조심할 점", question)
        self.assertIn("CTA 한 줄만 더 확인", question)
        self.assertIn("이대로 진행", question)
        self.assertNotIn("cta_intent", question)

    def test_build_brief_review_question_uses_candidate_angle_when_review_fields_are_sparse(self):
        question = _build_brief_review_question(
            creative_brief={
                "video_type": "정보튜토리얼",
                "core_message": "먼지통을 덜 번거롭게 비운다",
            },
            creative_brief_review={},
            candidate_angles=["불편함을 먼저 보여준 뒤 바로 해결로 넘어가는 구조"],
            decision_cards=[],
            open_decisions=[],
        )

        self.assertTrue(question.startswith("좋아요. 지금까지 받은 내용을 제작 브리프로 묶어봤어요."))
        self.assertIn("가장 설득력 있어 보여요", question)
        self.assertIn("다음 제작 단계로 넘어갈게요", question)

    def test_interview_gap_node_records_question_text_hash(self):
        state = {
            "job_id": "job-1",
            "missing_gaps": ["상품 정보"],
            "chat_history": [],
            "trace_log": [],
            "is_final_confirm_done": False,
            "video_type": "상품홍보",
            "is_batch_done": False,
            "is_content_batch_done": False,
            "face_appears_in_video": False,
            "required_slots": ["product_name"],
            "filled_slots": {},
            "skeleton_data": {
                "benchmark_profile": {},
                "content_classification": {},
            },
            "creative_brief": {},
            "benchmark_dna": {},
            "candidate_angles": [],
            "decision_cards": [],
            "open_decisions": [{"slot": "product_name"}],
            "slot_preferences": {},
            "brief_review_done": False,
            "claim_safety_report": {},
            "product_info": {},
            "analysis_evidence_summary": {},
            "fact_graph": {},
            "node_reports": [],
            "review_reports": [],
            "product_facts": {},
            "session_memory": {},
            "long_term_memory": {},
            "brand_persona": {},
            "planning_mode": "delta",
            "prompt_bundle_version": "test",
            "model_route_version": "test",
            "interview_plan": None,
            "person_identity_hint": {},
            "run_metadata": {},
        }

        with patch("src.agent.nodes.interviewer_node.status_logger.push_log"):
            result = asyncio.run(interview_gap_node(state))

        trace_entry = result["trace_log"][0]
        expected_hash = hashlib.sha1(
            " ".join(result["current_question"].strip().split()).encode("utf-8")
        ).hexdigest()[:12]
        self.assertEqual(trace_entry["event_type"], "INTERVIEW_QUESTION")
        self.assertEqual(trace_entry["text_hash"], expected_hash)


if __name__ == "__main__":
    unittest.main()
