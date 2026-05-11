import unittest

from src.platform.planning.planning_state_payload import build_planning_state_payload
from src.platform.planning.planning_state_payload_briefing import _build_updated_brief_draft


class PlanningStatePayloadTest(unittest.TestCase):
    def test_updated_brief_draft_sanitizes_contextual_pt2_answers(self):
        brief = _build_updated_brief_draft(
            {
                "video_type": "상품홍보",
                "creative_brief": {
                    "target_audience": "청소보다 내 시간이 소중한 바쁜 직장인",
                    "core_message": "청소 시간 단축을 통한 퇴근 후 삶의 질 개선",
                    "hook_point": "매일 퇴근 후 30분, 로봇청소기 1년 써보고 느낀 진짜 솔직한 후기",
                    "cta_goal": (
                        "질문 맥락: 영상을 본 시청자가 최종적으로 이동하길 원하는 곳은 자사몰 구매 페이지인가요, "
                        "아니면 프로필 링크인가요? / 사용자 답변: 자사몰 링크 / 질문 의도: CTA 문구 작성 / 대상 슬롯: cta_goal"
                    ),
                },
            },
            risk_memo=[],
        )

        self.assertEqual(brief["cta_direction"], "자사몰 링크")
        self.assertNotIn("질문 맥락", brief["cta_direction"])
        self.assertNotIn("대상 슬롯", brief["cta_direction"])

    def test_build_planning_state_payload_generates_contract_payloads(self):
        payloads = build_planning_state_payload(
            {
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "video_type": "상품홍보",
                "current_stage": "PLANNING_IN_PROGRESS",
                "product_info": {
                    "client_request": "무선 청소기 홍보",
                    "timezone": "Asia/Seoul",
                },
                "product_facts": {
                    "product_name": "에어슬림 무선 청소기",
                    "summary": "가볍게 꺼내 바로 쓰는 무선 청소기",
                    "problem_statement": "무거운 청소기를 자주 꺼내기 귀찮다",
                    "primary_benefits": ["가볍다", "보관이 쉽다"],
                    "proof_points": ["초경량 설계"],
                    "target_audience_hint": "20~30대 1인가구",
                    "cta_goal": "상세페이지 클릭 유도",
                    "reference_url": "https://example.com/item/1",
                },
                "filled_slots": {
                    "target_audience": "20~30대 1인가구",
                    "target_duration_sec": 25,
                    "core_message": "가볍게 꺼내 바로 쓰는 청소 경험",
                    "cta_intent": "상세페이지 클릭 유도",
                    "style_preference": "생활 밀착형",
                    "product_problem": "무거운 청소기를 자주 꺼내기 귀찮다",
                },
                "required_slots": ["target_audience", "core_message", "cta_intent"],
                "benchmark_dna": {
                    "hook_model": "problem_first",
                    "edit_rhythm": "fast",
                    "subtitle_style": "keyword_punch",
                    "subtitle_density": "high",
                    "voice_style": "voiceover",
                    "story_arc": ["hook", "problem", "demo", "cta"],
                    "reference_risk_level": "low",
                },
                "candidate_angles": [
                    "첫 2초 안에 문제를 던지고 바로 제품을 보여주는 전개",
                    "전/후 비교 구조로 제품 체감 변화를 압축",
                ],
                "reference_selection": {
                    "selected_dimensions": ["hook_idea", "edit_pace", "proof", "cta"],
                    "selection_notes": "훅과 proof는 강하게 참고하되 자막 문구는 그대로 따라하지 않기",
                    "preferred_dimensions": ["hook_idea", "proof", "cta"],
                    "avoided_dimensions": ["subtitle_style"],
                    "dimension_priorities": {"hook_idea": 1, "proof": 2, "cta": 3},
                    "dimension_strengths": {"hook_idea": "high", "proof": "high", "cta": "medium"},
                },
                "creative_brief": {
                    "target_audience": "20~30대 1인가구",
                    "core_message": "가볍게 꺼내 바로 쓰는 청소 경험",
                    "cta_intent": "상세페이지 클릭 유도",
                    "style_preference": "생활 밀착형",
                    "product_problem": "무거운 청소기를 자주 꺼내기 귀찮다",
                    "target_duration_sec": 25,
                },
                "creative_brief_review": {
                    "final_angle": "문제 제기 후 빠른 제품 노출형",
                    "tone_direction": "생활 밀착형, 빠른 템포",
                    "core_promise": "가볍게 꺼내 바로 쓰는 청소 경험",
                    "audience_frame": "20~30대 1인가구",
                    "proposed_summary": "빠른 템포를 유지하되 문제 제기형 훅 이후 제품을 바로 노출하는 방향이 적합합니다.",
                },
                "decision_cards": [
                    {
                        "decision_id": "decision:hook_style",
                        "slot": "cta_intent",
                        "goal": "CTA 방향을 확정한다.",
                        "why_needed": "마지막 행동 유도가 있어야 전환이 선명해집니다.",
                        "status": "suggested",
                    }
                ],
                "open_decisions": [
                    {
                        "slot": "cta_intent",
                        "question": "CTA를 좀 더 직접적으로 갈지 결정해 주세요.",
                        "reference_application": "레퍼런스의 암시형 CTA를 상세페이지 클릭 유도로 변환합니다.",
                        "question_axis": "cta",
                        "reason": "행동 유도 강도를 정해야 합니다.",
                        "priority": 10,
                    }
                ],
                "current_question": "CTA를 좀 더 직접적으로 갈지 결정해 주세요.",
                "current_target_slots": ["cta_intent"],
                "chat_history": [{"role": "user", "content": "CTA를 더 직접적으로 바꿔줘"}],
                "claim_safety_report": {"status": "ok", "risk_level": "low", "risky_claims": []},
                "person_identity_hint": {},
            }
        )

        planning_input = payloads["planning_input_payload"]
        planning_output = payloads["planning_output_payload"]

        self.assertEqual(planning_input["project_context"]["category"], "PRODUCT_PROMOTION")
        self.assertEqual(planning_input["benchmark_profile"]["narration_mode"], "voiceover")
        self.assertEqual(planning_input["benchmark_dna"]["hook_pattern"]["type"], "problem_first")
        self.assertEqual(planning_input["benchmark_dna"]["edit_rhythm"]["tempo_curve"], "front_loaded")
        self.assertEqual(planning_input["product_fact_sheet"]["product_name"], "에어슬림 무선 청소기")
        self.assertEqual(planning_input["reference_selection"]["selected_dimensions"], ["hook_idea", "edit_pace", "proof", "cta"])
        self.assertEqual(planning_input["reference_selection"]["preferred_dimensions"], ["hook_idea", "proof", "cta"])
        self.assertEqual(planning_input["reference_selection"]["avoided_dimensions"], ["subtitle_style"])
        self.assertEqual(planning_input["planning_context"]["messages"][0]["content"], "CTA를 더 직접적으로 바꿔줘")
        self.assertEqual(planning_output["planning_status"], "WAITING_FOR_USER")
        self.assertEqual(planning_output["candidate_angles"][0]["recommended"], True)
        self.assertEqual(planning_output["decision_cards"][0]["recommended_option_id"], "cta_intent:keep")
        self.assertIn("canonical_slot_state", planning_output)
        self.assertEqual(planning_output["updated_brief_draft"]["core_message"], "가볍게 꺼내 바로 쓰는 청소 경험")
        self.assertEqual(planning_output["updated_adaptation_rules"]["change_rules"][0], "생활 밀착형, 빠른 템포")
        self.assertEqual(planning_output["updated_risk_report"]["risk_items"][0]["type"], "copy_risk")
        self.assertIn("planning_artifacts", planning_output)
        self.assertEqual(planning_output["planning_artifacts"]["winning_angle"]["angle_id"], "angle_1")
        self.assertTrue(planning_output["planning_artifacts"]["storyboard_rewrite_plan"])
        self.assertIn("planning_trace", planning_output["planning_artifacts"])
        self.assertEqual(
            planning_output["planning_artifacts"]["selection_policy"]["priority_dimensions"],
            ["hook_idea", "proof", "cta", "edit_pace"],
        )
        self.assertTrue(planning_output["planning_artifacts"]["angle_scorecard"])
        self.assertEqual(
            planning_output["planning_artifacts"]["angle_scorecard"][0]["scores"]["selection_fidelity"],
            0.88,
        )
        self.assertTrue(planning_output["planning_artifacts"]["storyboard_rewrite_plan"][0]["must_show"])
        self.assertEqual(planning_output["clarifying_questions"][0]["title"], "마지막 행동 유도")
        self.assertEqual(planning_output["clarifying_questions"][0]["question_id"], "q_cta_intent")
        self.assertEqual(planning_output["clarifying_questions"][0]["question_type"], "single_select_with_custom")
        self.assertEqual(planning_output["clarifying_questions"][0]["question_axis"], "cta")
        self.assertIn("상세페이지 클릭", planning_output["clarifying_questions"][0]["reference_application"])
        self.assertTrue(planning_output["clarifying_questions"][0]["options"])
        self.assertFalse(planning_output["ready_for_approval"])

    def test_planning_artifacts_accept_reference_axis_from_llm_forensics(self):
        payloads = build_planning_state_payload(
            {
                "job_id": "550e8400-e29b-41d4-a716-446655440001",
                "video_type": "상품홍보",
                "current_stage": "PLANNING_IN_PROGRESS",
                "product_facts": {
                    "product_name": "에리카 로봇청소기",
                    "primary_benefits": ["자동 먼지 관리"],
                    "proof_points": ["머리카락 흡입 전후 비교"],
                    "target_audience_hint": "바쁜 직장인",
                    "cta_goal": "상세페이지 방문",
                },
                "filled_slots": {
                    "target_audience": "바쁜 직장인",
                    "core_message": "자동 먼지 관리",
                    "cta_intent": "상세페이지 방문",
                },
                "required_slots": ["target_audience", "core_message", "cta_intent"],
                "creative_brief": {
                    "target_audience": "바쁜 직장인",
                    "core_message": "자동 먼지 관리",
                    "cta_goal": "상세페이지 방문",
                },
                "planning_llm_artifacts": {
                    "reference_dimension_cards": [
                        {
                            "dimension_id": "hook_problem",
                            "reference_axis": "hook",
                            "label": "문제 훅",
                            "action": "adapt",
                            "priority": 1,
                            "rationale": "초반에 문제를 먼저 찌른다.",
                            "evidence": ["문제 제기형 훅"],
                            "application_rule": "청소 불편을 먼저 보여준다.",
                            "copy_risk": "원본 문구는 복제하지 않는다.",
                        }
                    ]
                },
            }
        )

        card = payloads["planning_output_payload"]["planning_artifacts"]["reference_dimension_cards"][0]
        self.assertEqual(card["reference_axis"], "hook")


if __name__ == "__main__":
    unittest.main()
