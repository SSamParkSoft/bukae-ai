import unittest
from unittest.mock import AsyncMock, patch

from src.agent import workflow
from src.agent.nodes.analyzer_node import delta_plan_node
from src.agent.nodes.interviewer_node import interview_gap_node

TEST_JOB_ID = "550e8400-e29b-41d4-a716-446655440000"


class WorkflowConversationRegressionTest(unittest.TestCase):
    def _base_state(self) -> dict:
        state = workflow._build_initial_state(
            TEST_JOB_ID,
            {"total_cuts": 1},
            {"client_request": "청소기 홍보"},
            1,
            1,
            "v-test",
        )
        state["video_type"] = "상품홍보"
        state["required_slots"] = [
            "product_name",
            "core_message",
            "product_problem",
            "product_proof",
            "target_duration_sec",
            "target_audience",
            "style_preference",
            "cta_intent",
        ]
        state["missing_gaps"] = ["상품 정보", "기획 빈칸"]
        state["open_decisions"] = [
            {"slot": "product_name", "reason": "상품 정체가 있어야 훅을 맞출 수 있어요.", "priority": 10},
            {"slot": "core_message", "reason": "한 줄 메시지가 있어야 기획을 닫을 수 있어요.", "priority": 20},
            {"slot": "product_problem", "reason": "문제 제기형 훅에 필요한 정보예요.", "priority": 30},
            {"slot": "product_proof", "reason": "신뢰 근거가 있어야 설득력이 생겨요.", "priority": 40},
            {"slot": "target_duration_sec", "reason": "씬 밀도를 계산해야 해요.", "priority": 50},
            {"slot": "target_audience", "reason": "누구에게 말하는지 알아야 해요.", "priority": 60},
            {"slot": "style_preference", "reason": "레퍼런스 차용 강도를 정해야 해요.", "priority": 70},
            {"slot": "cta_intent", "reason": "마지막 행동 유도가 필요해요.", "priority": 80},
        ]
        return state

    def _issue_question(self, state: dict) -> dict:
        with patch("src.utils.status_logger.status_logger.push_log"):
            updates = workflow.asyncio.run(interview_gap_node(state))
        return workflow._merge_state(state, updates)

    def _resume_and_capture(self, snapshot: dict, answer: str) -> dict:
        captured_state: dict = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    answer,
                    snapshot,
                    1,
                    "v-test",
                )
            )
        return captured_state

    def test_product_promotion_conversation_flows_in_coherent_order(self):
        first_turn = self._issue_question(self._base_state())
        self.assertEqual(first_turn["current_interview_mode"], "phase1_product")
        self.assertIn("상품 이름이나 제품 종류를 알려주세요.", first_turn["current_question"])

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"product_name": "클린봇 로봇청소기"}),
        ):
            after_product_name = self._resume_and_capture(
                workflow._build_state_snapshot(first_turn),
                "클린봇 로봇청소기",
            )
        self.assertEqual(after_product_name["filled_slots"]["product_name"], "클린봇 로봇청소기")
        self.assertIsNone(after_product_name["current_question"])

        second_turn = self._issue_question(after_product_name)
        self.assertEqual(second_turn["current_interview_mode"], "phase1_product")
        self.assertIn("한마디로 기억하게 만들 포인트를 알려주세요.", second_turn["current_question"])

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다"}),
        ):
            after_core_message = self._resume_and_capture(
                workflow._build_state_snapshot(second_turn),
                "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            )
        self.assertEqual(
            after_core_message["filled_slots"]["core_message"],
            "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
        )

        third_turn = self._issue_question(after_core_message)
        self.assertEqual(third_turn["current_interview_mode"], "phase2_product_detail")
        self.assertIn("사람들이 가장 답답해하는 순간을 한 가지로 말해 주세요.", third_turn["current_question"])

    def test_ambiguous_face_plan_answer_requests_confirmation_then_commits(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "좋아요. 이제 촬영 설정을 맞출게요. 얼굴 노출 여부부터 정할게요. 얼굴 노출 여부를 알아야 시연 위주로 갈지, 직접 등장하는 구도로 갈지 정할 수 있어요. 얼굴 노출 방식 정보가 더 필요합니다. 얼굴이 나와도 괜찮은지 알려주세요.",
            "currentQuestionId": "q-face",
            "currentTargetSlots": ["face_plan"],
            "currentInterviewMode": "phase1_batch",
            "chatHistory": [{"role": "assistant", "content": "얼굴이 나와도 괜찮은지 알려주세요."}],
            "requiredSlots": ["face_plan"],
            "openDecisions": [{"slot": "face_plan", "reason": "얼굴 노출 방식이 필요합니다.", "priority": 10}],
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock, \
                patch("src.utils.status_logger.status_logger.push_log") as push_log_mock, \
                patch("src.agent.workflow._publish_human_approval_required") as approval_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "응 그럴거야",
                    state_snapshot,
                    1,
                    "v-test",
                )
            )

        execute_mock.assert_not_called()
        approval_mock.assert_called_once()
        confirmation_snapshot = push_log_mock.call_args.kwargs["extra_data"]["state_snapshot"]
        self.assertEqual(confirmation_snapshot["currentInterviewMode"], "answer_confirm")
        self.assertIn("얼굴 노출", confirmation_snapshot["currentQuestion"])

        committed = self._resume_and_capture(confirmation_snapshot, "네")
        self.assertEqual(committed["filled_slots"]["face_plan"], "얼굴 노출")
        self.assertEqual(committed["pending_confirmation"], {})

    def test_batch_question_collects_multiple_slots_in_one_turn(self):
        state = workflow._build_initial_state(
            TEST_JOB_ID,
            {"total_cuts": 1},
            {"client_request": "청소 팁 콘텐츠"},
            1,
            1,
            "v-test",
        )
        state["video_type"] = "정보튜토리얼"
        state["required_slots"] = [
            "target_duration_sec",
            "target_audience",
            "narration_type",
            "style_preference",
        ]
        state["missing_gaps"] = ["기획 빈칸"]
        state["open_decisions"] = [
            {"slot": "target_duration_sec", "reason": "영상 길이를 정해야 해요.", "priority": 10},
            {"slot": "target_audience", "reason": "시청자를 정해야 해요.", "priority": 20},
            {"slot": "narration_type", "reason": "전달 방식을 정해야 해요.", "priority": 30},
            {"slot": "style_preference", "reason": "스타일 방향을 정해야 해요.", "priority": 40},
        ]

        first_turn = self._issue_question(state)
        self.assertEqual(first_turn["current_interview_mode"], "phase1_batch")
        self.assertEqual(
            first_turn["current_target_slots"],
            ["target_duration_sec", "target_audience", "narration_type"],
        )
        self.assertIn("① 원하는 길이를 초 단위로 알려주세요.", first_turn["current_question"])
        self.assertIn("② 가장 잘 맞는 시청자를 알려주세요.", first_turn["current_question"])
        self.assertIn("③ 직접 녹음할지, AI 보이스로 갈지 알려주세요.", first_turn["current_question"])

        answered = self._resume_and_capture(
            workflow._build_state_snapshot(first_turn),
            "① 30초로 갈게요 ② 20대 자취생이요 ③ AI 보이스로 할게요",
        )

        self.assertEqual(answered["filled_slots"]["target_duration_sec"], 30)
        self.assertEqual(answered["filled_slots"]["target_audience"], "20대 자취생이요")
        self.assertEqual(answered["filled_slots"]["narration_type"], "AI_TTS")

    def test_brief_review_feedback_reopens_without_polluting_slots(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "지금까지 들은 내용을 이렇게 정리했어요.\n- 상품: 클린봇 로봇청소기\n- 핵심 장점: 퇴근하고도 바로 돌릴 수 있을 만큼 가볍다\n\n- 타겟 시청자: 40-50대 주부\n- 핵심 메시지: 가볍게 꺼내 바로 청소한다\n\n맞으면 '이대로 진행'이라고 답해 주세요. 바꾸고 싶은 점이 있으면 바로 말해 주세요.",
            "currentQuestionId": "q-brief-review",
            "currentInterviewMode": "brief_review",
            "creativeBrief": {
                "target_audience": "40-50대 주부",
                "core_message": "가볍게 꺼내 바로 청소한다",
            },
            "filledSlots": {
                "product_name": "클린봇 로봇청소기",
                "target_audience": "40-50대 주부",
                "core_message": "가볍게 꺼내 바로 청소한다",
            },
            "chatHistory": [{"role": "assistant", "content": "브리프 확인"}],
        }

        reopened = self._resume_and_capture(
            state_snapshot,
            "타겟은 30대 맞벌이 부부로 바꿔줘",
        )

        self.assertFalse(reopened["brief_review_done"])
        self.assertEqual(reopened["brief_review_feedback"], "타겟은 30대 맞벌이 부부로 바꿔줘")
        self.assertEqual(reopened["filled_slots"]["target_audience"], "40-50대 주부")
        self.assertIsNone(reopened["current_interview_mode"])

    def test_brief_review_feedback_reopens_targeted_follow_up_question(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "브리프 확인",
            "currentQuestionId": "q-brief-review",
            "currentInterviewMode": "brief_review",
            "videoType": "상품홍보",
            "requiredSlots": [
                "product_name",
                "core_message",
                "product_problem",
                "target_audience",
                "target_duration_sec",
            ],
            "filledSlots": {
                "product_name": "클린봇 로봇청소기",
                "core_message": "가볍게 꺼내 바로 청소한다",
                "product_problem": "먼지통 비울 때 손이 간다",
                "target_audience": "40-50대 주부",
                "target_duration_sec": 30,
            },
            "creativeBrief": {
                "video_type": "상품홍보",
                "product_name": "클린봇 로봇청소기",
                "target_audience": "40-50대 주부",
                "core_message": "가볍게 꺼내 바로 청소한다",
            },
            "chatHistory": [{"role": "assistant", "content": "브리프 확인"}],
        }

        reopened = self._resume_and_capture(
            state_snapshot,
            "타겟은 30대 맞벌이 부부로 바꿔줘",
        )
        replanned = delta_plan_node(reopened)
        next_turn = self._issue_question(replanned)

        self.assertEqual(next_turn["current_interview_mode"], "phase1_batch")
        self.assertIn("target_audience", next_turn["current_target_slots"])
        self.assertIn("30대 맞벌이 부부", next_turn["current_question"])
        self.assertIn("가장 잘 맞는 시청자", next_turn["current_question"])

    def test_brief_review_question_surfaces_recommended_direction_like_a_planner(self):
        state = self._base_state()
        state["required_slots"] = [
            "product_name",
            "core_message",
            "product_problem",
            "target_duration_sec",
            "target_audience",
            "cta_intent",
        ]
        state["filled_slots"] = {
            "product_name": "클린봇 로봇청소기",
            "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            "product_problem": "먼지통 비울 때 손이 더 간다",
            "target_audience": "30대 맞벌이 부부",
            "target_duration_sec": 30,
        }
        state["creative_brief"] = {
            "video_type": "상품홍보",
            "product_name": "클린봇 로봇청소기",
            "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            "target_audience": "30대 맞벌이 부부",
        }
        state["creative_brief_review"] = {
            "confirmed_summary": "- 타겟 시청자: 30대 맞벌이 부부\n- 핵심 메시지: 퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            "proposed_summary": "문제 공감 뒤 바로 해결 장면으로 수렴하는 방향",
            "final_angle": "문제 공감 후 즉시 해결 전환형",
            "hook_line": "청소 끝났는데 왜 손이 더 갈까요?",
            "must_keep_signals": ["문제 공감", "빠른 제품 노출"],
            "risk_checks": ["과장 효능 표현 금지"],
        }
        state["product_facts"] = {"product_name": "클린봇 로봇청소기"}
        state["candidate_angles"] = ["문제 제기 -> 해결"]
        state["open_decisions"] = [{"slot": "cta_intent", "reason": "마지막 행동 유도가 필요해요.", "priority": 80}]
        state["decision_cards"] = [{"slot": "cta_intent", "goal": "마지막 행동 유도를 확정한다.", "status": "open"}]

        turn = self._issue_question(state)

        self.assertEqual(turn["current_interview_mode"], "brief_review")
        self.assertIn("제작 브리프로 묶어봤어요", turn["current_question"])
        self.assertIn("첫 훅은", turn["current_question"])
        self.assertIn("꼭 살릴 신호", turn["current_question"])
        self.assertIn("다음 제작 단계로 넘어갈게요", turn["current_question"])


if __name__ == "__main__":
    unittest.main()
