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
        self.assertEqual(state["claim_safety_report"], {})
        self.assertEqual(state["decision_cards"], [])
        self.assertEqual(state["product_facts"], {})

    def test_hydrate_state_reads_product_facts(self):
        state = workflow._hydrate_state(
            "job-123",
            {
                "skeletonData": {},
                "productInfo": {},
                "productFacts": {"product_name": "무선 청소기", "completeness_score": 0.8},
                "planningMode": "delta",
                "generationReviewScore": {"approved": True, "benchmark_fit_score": 4},
            },
        )

        self.assertEqual(state["product_facts"]["product_name"], "무선 청소기")
        self.assertEqual(state["product_facts"]["completeness_score"], 0.8)
        self.assertEqual(state["planning_mode"], "delta")
        self.assertTrue(state["generation_review_score"]["approved"])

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
                Mock(return_value={"missing_gaps": ["타겟 고객"], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                AsyncMock(return_value={"current_question": "질문"}),
                AsyncMock(),
                AsyncMock(),
                AsyncMock(),
            ),
        ) as get_nodes_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["current_question"], "질문")
        analyzer_mock, delta_mock, claim_mock, interview_mock, reviewer_mock, strategist_mock, generator_mock = get_nodes_mock.return_value
        analyzer_mock.assert_awaited_once()
        delta_mock.assert_not_called()
        claim_mock.assert_called_once()
        interview_mock.assert_awaited_once()
        reviewer_mock.assert_not_called()
        strategist_mock.assert_not_called()
        generator_mock.assert_not_called()

    def test_execute_workflow_runs_generator_when_no_gap_exists(self):
        initial_state = workflow._build_initial_state("job-123", {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": []}),
                Mock(return_value={"missing_gaps": [], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                AsyncMock(),
                AsyncMock(return_value={"creative_brief_review": {"final_angle": "각도"}}),
                AsyncMock(return_value={"shot_strategy": {"opening_hook": "훅"}}),
                AsyncMock(return_value={"final_filming_guide": {"ok": True}, "final_script": "script"}),
            ),
        ), patch("src.agent.workflow._finalize_epic4_workflow", new=Mock()) as finalize_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["final_script"], "script")
        self.assertEqual(result["creative_brief_review"]["final_angle"], "각도")
        self.assertEqual(result["shot_strategy"]["opening_hook"], "훅")
        finalize_mock.assert_called_once()

    def test_execute_workflow_uses_delta_planner_on_resume_turn(self):
        state = workflow._build_initial_state("job-123", {"total_cuts": 1}, {"client_request": "상품"})
        state["chat_history"] = [{"role": "assistant", "content": "질문"}]

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["should-not-run"]}),
                Mock(return_value={"missing_gaps": ["타겟 고객"], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                AsyncMock(return_value={"current_question": "질문"}),
                AsyncMock(),
                AsyncMock(),
                AsyncMock(),
            ),
        ) as get_nodes_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(state))

        analyzer_mock, delta_mock, claim_mock, interview_mock, reviewer_mock, strategist_mock, generator_mock = get_nodes_mock.return_value
        analyzer_mock.assert_not_called()
        delta_mock.assert_called_once()
        claim_mock.assert_called_once()
        interview_mock.assert_awaited_once()
        reviewer_mock.assert_not_called()
        strategist_mock.assert_not_called()
        generator_mock.assert_not_called()
        self.assertEqual(result["current_question"], "질문")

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

    def test_resume_updates_decision_cards_from_answer(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "상품 이름을 알려주세요",
            "currentQuestionId": "q-product",
            "currentTargetSlots": ["product_name"],
            "chatHistory": [{"role": "assistant", "content": "상품 이름을 알려주세요"}],
            "requiredSlots": ["product_name", "core_message"],
            "openDecisions": [{"slot": "product_name", "reason": "상품명이 필요합니다.", "priority": 10}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "무선 청소기",
                    state_snapshot,
                    None,
                    None,
                )
            )

        by_slot = {card["slot"]: card for card in captured_state["decision_cards"]}
        self.assertEqual(captured_state["filled_slots"]["product_name"], "무선 청소기")
        self.assertEqual(by_slot["product_name"]["status"], "confirmed")

    def test_resume_requests_confirmation_for_short_inferred_face_answer(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "얼굴을 보여줄지 알려주세요",
            "currentQuestionId": "q-face",
            "currentTargetSlots": ["face_plan"],
            "chatHistory": [{"role": "assistant", "content": "얼굴을 보여줄지 알려주세요"}],
            "requiredSlots": ["face_plan"],
            "openDecisions": [{"slot": "face_plan", "reason": "얼굴 노출 방식이 필요합니다.", "priority": 10}],
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock, patch("src.utils.status_logger.status_logger.push_log"):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "응 그럴거야",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()

    def test_resume_confirmation_accepts_pending_slots(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "제가 이해한 건 얼굴 노출이라는 뜻이에요.",
            "currentQuestionId": "confirm-q-face",
            "currentTargetSlots": ["face_plan"],
            "currentInterviewMode": "answer_confirm",
            "pendingConfirmation": {
                "slots": {"face_plan": "얼굴 노출"},
                "slot_preferences": {
                    "face_plan": {
                        "decision_mode": "user_provided",
                        "raw_answer": "응 그럴거야",
                        "value": "얼굴 노출",
                    }
                },
            },
            "chatHistory": [{"role": "assistant", "content": "제가 이해한 건 얼굴 노출이라는 뜻이에요."}],
            "requiredSlots": ["face_plan"],
            "openDecisions": [{"slot": "face_plan", "reason": "얼굴 노출 방식이 필요합니다.", "priority": 10}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "네",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["face_plan"], "얼굴 노출")
        self.assertEqual(captured_state["pending_confirmation"], {})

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

    def test_resume_resolves_claim_safety_answer_as_concept(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "실제 기능인지 콘셉트인지 알려주세요.",
            "currentQuestionId": "q-claim",
            "currentInterviewMode": "claim_safety",
            "claimSafetyReport": {
                "status": "clarify",
                "risky_claims": ["핵융합"],
                "question": "실제 기능인지 콘셉트인지 알려주세요.",
            },
            "chatHistory": [{"role": "assistant", "content": "실제 기능인지 콘셉트인지 알려주세요."}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    "job-123",
                    "콘셉트로 넣은 표현이야",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertEqual(captured_state["claim_safety_report"]["status"], "resolved")
        self.assertEqual(captured_state["claim_safety_report"]["resolution"], "concept_only")


if __name__ == "__main__":
    unittest.main()
