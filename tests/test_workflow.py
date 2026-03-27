import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from src.agent import workflow
from src.utils.storage_paths import build_artifact_manifest_storage_key, build_artifact_storage_key

TEST_JOB_ID = "550e8400-e29b-41d4-a716-446655440000"


class WorkflowTest(unittest.TestCase):
    def test_hydrate_state_requires_snapshot(self):
        with self.assertRaises(ValueError):
            workflow._hydrate_state(TEST_JOB_ID, None)

    def test_hydrate_state_builds_agent_state_from_snapshot(self):
        state = workflow._hydrate_state(
            TEST_JOB_ID,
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

        self.assertEqual(state["job_id"], TEST_JOB_ID)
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
        self.assertEqual(state["person_identity_hint"], {})
        self.assertEqual(state["decision_cards"], [])
        self.assertEqual(state["product_facts"], {})
        self.assertEqual(state["session_memory"]["chat_turn_count"], 1)
        self.assertEqual(state["session_memory"]["known_facts"]["video_type"], "상품홍보")
        self.assertEqual(state["long_term_memory"], {})
        self.assertIn("tone_profile", state["brand_persona"])

    def test_hydrate_state_reads_product_facts(self):
        state = workflow._hydrate_state(
            TEST_JOB_ID,
            {
                "skeletonData": {},
                "productInfo": {},
                "productFacts": {"product_name": "무선 청소기", "completeness_score": 0.8},
                "sessionMemory": {"chat_turn_count": 2},
                "longTermMemory": {"brand_name": "CleanBot"},
                "brandPersona": {"tone_profile": "짧고 분명하게"},
                "planningMode": "delta",
                "personIdentityHint": {"status": "medium", "candidate_name": "윤석열"},
                "generationReviewScore": {"approved": True, "benchmark_fit_score": 4},
            },
        )

        self.assertEqual(state["product_facts"]["product_name"], "무선 청소기")
        self.assertEqual(state["product_facts"]["completeness_score"], 0.8)
        self.assertEqual(state["session_memory"]["chat_turn_count"], 2)
        self.assertEqual(state["long_term_memory"]["brand_name"], "CleanBot")
        self.assertEqual(state["brand_persona"]["tone_profile"], "짧고 분명하게")
        self.assertEqual(state["planning_mode"], "delta")
        self.assertEqual(state["person_identity_hint"]["candidate_name"], "윤석열")
        self.assertTrue(state["generation_review_score"]["approved"])
        self.assertEqual(state["filled_slots"]["product_name"], "무선 청소기")

    def test_hydrate_state_reads_planning_payloads(self):
        state = workflow._hydrate_state(
            TEST_JOB_ID,
            {
                "skeletonData": {},
                "productInfo": {"client_request": "청소기 홍보"},
                "planningInput": {
                    "project_context": {
                        "project_id": TEST_JOB_ID,
                        "category": "PRODUCT_PROMOTION",
                        "planning_mode": "initial",
                    },
                    "benchmark_profile": {
                        "video_type": "PRODUCT_PROMOTION",
                        "hook_summary": "문제 제기형 훅",
                        "edit_pace": "fast",
                    },
                    "benchmark_dna": {
                        "hook_pattern": {"type": "problem_first", "strength": 0.7, "time_window_sec": [0.0, 2.5]},
                        "edit_rhythm": {"pace": "fast", "avg_cut_sec": 1.8, "tempo_curve": "front_loaded"},
                        "persuasion_pattern": {"structure": ["hook", "problem", "cta"]},
                    },
                    "reference_selection": {"selected_dimensions": ["structure"]},
                    "intake_context": {
                        "category": "PRODUCT_PROMOTION",
                        "required_fields_completed": False,
                        "missing_fields": ["cta_intent"],
                    },
                    "product_fact_sheet": {
                        "product_name": "무선 청소기",
                        "core_problem": "무거워서 꺼내기 귀찮다",
                        "core_benefits": ["가볍다"],
                        "target_customer": "1인가구",
                        "cta_goal": "상세페이지 클릭 유도",
                    },
                    "project_brief_draft": {
                        "objective": "PRODUCT_PROMOTION",
                        "target_audience": "1인가구",
                        "core_message": "가볍게 꺼내 쓴다",
                    },
                    "adaptation_rules": {"keep_rules": ["빠른 템포"], "change_rules": ["문구 재작성"]},
                    "risk_report": {
                        "risk_items": [
                            {
                                "type": "copy_risk",
                                "severity": "low",
                                "description": "문구는 새로 써야 함",
                            }
                        ]
                    },
                    "planning_context": {"planning_status": "WAITING_FOR_USER", "messages": []},
                },
                "planningOutput": {
                    "planning_status": "WAITING_FOR_USER",
                    "candidate_angles": [
                        {
                            "angle_id": "angle_1",
                            "title": "문제 제기형",
                            "summary": "문제 제기 후 제품 노출",
                            "why_it_fits": ["빠른 템포와 맞음"],
                            "tradeoffs": ["감성 톤이 줄 수 있음"],
                            "recommended": True,
                        }
                    ],
                    "decision_cards": [],
                    "clarifying_questions": [
                        {
                            "question_id": "q_cta_intent",
                            "title": "CTA 방향",
                            "question": "CTA를 더 직접적으로 할까요?",
                            "question_type": "short_text",
                            "options": [],
                            "required": True,
                        }
                    ],
                    "updated_brief_draft": {
                        "objective": "PRODUCT_PROMOTION",
                        "target_audience": "1인가구",
                        "core_message": "가볍게 꺼내 쓴다",
                        "hook_direction": "문제 제기형",
                        "cta_direction": "상세페이지 클릭 유도",
                    },
                    "updated_adaptation_rules": {
                        "keep_rules": ["빠른 템포"],
                        "change_rules": ["문구 재작성"],
                        "copy_guardrails": ["자막 직접 재사용 금지"],
                    },
                    "updated_risk_report": {
                        "copy_risk_level": "low",
                        "claim_risk_level": "low",
                        "risk_items": [
                            {
                                "type": "copy_risk",
                                "severity": "low",
                                "description": "문구는 새로 써야 함",
                            }
                        ],
                        "safe_borrowing_rules": ["자막은 새로 작성"],
                    },
                    "planning_summary": "문제 제기형 훅을 유지하되 CTA는 조금 더 직접적으로 정리하면 됩니다.",
                    "ready_for_approval": False,
                },
            },
        )

        self.assertEqual(state["planning_input_payload"]["project_context"]["category"], "PRODUCT_PROMOTION")
        self.assertEqual(state["planning_status"], "WAITING_FOR_USER")
        self.assertEqual(state["clarifying_questions"][0]["question_id"], "q_cta_intent")
        self.assertEqual(state["updated_adaptation_rules"]["keep_rules"], ["빠른 템포"])
        self.assertFalse(state["ready_for_approval"])

    def test_apply_product_facts_to_state_maps_slots(self):
        state = workflow._apply_product_facts_to_state(
            {
                "filled_slots": {},
                "product_facts": {
                    "product_name": "CleanBot R7 Pro",
                    "reference_url": "https://example.com/product",
                    "primary_benefits": ["자동 먼지 비움", "6000Pa 흡입력"],
                    "problem_statement": "배터리가 빨리 꺼지는 불편",
                    "proof_points": ["20% 할인", "후기 평점 4.8"],
                    "cta_goal": "구매 유도",
                    "target_audience_hint": "20~40대 실사용자",
                },
            }
        )

        self.assertEqual(state["filled_slots"]["product_name"], "CleanBot R7 Pro")
        self.assertEqual(state["filled_slots"]["product_url"], "https://example.com/product")
        self.assertEqual(state["filled_slots"]["core_message"], "자동 먼지 비움")
        self.assertEqual(state["filled_slots"]["product_problem"], "배터리가 빨리 꺼지는 불편")
        self.assertIn("20% 할인", state["filled_slots"]["product_proof"])
        self.assertEqual(state["filled_slots"]["cta_intent"], "구매 유도")

    def test_sanitize_interpreted_slots_rejects_promotional_core_message(self):
        sanitized = workflow._sanitize_interpreted_slots(
            {
                "core_message": "지금 20% 할인 중이에요",
                "product_proof": "후기 평점 4.8",
                "cta_intent": "지금 구매해 주세요",
            }
        )

        self.assertNotIn("core_message", sanitized)
        self.assertIn("product_proof", sanitized)
        self.assertIn("cta_intent", sanitized)

    def test_sanitize_interpreted_slots_rejects_non_problem_problem(self):
        sanitized = workflow._sanitize_interpreted_slots(
            {
                "product_problem": "자동으로 청소해줘서 편해요",
                "core_message": "자동으로 청소해줘서 편해요",
            }
        )

        self.assertNotIn("product_problem", sanitized)
        self.assertIn("core_message", sanitized)

    def test_sanitize_interpreted_slots_normalizes_duration_value(self):
        sanitized = workflow._sanitize_interpreted_slots(
            {
                "target_duration_sec": "30초로해",
            }
        )

        self.assertEqual(sanitized["target_duration_sec"], 30)

    def test_sanitize_interpreted_slots_normalizes_narration_and_face_aliases(self):
        sanitized = workflow._sanitize_interpreted_slots(
            {
                "narration_type": "AI_voice",
                "face_plan": "나와도 돼",
            }
        )

        self.assertEqual(sanitized["narration_type"], "AI_TTS")
        self.assertEqual(sanitized["face_plan"], "얼굴 노출")

    def test_load_long_term_memory_from_product_info(self):
        state = workflow._build_initial_state(
            TEST_JOB_ID,
            {},
            {"brandProfile": {"brand_name": "CleanBot", "preferred_tone": "실용적"}},
        )

        self.assertEqual(state["long_term_memory"]["brand_name"], "CleanBot")
        self.assertEqual(state["long_term_memory"]["preferred_tone"], "실용적")

    def test_hydrate_state_prefers_explicit_runtime_versions(self):
        state = workflow._hydrate_state(
            TEST_JOB_ID,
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
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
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

    def test_record_interview_state_transition_appends_trace_entry(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})

        workflow._record_interview_state_transition(
            state,
            from_mode="brief_review",
            to_mode="generator",
            reason="brief review approved",
        )

        self.assertEqual(state["trace_log"][-1]["event_type"], "INTERVIEW_STATE_TRANSITION")
        self.assertEqual(state["trace_log"][-1]["from_mode"], "brief_review")
        self.assertEqual(state["trace_log"][-1]["to_mode"], "generator")
        self.assertEqual(state["trace_log"][-1]["reason"], "brief review approved")

    def test_record_answer_received_and_interpreted_append_trace_entries(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state["current_question_id"] = "q-1"

        workflow._record_answer_received(
            state,
            mode="phase1_product",
            raw_answer="무선 청소기",
        )
        workflow._record_answer_interpreted(
            state,
            mode="phase1_product",
            target_slots=["product_name"],
            provider="hybrid",
            extracted_slots={"product_name": "무선 청소기"},
            accepted=True,
            reason="slot extraction complete",
        )

        self.assertEqual(state["trace_log"][-2]["event_type"], "INTERVIEW_ANSWER_RECEIVED")
        self.assertEqual(state["trace_log"][-2]["raw"], "무선 청소기")
        self.assertEqual(state["trace_log"][-2]["interview_mode"], "phase1_product")
        self.assertEqual(state["trace_log"][-1]["event_type"], "INTERVIEW_ANSWER_INTERPRETED")
        self.assertEqual(state["trace_log"][-1]["outcome"], "accepted")
        self.assertEqual(state["trace_log"][-1]["reason"], "slot extraction complete")
        self.assertEqual(state["trace_log"][-1]["extracted_slots"]["product_name"], "무선 청소기")

    def test_record_interview_mode_event_appends_normalized_trace_entry(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state["current_question_id"] = "confirm-1"

        workflow._record_interview_mode_event(
            state,
            event_type="INTERVIEW_CONFIRM_ACCEPTED",
            mode="answer_confirm",
            outcome="accepted",
            reason="confirmation accepted",
            answer="네",
            target_slots=["face_plan"],
            confirmed_slots={"face_plan": "얼굴 노출"},
        )

        self.assertEqual(state["trace_log"][-1]["event_type"], "INTERVIEW_CONFIRM_ACCEPTED")
        self.assertEqual(state["trace_log"][-1]["question_id"], "confirm-1")
        self.assertEqual(state["trace_log"][-1]["interview_mode"], "answer_confirm")
        self.assertEqual(state["trace_log"][-1]["outcome"], "accepted")
        self.assertEqual(state["trace_log"][-1]["reason"], "confirmation accepted")
        self.assertEqual(state["trace_log"][-1]["target_slots"], ["face_plan"])
        self.assertEqual(state["trace_log"][-1]["text_hash"], workflow._trace_text_hash("네"))
        self.assertEqual(state["trace_log"][-1]["confirmed_slots"]["face_plan"], "얼굴 노출")

    def test_hydrate_state_reads_analysis_evidence_summary(self):
        state = workflow._hydrate_state(
            TEST_JOB_ID,
            {
                "skeletonData": {},
                "productInfo": {},
                "analysisEvidenceSummary": {"headline": "요약"},
            },
        )

        self.assertEqual(state["analysis_evidence_summary"]["headline"], "요약")

    def test_normalize_legacy_phase0_answer_maps_video_type_text_to_style_preference(self):
        answer_signals = {
            "extracted_slots": {"video_type": "편집 구조만 참고할게요"},
            "slot_preferences": {
                "video_type": {
                    "decision_mode": "user_provided",
                    "confidence": 0.95,
                    "raw_answer": "편집 구조만 참고할게요",
                    "value": "편집 구조만 참고할게요",
                }
            },
            "delegated_slots": [],
        }

        normalized = workflow._normalize_legacy_phase0_answer(answer_signals, ["video_type"])

        self.assertNotIn("video_type", normalized["extracted_slots"])
        self.assertEqual(normalized["extracted_slots"]["style_preference"], "편집 구조만 참고할게요")
        self.assertNotIn("video_type", normalized["slot_preferences"])
        self.assertEqual(
            normalized["slot_preferences"]["style_preference"]["value"],
            "편집 구조만 참고할게요",
        )

    def test_resolve_resume_target_slots_recovers_phase0_video_type(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "current_interview_mode": "phase0_purpose",
            "video_type": "미분류",
            "required_slots": ["target_duration_sec", "target_audience", "core_message", "style_preference", "narration_type", "face_plan"],
            "filled_slots": {},
        })

        self.assertEqual(workflow._resolve_resume_target_slots(state), ["video_type"])

    def test_resolve_resume_target_slots_recovers_phase1_batch_bundle(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "current_interview_mode": "phase1_batch",
            "video_type": "상품홍보",
            "required_slots": ["target_duration_sec", "target_audience", "core_message", "style_preference", "narration_type", "face_plan"],
            "filled_slots": {"style_preference": "편집 구조만 참고", "core_message": "핵심 메시지"},
        })

        self.assertEqual(
            workflow._resolve_resume_target_slots(state),
            ["target_duration_sec", "target_audience", "narration_type"],
        )

    def test_resolve_resume_target_slots_recovers_from_current_question_when_mode_is_missing(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "current_question": "원하는 길이를 초 단위로 알려주세요.",
            "current_interview_mode": None,
            "current_target_slots": [],
        })

        self.assertEqual(workflow._resolve_resume_target_slots(state), ["target_duration_sec"])

    def test_resolve_resume_target_slots_recovers_multiple_slots_from_numbered_question(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "current_question": (
                "좋아요. 이제 촬영 설정을 맞출게요.\n"
                "① 원하는 길이를 초 단위로 알려주세요.\n"
                "② 가장 잘 맞는 시청자를 알려주세요.\n"
                "③ 직접 녹음할지, AI 보이스로 갈지 알려주세요."
            ),
            "current_interview_mode": None,
            "current_target_slots": [],
        })

        self.assertEqual(
            workflow._resolve_resume_target_slots(state),
            ["target_duration_sec", "target_audience", "narration_type"],
        )

    def test_resolve_resume_target_slots_does_not_parse_brief_review_question_when_mode_is_missing(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "current_question": "지금까지 들은 내용을 바탕으로 이렇게 이해했어요.\n- 타겟 시청자: 40-50대 주부\n맞으면 '이대로 진행'이라고 답해 주세요.",
            "current_interview_mode": None,
            "current_target_slots": [],
        })

        self.assertEqual(workflow._resolve_resume_target_slots(state), [])

    def test_execute_workflow_stops_after_interviewer_when_gap_exists(self):
        initial_state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["타겟 고객"]}),
                Mock(return_value={"missing_gaps": ["타겟 고객"], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
                AsyncMock(return_value={"current_question": "질문"}),
                AsyncMock(),
                AsyncMock(),
                AsyncMock(),
            ),
        ) as get_nodes_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["current_question"], "질문")
        analyzer_mock, delta_mock, claim_mock, identity_mock, interview_mock, reviewer_mock, strategist_mock, generator_mock = get_nodes_mock.return_value
        analyzer_mock.assert_awaited_once()
        delta_mock.assert_not_called()
        claim_mock.assert_called_once()
        identity_mock.assert_called_once()
        interview_mock.assert_awaited_once()
        reviewer_mock.assert_not_called()
        strategist_mock.assert_not_called()
        generator_mock.assert_not_called()

    def test_execute_workflow_runs_generator_when_no_gap_exists(self):
        initial_state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": []}),
                Mock(return_value={"missing_gaps": [], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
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

    def test_execute_workflow_continues_to_generator_when_interviewer_skips_question(self):
        initial_state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})
        initial_state["chat_history"] = [{"role": "assistant", "content": f"turn-{index}"} for index in range(10)]
        initial_state["open_decisions"] = [{"slot": "narration_type", "reason": "나레이션 결정", "priority": 10}]

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["나레이션"]}),
                Mock(return_value={"missing_gaps": ["나레이션"], "video_type": "미분류", "open_decisions": [{"slot": "narration_type", "reason": "나레이션 결정", "priority": 10}]}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
                AsyncMock(return_value={"current_question": None}),
                AsyncMock(return_value={"creative_brief_review": {"final_angle": "각도"}}),
                AsyncMock(return_value={"shot_strategy": {"opening_hook": "훅"}}),
                AsyncMock(return_value={"final_filming_guide": {"ok": True}, "final_script": "script"}),
            ),
        ), patch("src.agent.workflow._finalize_epic4_workflow", new=Mock()) as finalize_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertEqual(result["final_script"], "script")
        finalize_mock.assert_called_once()

    def test_route_after_analysis_stops_interview_after_max_substantive_turns(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "trace_log": [
                {"event_type": "INTERVIEW_QUESTION", "interview_mode": "phase1_batch", "question_id": f"q-{index}"}
                for index in range(10)
            ],
            "open_decisions": [{"slot": "narration_type", "reason": "나레이션 결정", "priority": 10}],
            "creative_brief": {"video_type": "미분류"},
        })

        self.assertEqual(workflow.route_after_analysis(state), "generator")

    def test_route_after_analysis_ignores_confirmation_turns_for_limit(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {}, {})
        state.update({
            "trace_log": [
                {"event_type": "INTERVIEW_QUESTION", "interview_mode": "phase1_batch", "question_id": f"q-{index}"}
                for index in range(9)
            ] + [
                {"event_type": "INTERVIEW_CONFIRM_REQUESTED", "interview_mode": "answer_confirm", "question_id": "confirm-1"},
                {"event_type": "INTERVIEW_CONFIRM_ACCEPTED", "interview_mode": "answer_confirm", "question_id": "confirm-1"},
            ],
            "open_decisions": [{"slot": "narration_type", "reason": "나레이션 결정", "priority": 10}],
            "creative_brief": {"video_type": "미분류"},
        })

        self.assertEqual(workflow.route_after_analysis(state), "interviewer")

    def test_resume_skips_terminal_snapshot(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {},
            "runMetadata": {"run_id": "run-1", "terminal_status": "COMPLETED"},
            "finalFilmingGuide": {"ok": True},
            "finalScript": "done",
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "중복 답변",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()

    def test_resume_skips_terminal_snapshot_when_urls_exist(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {},
            "jobStatus": "COMPLETED",
            "guideUrl": "https://cdn.example.com/guide.json",
            "scriptUrl": "https://cdn.example.com/script.md",
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "중복 답변",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()

    def test_execute_workflow_uses_delta_planner_on_resume_turn(self):
        state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})
        state["chat_history"] = [{"role": "assistant", "content": "질문"}]

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["should-not-run"]}),
                Mock(return_value={"missing_gaps": ["타겟 고객"], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
                AsyncMock(return_value={"current_question": "질문"}),
                AsyncMock(),
                AsyncMock(),
                AsyncMock(),
            ),
        ) as get_nodes_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(state))

        analyzer_mock, delta_mock, claim_mock, identity_mock, interview_mock, reviewer_mock, strategist_mock, generator_mock = get_nodes_mock.return_value
        analyzer_mock.assert_not_called()
        delta_mock.assert_called_once()
        claim_mock.assert_called_once()
        identity_mock.assert_called_once()
        interview_mock.assert_awaited_once()
        reviewer_mock.assert_not_called()
        strategist_mock.assert_not_called()
        generator_mock.assert_not_called()
        self.assertEqual(result["current_question"], "질문")

    def test_execute_workflow_publishes_human_approval_when_interviewer_requests_input(self):
        initial_state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": ["타겟 고객"]}),
                Mock(return_value={"missing_gaps": ["타겟 고객"], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
                AsyncMock(return_value={
                    "current_question": "질문",
                    "current_interview_mode": "claim_safety",
                }),
                AsyncMock(),
                AsyncMock(),
                AsyncMock(),
            ),
        ), patch("src.agent.workflow._publish_human_approval_required") as approval_mock:
            workflow.asyncio.run(workflow._execute_workflow(initial_state))

        approval_mock.assert_called_once()
        published_state = approval_mock.call_args.args[0]
        self.assertEqual(published_state["current_question"], "질문")
        self.assertEqual(approval_mock.call_args.kwargs["reason"], "질문")
        self.assertNotIn("approval_type", approval_mock.call_args.kwargs)

    def test_resume_confirmation_publishes_human_approval_required(self):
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

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock, \
                patch("src.utils.status_logger.status_logger.push_log"), \
                patch("src.agent.workflow._publish_human_approval_required") as approval_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "응 그럴거야",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()
        approval_mock.assert_called_once()
        self.assertEqual(approval_mock.call_args.kwargs["reason"], "answer confirmation requested")
        self.assertNotIn("approval_type", approval_mock.call_args.kwargs)

    def test_derive_human_approval_type_maps_interview_modes(self):
        self.assertEqual(
            workflow._derive_human_approval_type({
                "current_interview_mode": "claim_safety",
                "current_target_slots": [],
            }),
            "claim_safety_clarification",
        )
        self.assertEqual(
            workflow._derive_human_approval_type({
                "current_interview_mode": "brief_review",
                "current_target_slots": [],
            }),
            "brief_review_confirmation",
        )
        self.assertEqual(
            workflow._derive_human_approval_type({
                "current_interview_mode": "phase3_confirm",
                "current_target_slots": [],
            }),
            "final_confirmation",
        )
        self.assertEqual(
            workflow._derive_human_approval_type({
                "current_interview_mode": "phase1_product",
                "current_target_slots": ["product_name"],
            }),
            "slot_collection.product_name",
        )
        self.assertEqual(
            workflow._derive_human_approval_type({
                "current_interview_mode": "answer_confirm",
                "current_target_slots": ["face_plan"],
            }),
            "answer_confirmation.face_plan",
        )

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
                    TEST_JOB_ID,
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

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"product_name": "무선 청소기"}),
        ), patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "무선 청소기",
                    state_snapshot,
                    None,
                    None,
                )
            )

        by_slot = {card["slot"]: card for card in captured_state["decision_cards"]}
        self.assertEqual(captured_state["filled_slots"]["product_name"], "무선 청소기")
        self.assertEqual(by_slot["product_name"]["status"], "confirmed")

    def test_resume_records_received_and_interpreted_trace_events(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "상품 이름을 알려주세요",
            "currentQuestionId": "q-product",
            "currentTargetSlots": ["product_name"],
            "currentInterviewMode": "phase1_product",
            "chatHistory": [{"role": "assistant", "content": "상품 이름을 알려주세요"}],
            "requiredSlots": ["product_name"],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"product_name": "무선 청소기"}),
        ), patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "무선 청소기",
                    state_snapshot,
                    None,
                    None,
                )
            )

        received = [entry for entry in captured_state["trace_log"] if entry["event_type"] == "INTERVIEW_ANSWER_RECEIVED"]
        interpreted = [entry for entry in captured_state["trace_log"] if entry["event_type"] == "INTERVIEW_ANSWER_INTERPRETED"]
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["raw"], "무선 청소기")
        self.assertEqual(received[0]["interview_mode"], "phase1_product")
        self.assertEqual(len(interpreted), 1)
        self.assertEqual(interpreted[0]["provider"], "hybrid")
        self.assertEqual(interpreted[0]["outcome"], "accepted")
        self.assertEqual(interpreted[0]["reason"], "slot extraction complete")
        self.assertEqual(interpreted[0]["extracted_slots"]["product_name"], "무선 청소기")

    def test_resume_recovers_phase0_answer_when_current_target_slots_are_missing(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {},
            "currentQuestion": "어떤 유형의 영상을 만들고 싶은지 먼저 알려주세요. 상품 홍보, 브이로그, 리뷰처럼 한 줄로 말해주면 돼요.",
            "currentQuestionId": "q-phase0",
            "currentTargetSlots": [],
            "currentInterviewMode": "phase0_purpose",
            "chatHistory": [{"role": "assistant", "content": "어떤 유형의 영상을 만들고 싶은지 먼저 알려주세요. 상품 홍보, 브이로그, 리뷰처럼 한 줄로 말해주면 돼요."}],
            "requiredSlots": ["target_duration_sec", "target_audience", "core_message", "style_preference", "narration_type", "face_plan"],
            "videoType": "미분류",
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"video_type": "상품홍보"}),
        ), patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "내 로봇청소기를 홍보하고싶어",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["video_type"], "상품홍보")
        self.assertEqual(captured_state["video_type"], "상품홍보")

    def test_resume_recovers_phase1_face_plan_answer_when_current_target_slots_are_missing(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {},
            "currentQuestion": "얼굴이 나와도 괜찮은지 알려주세요.",
            "currentQuestionId": "q-face",
            "currentTargetSlots": [],
            "currentInterviewMode": "phase1_batch",
            "chatHistory": [{"role": "assistant", "content": "얼굴이 나와도 괜찮은지 알려주세요."}],
            "requiredSlots": ["target_duration_sec", "target_audience", "core_message", "style_preference", "narration_type", "face_plan"],
            "videoType": "상품홍보",
            "filledSlots": {"style_preference": "편집 구조만 참고", "core_message": "핵심 메시지"},
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock, \
                patch("src.utils.status_logger.status_logger.push_log") as push_log_mock, \
                patch("src.agent.workflow._publish_human_approval_required") as approval_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "얼굴이 나와도 괜찮아요",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()
        approval_mock.assert_called_once()
        self.assertIn("얼굴 노출", push_log_mock.call_args.kwargs["message"])

    def test_resume_accepts_single_product_problem_answer_with_llm_primary(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "사람들이 가장 답답해하는 순간을 말해 주세요.",
            "currentQuestionId": "q-problem",
            "currentTargetSlots": ["product_problem"],
            "chatHistory": [{"role": "assistant", "content": "사람들이 가장 답답해하는 순간을 말해 주세요."}],
            "requiredSlots": ["product_problem"],
            "openDecisions": [{"slot": "product_problem", "reason": "해결 문제를 알아야 합니다.", "priority": 10}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch(
            "src.agent.workflow._interpret_answer_with_llm",
            new=AsyncMock(return_value={"product_problem": "한 번 돌리고 나면 손이 더 많이 가"}),
        ), patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "한 번 돌리고 나면 손이 더 많이 가",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["product_problem"], "한 번 돌리고 나면 손이 더 많이 가")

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
                    TEST_JOB_ID,
                    "응 그럴거야",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()

    def test_build_answer_confirmation_question_reflects_context_and_friendly_direction(self):
        question = workflow._build_answer_confirmation_question(
            ["narration_type"],
            {
                "extracted_slots": {"narration_type": "AI_TTS"},
                "slot_preferences": {
                    "narration_type": {
                        "raw_answer": "ai로",
                        "value": "AI_TTS",
                    }
                },
            },
            filled_slots={
                "product_name": "클린봇 로봇청소기",
                "core_message": "퇴근하고도 바로 돌릴 수 있을 만큼 가볍다",
            },
            product_facts={},
        )

        self.assertIn("클린봇 로봇청소기 기준으로 보면", question)
        self.assertIn("방금 답변은 'ai로'로 들었어요.", question)
        self.assertIn("지금은 'AI 보이스' 쪽으로 이해했어요.", question)
        self.assertIn("제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요.", question)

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
                    TEST_JOB_ID,
                    "네",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["face_plan"], "얼굴 노출")
        self.assertEqual(captured_state["pending_confirmation"], {})
        confirm_accepted = [
            entry for entry in captured_state["trace_log"]
            if entry["event_type"] == "INTERVIEW_CONFIRM_ACCEPTED"
        ]
        self.assertEqual(len(confirm_accepted), 1)
        self.assertEqual(confirm_accepted[0]["interview_mode"], "answer_confirm")
        self.assertEqual(confirm_accepted[0]["outcome"], "accepted")
        self.assertEqual(confirm_accepted[0]["reason"], "confirmation accepted")
        self.assertEqual(confirm_accepted[0]["target_slots"], ["face_plan"])
        self.assertEqual(confirm_accepted[0]["text_hash"], workflow._trace_text_hash("네"))

    def test_resume_confirmation_recovers_missing_pending_slots_from_question(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요. 맞으면 '네'라고 답해 주세요. 아니면 바로 수정해 주세요.",
            "currentQuestionId": "confirm-q-narration",
            "currentTargetSlots": ["narration_type"],
            "currentInterviewMode": "answer_confirm",
            "pendingConfirmation": {},
            "chatHistory": [{"role": "assistant", "content": "제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요."}],
            "requiredSlots": ["narration_type"],
            "openDecisions": [{"slot": "narration_type", "reason": "나레이션 결정이 필요합니다.", "priority": 10}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "네",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["narration_type"], "AI_TTS")
        self.assertEqual(captured_state["pending_confirmation"], {})

    def test_resume_confirmation_accepts_corrected_answer_without_reusing_stale_pending_slots(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요. 맞으면 '네'라고 답해 주세요. 아니면 바로 수정해 주세요.",
            "currentQuestionId": "confirm-q-narration",
            "currentTargetSlots": ["narration_type"],
            "currentInterviewMode": "answer_confirm",
            "pendingConfirmation": {
                "slots": {"narration_type": "AI_TTS"},
                "slot_preferences": {
                    "narration_type": {
                        "decision_mode": "user_provided",
                        "raw_answer": "ai 보이스",
                        "value": "AI_TTS",
                    }
                },
            },
            "chatHistory": [{"role": "assistant", "content": "제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요."}],
            "requiredSlots": ["narration_type"],
            "openDecisions": [{"slot": "narration_type", "reason": "나레이션 결정이 필요합니다.", "priority": 10}],
        }

        with patch("src.agent.workflow._execute_workflow", new=AsyncMock()) as execute_mock, \
                patch("src.utils.status_logger.status_logger.push_log") as push_log_mock, \
                patch("src.agent.workflow._publish_human_approval_required") as approval_mock:
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "직접 녹음",
                    state_snapshot,
                    None,
                    None,
                )
            )

        execute_mock.assert_not_called()
        approval_mock.assert_called_once()
        self.assertIn("직접녹음", push_log_mock.call_args.kwargs["message"])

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
                    TEST_JOB_ID,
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

    def test_interpret_answer_with_llm_supports_narration_type(self):
        async def run_test():
            with patch.object(
                workflow.llm_client,
                "generate_json_structured_async",
                new=AsyncMock(
                    return_value={
                        "extracted_slots": {"narration_type": "AI_voice"},
                        "confidence": 0.92,
                        "rationale": "사용자가 AI voice를 명시했습니다.",
                    }
                ),
            ), patch.object(
                workflow.llm_client,
                "load_prompt",
                return_value={
                    "system_instruction": "interpret",
                    "prompt_template": "{user_answer}",
                },
            ):
                return await workflow._interpret_answer_with_llm(
                    user_answer="AI_voice로 갈게",
                    target_slots=["narration_type"],
                    current_question="직접 녹음할지, AI 보이스로 갈지 알려주세요.",
                    existing_extracted={},
                )

        extracted = workflow.asyncio.run(run_test())
        self.assertEqual(extracted, {"narration_type": "AI_TTS"})

    def test_interpret_answer_with_llm_supports_duration_slot(self):
        async def run_test():
            with patch.object(
                workflow.llm_client,
                "generate_json_structured_async",
                new=AsyncMock(
                    return_value={
                        "extracted_slots": {"target_duration_sec": "40"},
                        "confidence": 0.92,
                        "rationale": "사용자가 40초를 원한다고 답했습니다.",
                    }
                ),
            ), patch.object(
                workflow.llm_client,
                "load_prompt",
                return_value={
                    "system_instruction": "interpret",
                    "prompt_template": "{user_answer}",
                },
            ):
                return await workflow._interpret_answer_with_llm(
                    user_answer="40",
                    target_slots=["target_duration_sec"],
                    current_question="원하는 길이를 초 단위로 알려주세요.",
                    existing_extracted={},
                )

        extracted = workflow.asyncio.run(run_test())
        self.assertEqual(extracted, {"target_duration_sec": 40})

    def test_execute_workflow_finalizes_failed_generation(self):
        initial_state = workflow._build_initial_state(TEST_JOB_ID, {"total_cuts": 1}, {"client_request": "상품"})

        with patch(
            "src.agent.workflow._get_node_functions",
            return_value=(
                AsyncMock(return_value={"missing_gaps": []}),
                Mock(return_value={"missing_gaps": [], "video_type": "상품홍보"}),
                Mock(return_value={"claim_safety_report": {"status": "ok"}}),
                Mock(return_value={"person_identity_hint": {"status": "none"}}),
                AsyncMock(),
                AsyncMock(return_value={"creative_brief_review": {"final_angle": "각도"}}),
                AsyncMock(return_value={"shot_strategy": {"opening_hook": "훅"}}),
                AsyncMock(
                    return_value={
                        "has_error": True,
                        "error_message": "review rejected",
                        "final_output_review": {"approved": False, "verdict": "촬영 불가"},
                    }
                ),
            ),
        ), patch("src.agent.workflow._finalize_epic4_workflow", new=Mock()) as finalize_mock:
            result = workflow.asyncio.run(workflow._execute_workflow(initial_state))

        self.assertTrue(result["has_error"])
        finalize_mock.assert_called_once()

    def test_finalize_epic4_workflow_publishes_artifact_manifest(self):
        final_state = {
            "final_filming_guide": {
                "meta": {"target_duration_sec": 20},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 1,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "duration_sec": 20,
                        "subject": "제품 클로즈업",
                        "camera_action": "고정",
                        "director_note": "제품을 보여준다",
                    }
                ],
            },
            "final_script": "| 타임라인 |\n| :--- |\n| 00:00~00:20 | 제품 클로즈업 |",
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            upload_calls: list[tuple[str, str]] = []

            def fake_upload(local_file_path: str, storage_path: str) -> str:
                upload_calls.append((Path(local_file_path).name, storage_path))
                return f"https://cdn.example.com/{Path(storage_path).name}"

            with (
                patch.object(workflow.settings, "temp_dir", temp_dir),
                patch("src.agent.workflow.validate_generated_outputs"),
                patch("src.agent.workflow.validate_final_artifacts") as validate_mock,
                patch("src.agent.workflow.upload_to_supabase", side_effect=fake_upload),
                patch("src.agent.workflow.mark_job_terminal"),
                patch("src.agent.workflow._update_run_metadata"),
                patch("src.agent.workflow._publish_failed_status"),
                patch("src.utils.status_logger.status_logger.push_log"),
                patch("src.agent.workflow.create_trace_entry", return_value={"event_type": "FINAL_ARTIFACTS"}),
            ):
                workflow._finalize_epic4_workflow(TEST_JOB_ID, final_state)

        self.assertEqual(len(upload_calls), 3)
        self.assertEqual(upload_calls[0][1], build_artifact_storage_key(TEST_JOB_ID, "guide.json"))
        self.assertEqual(upload_calls[1][1], build_artifact_storage_key(TEST_JOB_ID, "script.md"))
        self.assertEqual(upload_calls[2][1], build_artifact_manifest_storage_key(TEST_JOB_ID))
        self.assertEqual(validate_mock.call_args.args[4], f"{temp_dir}/{TEST_JOB_ID}_artifact_manifest.json")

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
                    TEST_JOB_ID,
                    "좋아요, 이대로 진행해줘",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertTrue(captured_state["brief_review_done"])
        self.assertIsNone(captured_state["current_interview_mode"])

    def test_resume_marks_brief_review_done_when_mode_is_missing_but_question_is_summary(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "지금까지 들은 내용을 바탕으로 이렇게 이해했어요.\n- 영상 유형: 상품홍보\n맞으면 '이대로 진행'이라고 답해 주세요.",
            "currentQuestionId": "q-brief",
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
                    TEST_JOB_ID,
                    "이대로 진행ㅎ",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertTrue(captured_state["brief_review_done"])
        self.assertNotEqual(captured_state.get("filled_slots", {}).get("target_audience"), "이대로 진행ㅎ")

    def test_resume_records_brief_review_feedback_without_slot_pollution(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "지금까지 들은 내용을 바탕으로 이렇게 이해했어요.\n- 영상 유형: 상품홍보\n맞으면 '이대로 진행'이라고 답해 주세요.",
            "currentQuestionId": "q-brief-feedback",
            "currentInterviewMode": "brief_review",
            "creativeBrief": {"video_type": "상품홍보", "core_message": "핵심"},
            "filledSlots": {"target_audience": "40-50대 주부"},
            "chatHistory": [{"role": "assistant", "content": "브리프 확인"}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "타겟은 30대 맞벌이 부부로 바꿔줘",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertFalse(captured_state["brief_review_done"])
        self.assertEqual(captured_state["brief_review_feedback"], "타겟은 30대 맞벌이 부부로 바꿔줘")
        self.assertEqual(
            captured_state["brief_review_feedback_analysis"]["reopened_slots"],
            ["target_audience"],
        )
        self.assertEqual(
            captured_state["brief_review_feedback_analysis"]["requested_values"]["target_audience"],
            "30대 맞벌이 부부",
        )
        self.assertIsNone(captured_state["current_interview_mode"])
        self.assertEqual(captured_state.get("filled_slots", {}).get("target_audience"), "40-50대 주부")
        feedback_events = [
            entry for entry in captured_state["trace_log"]
            if entry["event_type"] == "BRIEF_REVIEW_FEEDBACK"
        ]
        self.assertEqual(len(feedback_events), 1)
        self.assertEqual(feedback_events[0]["interview_mode"], "brief_review")
        self.assertEqual(feedback_events[0]["outcome"], "reopened")
        self.assertEqual(feedback_events[0]["reason"], "brief review reopened")
        self.assertEqual(feedback_events[0]["text_hash"], workflow._trace_text_hash("타겟은 30대 맞벌이 부부로 바꿔줘"))

    def test_resume_records_final_confirm_note_without_slot_pollution(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "청소기 홍보"},
            "currentQuestion": "거의 다 왔어요. 꼭 넣고 싶은 내용이 있으면 말해 주세요. 없으면 '없어요'나 '충분해요'라고 답해 주세요.",
            "currentQuestionId": "q-final-confirm",
            "currentInterviewMode": "phase3_confirm",
            "filledSlots": {"core_message": "청소를 자동으로 해보자"},
            "chatHistory": [{"role": "assistant", "content": "최종 확인"}],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "가성비 강조를 한 번 더 넣어줘",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertTrue(captured_state["is_final_confirm_done"])
        self.assertEqual(captured_state["final_confirm_note"], "가성비 강조를 한 번 더 넣어줘")
        self.assertIsNone(captured_state["current_interview_mode"])
        self.assertEqual(captured_state.get("filled_slots", {}).get("core_message"), "청소를 자동으로 해보자")
        final_confirm_events = [
            entry for entry in captured_state["trace_log"]
            if entry["event_type"] == "FINAL_CONFIRM_NOTE_CAPTURED"
        ]
        self.assertEqual(len(final_confirm_events), 1)
        self.assertEqual(final_confirm_events[0]["interview_mode"], "phase3_confirm")
        self.assertEqual(final_confirm_events[0]["outcome"], "captured")
        self.assertEqual(final_confirm_events[0]["reason"], "final confirm note captured")
        self.assertEqual(final_confirm_events[0]["text_hash"], workflow._trace_text_hash("가성비 강조를 한 번 더 넣어줘"))

    def test_sanitize_interpreted_slots_normalizes_video_type(self):
        sanitized = workflow._sanitize_interpreted_slots({"video_type": "로봇청소기 홍보 영상"})

        self.assertEqual(sanitized["video_type"], "상품홍보")

    def test_interpret_answer_with_llm_uses_video_type_classifier(self):
        with patch(
            "src.agent.workflow.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "video_type": "상품홍보",
                    "confidence": 0.22,
                    "rationale": "홍보 의도가 명확합니다.",
                }
            ),
        ):
            interpreted = workflow.asyncio.run(
                workflow._interpret_answer_with_llm(
                    user_answer="내 상품을 홍보할거야",
                    target_slots=["video_type"],
                    current_question="어떤 유형의 영상을 만들고 싶은지 먼저 알려주세요.",
                    existing_extracted={},
                )
            )

        self.assertEqual(interpreted, {"video_type": "상품홍보"})

    def test_interpret_answer_with_llm_returns_empty_for_ambiguous_video_type(self):
        with patch(
            "src.agent.workflow.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "video_type": "미분류",
                    "confidence": 0.41,
                    "rationale": "답변만으로는 목적이 불명확합니다.",
                }
            ),
        ):
            interpreted = workflow.asyncio.run(
                workflow._interpret_answer_with_llm(
                    user_answer="뭔가 멋지게",
                    target_slots=["video_type"],
                    current_question="어떤 유형의 영상을 만들고 싶은지 먼저 알려주세요.",
                    existing_extracted={},
                )
            )

        self.assertEqual(interpreted, {})

    def test_interpret_answer_with_llm_uses_product_name_extractor(self):
        with patch(
            "src.agent.workflow.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "product_name": "최강 로봇청소기",
                    "confidence": 0.18,
                    "rationale": "따옴표 안 이름이 명확합니다.",
                }
            ),
        ):
            interpreted = workflow.asyncio.run(
                workflow._interpret_answer_with_llm(
                    user_answer='내가 만든 제품인데 이름이 "최강 로봇청소기"야',
                    target_slots=["product_name"],
                    current_question="상품 이름이나 제품 종류를 알려주세요.",
                    existing_extracted={},
                )
            )

        self.assertEqual(interpreted, {"product_name": "최강 로봇청소기"})

    def test_interpret_answer_with_llm_returns_empty_for_missing_product_name(self):
        with patch(
            "src.agent.workflow.llm_client.generate_json_structured_async",
            new=AsyncMock(
                return_value={
                    "product_name": "",
                    "confidence": 0.44,
                    "rationale": "답변에 상품명이 없습니다.",
                }
            ),
        ):
            interpreted = workflow.asyncio.run(
                workflow._interpret_answer_with_llm(
                    user_answer="몰라",
                    target_slots=["product_name"],
                    current_question="상품 이름이나 제품 종류를 알려주세요.",
                    existing_extracted={},
                )
            )

        self.assertEqual(interpreted, {})

    def test_resume_uses_llm_primary_for_product_name_slot(self):
        state_snapshot = {
            "skeletonData": {"total_cuts": 1},
            "productInfo": {"client_request": "상품"},
            "currentQuestion": "상품 이름이나 제품 종류를 알려주세요.",
            "currentQuestionId": "q-product-name",
            "currentTargetSlots": ["product_name"],
            "currentInterviewMode": "phase1_product",
            "chatHistory": [{"role": "assistant", "content": "상품 이름이나 제품 종류를 알려주세요."}],
            "videoType": "상품홍보",
            "requiredSlots": ["product_name", "core_message", "target_duration_sec", "target_audience"],
        }

        captured_state = {}

        async def execute_workflow_stub(state):
            captured_state.update(state)
            return state

        with patch("src.agent.workflow._interpret_answer_with_llm", new=AsyncMock(return_value={"product_name": "로봇청소기"})), \
                patch("src.agent.workflow._execute_workflow", new=execute_workflow_stub):
            workflow.asyncio.run(
                workflow._resume_agent_workflow_async(
                    TEST_JOB_ID,
                    "로봇청소기라고 제발 이놈아",
                    state_snapshot,
                    None,
                    None,
                )
            )

        self.assertEqual(captured_state["filled_slots"]["product_name"], "로봇청소기")
        self.assertEqual(
            captured_state["slot_preferences"]["product_name"]["decision_mode"],
            "user_provided",
        )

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
                    TEST_JOB_ID,
                    "콘셉트로 넣은 표현이야",
                    state_snapshot,
                    4,
                    "v2",
                )
            )

        self.assertEqual(captured_state["claim_safety_report"]["status"], "resolved")
        self.assertEqual(captured_state["claim_safety_report"]["resolution"], "concept_only")
        claim_events = [
            entry for entry in captured_state["trace_log"]
            if entry["event_type"] == "CLAIM_SAFETY_RESOLVED"
        ]
        self.assertEqual(len(claim_events), 1)
        self.assertEqual(claim_events[0]["interview_mode"], "claim_safety")
        self.assertEqual(claim_events[0]["outcome"], "resolved")
        self.assertEqual(claim_events[0]["reason"], "concept_only")
        self.assertEqual(claim_events[0]["text_hash"], workflow._trace_text_hash("콘셉트로 넣은 표현이야"))


if __name__ == "__main__":
    unittest.main()
