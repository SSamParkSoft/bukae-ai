import unittest

from src.platform.planning_runtime_bridge import build_planning_bridge_state


class PlanningRuntimeBridgeTest(unittest.TestCase):
    def test_build_bridge_state_carries_fixed_inputs_and_conditional_shoot_environment_gap(self):
        context = {
            "projectId": "project-1",
            "planningSessionId": "planning-1",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "20대 자취생",
                "one_line_intro": "가볍게 꺼내 쓰는 경험",
                "core_problem": "청소기가 무거워 자주 못 꺼냄",
                "proof_points": ["초경량 설계"],
                "cta_goal": "상세페이지 클릭",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 30,
                "upload_platforms": ["YOUTUBE", "INSTAGRAM"],
                "shoot_planned": True,
                "shoot_environment": "",
            },
            "benchmarkProfile": {
                "profile_summary": "빠른 데모 중심",
            },
            "projectBrief": {},
            "messages": [],
        }

        state = build_planning_bridge_state(context, planning_mode="draft", force_ready=False)

        self.assertEqual(state["filled_slots"]["upload_platforms"], "YOUTUBE, INSTAGRAM")
        self.assertTrue(state["filled_slots"]["shoot_planned"])
        self.assertIn("upload_platforms", state["required_slots"])
        self.assertEqual(state["open_decisions"][0]["slot"], "target_reaction")
        self.assertEqual(state["canonical_slot_state"]["priority_slots"][:3], ["target_reaction", "hook_point", "story_direction"])
        self.assertIn("shoot_environment", [item["slot"] for item in state["open_decisions"]])
        self.assertIn("canonical_slot_state", state)
        self.assertIn("hook_point", state["canonical_slot_state"]["required_slots"])
        self.assertIn("story_direction", state["canonical_slot_state"]["missing_slots"])

    def test_build_bridge_state_prioritizes_hook_first_for_personal_branding(self):
        context = {
            "projectId": "project-3",
            "planningSessionId": "planning-3",
            "category": "PERSONAL_BRANDING",
            "productFactSheet": {
                "target_customer": "20대 창업 준비생",
                "target_duration_sec": 30,
                "upload_platforms": ["YOUTUBE"],
            },
            "benchmarkProfile": {
                "profile_summary": "성취형 자기서사",
            },
            "projectBrief": {},
            "messages": [],
        }

        state = build_planning_bridge_state(context, planning_mode="draft", force_ready=False)

        self.assertEqual(state["open_decisions"][0]["slot"], "hook_point")
        self.assertEqual(state["canonical_slot_state"]["priority_slots"][:3], ["hook_point", "story_direction", "core_message"])

    def test_build_bridge_state_reopens_targeted_slot_for_revision_request(self):
        context = {
            "projectId": "project-2",
            "planningSessionId": "planning-2",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "20대 직장인",
                "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                "core_problem": "무거워서 자주 못 꺼냄",
                "proof_points": ["초경량 설계"],
                "cta_goal": "상세페이지 클릭",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 20,
                "upload_platforms": ["YOUTUBE"],
            },
            "latestBrief": {
                "project_brief": {
                    "hook_direction": "문제 제기형",
                    "story_direction": "결과 먼저",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "target_reaction": "신뢰",
                    "cta_direction": "상세페이지 클릭",
                }
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "revision_note",
                    "content": "CTA를 더 직접적으로 바꿔줘",
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertEqual(state["current_target_slots"], ["cta_goal"])
        self.assertEqual(state["open_decisions"][0]["slot"], "cta_goal")
        self.assertTrue(state["open_decisions"][0]["reopened"])
        self.assertIn("cta_goal", state["canonical_slot_state"]["reopened_slots"])
        self.assertIn("cta_goal", state["canonical_slot_state"]["revision_target_canonical_slots"])


if __name__ == "__main__":
    unittest.main()
