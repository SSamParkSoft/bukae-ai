import unittest
from unittest.mock import AsyncMock, Mock, patch

from src.agent import workflow


class WorkflowTest(unittest.TestCase):
    def test_hydrate_state_requires_snapshot(self):
        with self.assertRaises(ValueError):
            workflow._hydrate_state("job-123", None)

    def test_hydrate_state_builds_agent_state_from_snapshot(self):
        state = workflow._hydrate_state(
            "job-123",
            {
                "skeletonData": {"total_cuts": 12},
                "productInfo": {"client_request": "상품 설명"},
                "chatHistory": [{"role": "assistant", "content": "질문"}],
                "missingGaps": ["타겟 고객"],
                "currentQuestion": "질문",
                "videoType": "상품홍보",
                "isBatchDone": True,
            },
        )

        self.assertEqual(state["job_id"], "job-123")
        self.assertIsNone(state["state_version"])
        self.assertEqual(state["skeleton_data"]["total_cuts"], 12)
        self.assertEqual(state["product_info"]["client_request"], "상품 설명")
        self.assertEqual(state["chat_history"][0]["content"], "질문")
        self.assertEqual(state["missing_gaps"], ["타겟 고객"])
        self.assertEqual(state["current_question"], "질문")
        self.assertEqual(state["video_type"], "상품홍보")
        self.assertTrue(state["is_batch_done"])
        self.assertEqual(state["filled_slots"], {})
        self.assertEqual(state["trace_log"], [])
        self.assertIsNone(state["analysis_evidence_summary"])

    def test_hydrate_state_prefers_explicit_runtime_versions(self):
        state = workflow._hydrate_state(
            "job-123",
            {
                "skeletonData": {"total_cuts": 12},
                "productInfo": {"client_request": "상품 설명"},
                "stateVersion": 1,
                "workflowVersion": "v1",
            },
            4,
            "v2",
        )

        self.assertEqual(state["state_version"], 4)
        self.assertEqual(state["workflow_version"], "v2")

    def test_merge_state_merges_filled_slots_and_trace_log(self):
        state = workflow._build_initial_state("job-123", {}, {})
        merged = workflow._merge_state(
            state,
            {
                "filled_slots": {"target_audience": "20대 여성"},
                "trace_log": [{"event_type": "QUESTION"}],
            },
        )
        merged = workflow._merge_state(
            merged,
            {
                "filled_slots": {"target_duration_sec": 30},
                "trace_log": [{"event_type": "ANSWER"}],
            },
        )

        self.assertEqual(merged["filled_slots"]["target_audience"], "20대 여성")
        self.assertEqual(merged["filled_slots"]["target_duration_sec"], 30)
        self.assertEqual(len(merged["trace_log"]), 2)

    def test_hydrate_state_reads_analysis_evidence_summary(self):
        state = workflow._hydrate_state(
            "job-123",
            {
                "skeletonData": {},
                "productInfo": {},
                "analysisEvidenceSummary": {"headline": "요약"},
            },
        )

        self.assertEqual(state["analysis_evidence_summary"]["headline"], "요약")

    def test_execute_workflow_stops_after_interviewer_when_gap_exists(self):
        initial_state = workflow._build_initial_state("job-123", {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["타겟 고객"]}),
                AsyncMock(return_value={"current_question": "질문"}),
                AsyncMock(),
                AsyncMock(),
            ),
        ) as get_nodes_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["current_question"], "질문")
        _, interview_mock, reviewer_mock, generator_mock = get_nodes_mock.return_value
        interview_mock.assert_awaited_once()
        reviewer_mock.assert_not_called()
        generator_mock.assert_not_called()

    def test_execute_workflow_runs_generator_when_no_gap_exists(self):
        initial_state = workflow._build_initial_state("job-123", {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": []}),
                AsyncMock(),
                AsyncMock(return_value={"creative_brief_review": {"final_angle": "각도"}}),
                AsyncMock(return_value={"final_filming_guide": {"ok": True}, "final_script": "script"}),
            ),
        ), patch("src.agent.workflow._finalize_epic4_workflow", new=Mock()) as finalize_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["final_script"], "script")
        self.assertEqual(result["creative_brief_review"]["final_angle"], "각도")
        finalize_mock.assert_called_once()

    def test_resume_marks_final_confirm_done_when_user_says_no_more_input(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "추가로 더 강조할 내용이 있나요?",
            "currentQuestionId": "q-final",
            "currentTargetSlots": [],
            "chatHistory": [{"role": "assistant", "content": "추가로 더 강조할 내용이 있나요?"}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "없어요. 이대로 충분해요",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertTrue(captured_state["is_final_confirm_done"])

    def test_resume_uses_preserved_target_slots_to_fill_structured_slots(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "질문",
            "currentQuestionId": "q-phase1",
            "currentTargetSlots": ["face_plan", "narration_type", "target_duration_sec", "target_audience"],
            "chatHistory": [{"role": "assistant", "content": "질문"}],
            "filledSlots": {"core_message": "가성비 청소기"},
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "얼굴 나올거고 tts사용하고 한 30초로 할거고 타겟 시청자는 너가 선별해줘",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertEqual(captured_state["filled_slots"]["core_message"], "가성비 청소기")
        self.assertEqual(captured_state["filled_slots"]["face_plan"], "얼굴 노출")
        self.assertEqual(captured_state["filled_slots"]["narration_type"], "AI_TTS")
        self.assertEqual(captured_state["filled_slots"]["target_duration_sec"], 30)
        self.assertEqual(captured_state["current_target_slots"], [])
        self.assertIsNone(captured_state["current_question"])

    def test_resume_marks_brief_review_done_when_user_accepts_summary(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "브리프 확인",
            "currentQuestionId": "q-brief",
            "currentInterviewMode": "brief_review",
            "creativeBrief": {"video_type": "상품홍보", "core_message": "핵심"},
            "chatHistory": [{"role": "assistant", "content": "브리프 확인"}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "좋아요, 이대로 진행해줘",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertTrue(captured_state["brief_review_done"])
        self.assertIsNone(captured_state["current_interview_mode"])


if __name__ == "__main__":
    unittest.main()
