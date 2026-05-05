import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.runtime_entrypoints import (
    build_benchmark_analysis,
    build_generation_result,
    build_generation_result_async,
    build_planning_detail_result_async,
    build_planning_result,
    build_planning_result_async,
)


class RuntimeEntrypointsTest(unittest.TestCase):
    def test_build_benchmark_analysis_supports_fixture_source(self):
        result = build_benchmark_analysis(
            {
                "projectId": "project-1",
                "benchmarkSubmissionId": "benchmark-1",
                "sourceUrl": "fixture://product-hook-proof-fastcut",
                "normalizedSourceUrl": "fixture://product-hook-proof-fastcut",
                "platformType": "FIXTURE",
            }
        )

        self.assertEqual(result["videoTypeGuess"], "PRODUCT_PROMOTION")
        self.assertEqual(result["benchmarkDna"]["hook_model"], "problem_first")
        self.assertEqual(result["analysisRawPayload"]["fixture_metadata"]["fixture_id"], "product-hook-proof-fastcut")
        self.assertEqual(result["analysisRawPayload"]["generation_validation_context"]["total_cuts"], 4)
        self.assertEqual(result["analysisRawPayload"]["benchmark_breakdown"]["scenes"][0]["scene_role"], "hook")
        self.assertEqual(result["evaluationTrace"]["stage"], "benchmark")
        self.assertEqual(result["evaluationTrace"]["benchmarkSourceKind"], "fixture")
        self.assertEqual(result["evaluationTrace"]["evaluationPolicyVersion"], "2026.04.eval-policy.v1")
        self.assertIn("evaluationSummary", result["evaluationTrace"])

    def test_build_planning_result_returns_boundary_payload(self):
        result = build_planning_result(
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "category": "PRODUCT_PROMOTION",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "core_benefits": ["가볍다"],
                    "target_customer": "1인가구",
                    "cta_goal": "상세페이지 클릭 유도",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "target_duration_sec": 20,
                },
                "benchmarkProfile": {
                    "profile_summary": "빠른 템포",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {
                    "hook_model": "problem_first",
                },
                "benchmarkRiskReport": {
                    "risk_items": [],
                },
                "intakeContext": {
                    "raw_input_summary": "상품 홍보 영상",
                },
                "latestBrief": {
                    "project_brief": {
                        "target_audience": "1인가구",
                        "core_message": "가볍게 꺼내 바로 쓰는 경험",
                        "cta_direction": "상세페이지 클릭 유도",
                    }
                },
                "messages": [],
            },
            planning_mode="initial",
            force_ready=False,
        )

        self.assertEqual(result["planningSessionId"], "session-1")
        self.assertTrue(result["candidateAngles"])
        self.assertIn("planningArtifacts", result)
        self.assertIn("storyboard_rewrite_plan", result["planningArtifacts"])
        self.assertIn("selection_policy", result["adaptationRules"])
        self.assertIn("filming_guide_blueprint", result["projectBrief"])
        self.assertIn(result["planningStatus"], {"WAITING_FOR_USER", "READY_FOR_APPROVAL"})
        self.assertIn("assistantMessage", result)
        self.assertIn("canonicalSlotState", result)
        self.assertIn("planningSurface", result)
        self.assertIn("evaluation_summary", result["planningSurface"])
        self.assertIn("selection_profile", result["planningSurface"])
        self.assertIn("canonical_slot_state", result["planningSurface"])
        self.assertIn("categoryProfile", result)
        self.assertIn("evaluationTrace", result)
        self.assertEqual(result["evaluationTrace"]["stage"], "planning")
        self.assertEqual(result["evaluationTrace"]["planningMode"], "initial")
        self.assertIn("evaluationSummary", result["evaluationTrace"])
        self.assertEqual(result["categoryProfile"]["category"], "PRODUCT_PROMOTION")
        self.assertIn("core_subject", result["canonicalSlotState"]["required_slots"])
        self.assertIsInstance(result["readyForApproval"], bool)

    def test_build_planning_result_applies_category_required_slots(self):
        result = build_planning_result(
            {
                "projectId": "project-review",
                "planningSessionId": "session-review",
                "category": "REVIEW",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 리뷰 상품",
                    "core_benefits": ["실사용 만족도"],
                    "target_customer": "구매 검토층",
                    "cta_goal": "리뷰 전문 보기",
                    "proof_points": ["실사용 7일 후기"],
                },
                "benchmarkProfile": {
                    "profile_summary": "후기 톤",
                    "hook_summary": "후기 한 줄 훅",
                },
                "benchmarkDna": {},
                "benchmarkRiskReport": {"risk_items": []},
                "messages": [],
            },
            planning_mode="initial",
            force_ready=False,
        )

        self.assertEqual(result["categoryProfile"]["category"], "REVIEW")
        self.assertIn("credibility", result["categoryProfile"]["qa_focus"])
        self.assertIn(result["planningStatus"], {"WAITING_FOR_USER", "READY_FOR_APPROVAL"})

    def test_build_planning_result_finalize_forces_internal_approval_surface(self):
        result = build_planning_result(
            {
                "projectId": "project-finalize",
                "planningSessionId": "session-finalize",
                "category": "PRODUCT_PROMOTION",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "매번 같은 메뉴가 지겹다",
                    "core_benefits": ["새로운 레시피"],
                    "target_customer": "간편식을 자주 먹는 사람",
                    "cta_goal": "댓글 문의",
                    "one_line_intro": "새로운 조합으로 즐기는 경험",
                    "proof_points": ["후기 캡처"],
                    "target_duration_sec": 30,
                },
                "benchmarkProfile": {
                    "profile_summary": "비밀 폭로형 훅",
                    "hook_summary": "숨겨진 팁을 앞세움",
                },
                "benchmarkDna": {
                    "hook_model": "secret_reveal",
                },
                "benchmarkRiskReport": {"risk_items": []},
                "messages": [],
            },
            planning_mode="finalize",
            force_ready=True,
        )

        self.assertEqual(result["planningStatus"], "READY_FOR_APPROVAL")
        self.assertTrue(result["readyForApproval"])
        self.assertEqual(result["candidateAngles"], [])
        self.assertEqual(result["decisionCards"], [])
        self.assertEqual(result["clarifyingQuestions"], [])

    def test_build_planning_result_surfaces_revision_target_slots(self):
        result = build_planning_result(
            {
                "projectId": "project-revise",
                "planningSessionId": "session-revise",
                "category": "PRODUCT_PROMOTION",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "target_customer": "1인가구",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "cta_goal": "상세페이지 클릭",
                    "proof_points": ["초경량 설계"],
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
            },
            planning_mode="revise",
            force_ready=False,
        )

        self.assertIn("cta_goal", result["canonicalSlotState"]["reopened_slots"])
        self.assertEqual(result["canonicalSlotState"]["priority_slots"][0], "cta_goal")

    def test_build_planning_result_async_applies_llm_artifacts(self):
        llm_updates = {
            "candidate_angles": [
                {
                    "angle_id": "angle_llm_1",
                    "title": "문제-증거 직결형",
                    "summary": "문제를 먼저 찌르고 바로 증거로 닫는 구조",
                    "why_it_fits": ["proof 반영도가 높다"],
                    "tradeoffs": ["감성 톤은 줄 수 있다"],
                    "recommended": True,
                }
            ],
            "creative_brief_review": {
                "final_angle": "문제-증거 직결형",
                "hook_line": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                "tone_direction": "생활 밀착형, 직설적",
                "audience_frame": "1인가구",
                "core_promise": "가볍게 꺼내 바로 쓰는 경험",
                "shot_focus": "손과 제품 데모 중심",
                "differentiation_note": "문장과 장면은 새로 쓴다",
                "confirmed_summary": "핵심 문제와 해결을 정리함",
                "proposed_summary": "proof를 앞세운 방향이 가장 강함",
                "pending_summary": "",
                "must_keep_signals": ["빠른 템포"],
                "risk_checks": ["카피 문구 금지"],
            },
            "planning_llm_artifacts": {
                "winning_angle": {
                    "angle_id": "angle_llm_1",
                    "title": "문제-증거 직결형",
                    "overall": 0.94,
                    "score_breakdown": {"selection_fidelity": 0.95},
                    "selected_dimensions": ["hook_idea", "proof"],
                    "summary": "문제와 증거를 빠르게 이어 붙이는 구조",
                },
                "quality_scores": {
                    "selection_fidelity": 0.95,
                    "evidence_coverage": 0.93,
                    "persuasion_potential": 0.91,
                    "production_feasibility": 0.9,
                    "originality": 0.92,
                    "script_readiness": 0.93,
                    "overall": 0.92,
                },
                "approval_blockers": [],
                "storyboard_rewrite_plan": [
                    {
                        "beat_id": "beat_1_hook",
                        "beat_goal": "문제를 찌른다",
                        "visual_intent": "무거운 청소기를 들다 멈칫하는 순간",
                        "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                        "subtitle_intent": "꺼내기도 버거운 청소기",
                        "transition_rule": "hard_cut",
                        "reference_dimensions": ["hook_idea"],
                    }
                ],
                "filming_guide_blueprint": {
                    "camera_energy": "fast",
                    "subtitle_system": "keyword_punch",
                    "face_exposure": "제품/손 위주",
                    "must_capture_shots": ["문제를 찌르는 첫 장면"],
                    "editing_rules": ["빠른 하드컷 유지"],
                },
                "script_blueprint": {
                    "hook_line_candidates": ["무거운 청소기, 꺼내기부터 지치지 않나요?"],
                    "beat_script_outline": [
                        {
                            "beat_id": "beat_1_hook",
                            "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                            "subtitle_intent": "꺼내기도 버거운 청소기",
                        }
                    ],
                    "cta_variants": ["상세페이지에서 바로 확인하기"],
                },
                "reference_dimension_cards": [
                    {
                        "dimension_id": "hook_idea",
                        "label": "훅 아이디어",
                        "action": "adapt",
                        "priority": 1,
                        "rationale": "문제를 먼저 찌르는 것이 가장 잘 맞음",
                        "evidence": ["문제 제기형 훅"],
                        "application_rule": "문제 장면 후 바로 해결로 전환",
                        "copy_risk": "문장은 새로 쓰기",
                    }
                ],
                "selection_policy": {
                    "priority_dimensions": ["hook_idea", "proof"],
                    "transfer_principle": "문제-해결-증거를 빠르게 잇는다",
                    "note_interpretation": "proof를 강하게 참고",
                    "borrow_rules": ["훅 템포 차용"],
                    "adapt_rules": ["표현은 새로 작성"],
                    "avoid_rules": ["자막 문구 직접 차용 금지"],
                    "originality_rule": "원리만 차용",
                },
                "evidence_pack": [
                    {
                        "evidence_id": "proof-1",
                        "source": "product_fact_sheet",
                        "insight": "초경량 설계",
                        "usage_rule": "중반 proof beat에서 보여준다",
                    }
                ],
                "angle_scorecard": [
                    {
                        "angle_id": "angle_llm_1",
                        "title": "문제-증거 직결형",
                        "scores": {"selection_fidelity": 0.95},
                        "overall": 0.94,
                        "recommended": True,
                        "verdict": "가장 적합",
                    }
                ],
            },
        }

        with patch(
            "src.platform.runtime_entrypoints.maybe_run_llm_planning_pipeline",
            new=AsyncMock(return_value=llm_updates),
        ), patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value={
                "slot_readiness": {},
                "planning_readiness": {
                    "level": "concept_ready",
                    "overall_score": 80,
                    "can_generate_concept": True,
                    "can_generate_filming_guide": False,
                    "blocking_slots": [],
                    "weak_slots": [],
                    "strong_slots": [],
                    "reason": "test readiness",
                },
            }),
        ):
            result = asyncio.run(
                build_planning_result_async(
                    {
                        "projectId": "project-1",
                        "planningSessionId": "session-1",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "core_benefits": ["가볍다"],
                            "target_customer": "1인가구",
                            "cta_goal": "상세페이지 클릭 유도",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "target_duration_sec": 20,
                        },
                        "benchmarkProfile": {
                            "profile_summary": "빠른 템포",
                            "hook_summary": "문제 제기형 훅",
                        },
                        "benchmarkDna": {
                            "hook_model": "problem_first",
                        },
                        "benchmarkRiskReport": {
                            "risk_items": [],
                        },
                        "intakeContext": {
                            "raw_input_summary": "상품 홍보 영상",
                        },
                        "latestBrief": {
                            "project_brief": {
                                "target_audience": "1인가구",
                                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                                "cta_direction": "상세페이지 클릭 유도",
                            }
                        },
                        "messages": [],
                    },
                    planning_mode="initial",
                    force_ready=False,
                )
            )

        self.assertEqual(result["candidateAngles"][0]["angle_id"], "angle_llm_1")
        self.assertEqual(result["planningArtifacts"]["winning_angle"]["angle_id"], "angle_llm_1")
        self.assertEqual(result["planningArtifacts"]["quality_scores"]["overall"], 0.92)
        self.assertEqual(result["projectBrief"]["filming_guide_blueprint"]["camera_energy"], "fast")
        self.assertEqual(result["adaptationRules"]["selection_policy"]["priority_dimensions"], ["hook_idea", "proof"])
        self.assertIn("planning_trace", result["planningArtifacts"])
        self.assertIn("planningSurface", result)
        self.assertEqual(result["evaluationTrace"]["winningAngleId"], "angle_llm_1")
        self.assertEqual(result["evaluationTrace"]["approvalBlockerCount"], 0)
        self.assertGreaterEqual(result["planningSurface"]["evaluation_summary"]["quality_score_count"], 1)

    def test_build_planning_result_async_skips_readiness_evaluator_for_finalize_by_default(self):
        llm_updates = {
            "candidate_angles": [],
            "creative_brief_review": {
                "confirmed_summary": "충분합니다.",
                "proposed_summary": "최종 기획안 준비 완료",
                "pending_summary": "",
                "final_angle": "빠른 상품홍보형",
                "hook_line": "무뎌진 칼날, 바로 달라집니다.",
                "tone_direction": "직설적",
                "audience_frame": "요리 초보",
                "core_promise": "체감되는 절삭력",
                "shot_focus": "과일 썰기",
                "differentiation_note": "저렴한 가격",
                "must_keep_signals": ["과일 썰기"],
                "risk_checks": [],
            },
            "planning_llm_artifacts": {
                "winning_angle": {"angle_id": "fast_product_promotion_reference_transfer", "title": "빠른 상품홍보형"},
                "evidence_pack": [],
                "storyboard_rewrite_plan": [],
                "filming_guide_blueprint": {},
                "script_blueprint": {},
                "quality_scores": {"overall": 0.9},
                "approval_blockers": [],
            },
        }

        with patch(
            "src.platform.runtime_entrypoints.maybe_run_llm_planning_pipeline",
            new=AsyncMock(return_value=llm_updates),
        ), patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(side_effect=AssertionError("finalize should not call readiness evaluator by default")),
        ):
            result = asyncio.run(
                build_planning_result_async(
                    {
                        "projectId": "project-1",
                        "planningSessionId": "session-1",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "에리카 장미식칼",
                            "core_benefits": ["체감되는 절삭력"],
                            "proof_points": ["과일 썰기"],
                        },
                        "latestBrief": {"project_brief": {}},
                        "messages": [],
                    },
                    planning_mode="finalize",
                    force_ready=True,
                )
            )

        self.assertEqual(result["planningStatus"], "READY_FOR_APPROVAL")
        self.assertTrue(result["readyForApproval"])
        self.assertEqual(result["planningArtifacts"]["winning_angle"]["angle_id"], "fast_product_promotion_reference_transfer")

    def test_build_planning_result_revision_uses_latest_generation_feedback(self):
        result = build_planning_result(
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "category": "PRODUCT_PROMOTION",
                "currentStep": "PLANNING",
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "core_benefits": ["가볍다"],
                    "target_customer": "1인가구",
                    "cta_goal": "상세페이지 클릭 유도",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "target_duration_sec": 20,
                },
                "benchmarkProfile": {
                    "profile_summary": "빠른 템포",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {
                    "hook_model": "problem_first",
                    "edit_rhythm": "fast",
                },
                "benchmarkRiskReport": {
                    "risk_items": [],
                },
                "intakeContext": {
                    "raw_input_summary": "상품 홍보 영상",
                },
                "latestBrief": {
                    "project_brief": {
                        "target_audience": "1인가구",
                        "core_message": "가볍게 꺼내 바로 쓰는 경험",
                        "cta_direction": "상세페이지 클릭 유도",
                    }
                },
                "latestGenerationFeedback": {
                    "generation_quality_review": {
                        "approved": False,
                        "verdict": "CTA가 약하고 proof가 너무 늦습니다.",
                        "corrective_actions": [
                            "CTA 문장을 더 직접적으로 바꿔라",
                            "proof 장면을 앞당겨라",
                        ],
                        "risk_flags": ["cta_clarity_risk"],
                    },
                    "selected_variant_summary": {
                        "variant_id": "proof_push",
                        "title": "근거 선행형",
                        "focus": "proof-forward",
                    },
                    "variant_scorecard": [
                        {
                            "variant_id": "proof_push",
                            "overall_score": 0.84,
                            "approved": False,
                            "verdict": "CTA가 약하다",
                        }
                    ],
                },
                "messages": [
                    {
                        "role": "user",
                        "message_type": "revision_note",
                        "content": "CTA를 더 직접적으로 바꾸고 proof도 앞에 배치해줘",
                    }
                ],
            },
            planning_mode="revise",
            force_ready=False,
        )

        self.assertIn("CTA 문장을 더 직접적으로 바꿔라", result["projectBrief"]["risk_memo"])
        self.assertIn("cta_clarity_risk", result["projectBrief"]["risk_memo"])
        self.assertIn("직전 generation reviewer verdict", result["planningSummary"])

    def test_build_planning_result_async_passes_revision_focus_to_llm_pipeline(self):
        captured_state = {}

        async def _capture(state):
            captured_state.update(state)
            return {}

        with patch(
            "src.platform.runtime_entrypoints.maybe_run_llm_planning_pipeline",
            new=AsyncMock(side_effect=_capture),
        ), patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value={
                "slot_readiness": {},
                "planning_readiness": {
                    "level": "concept_ready",
                    "overall_score": 80,
                    "can_generate_concept": True,
                    "can_generate_filming_guide": False,
                    "blocking_slots": [],
                    "weak_slots": [],
                    "strong_slots": [],
                    "reason": "test readiness",
                },
            }),
        ):
            asyncio.run(
                build_planning_result_async(
                    {
                        "projectId": "project-1",
                        "planningSessionId": "session-1",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "target_customer": "1인가구",
                            "cta_goal": "상세페이지 클릭 유도",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                        },
                        "benchmarkProfile": {
                            "profile_summary": "빠른 템포",
                            "hook_summary": "문제 제기형 훅",
                        },
                        "benchmarkDna": {
                            "hook_model": "problem_first",
                        },
                        "benchmarkRiskReport": {
                            "risk_items": [],
                        },
                        "intakeContext": {
                            "raw_input_summary": "상품 홍보 영상",
                        },
                        "latestBrief": {
                            "project_brief": {
                                "target_audience": "1인가구",
                                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                                "cta_direction": "상세페이지 클릭 유도",
                            }
                        },
                        "latestGenerationFeedback": {
                            "generation_quality_review": {
                                "approved": False,
                                "verdict": "CTA가 약합니다.",
                                "corrective_actions": ["CTA 문장을 더 직접적으로 바꿔라"],
                                "risk_flags": ["cta_clarity_risk"],
                            },
                            "selected_variant_summary": {
                                "focus": "proof-forward",
                            },
                        },
                        "messages": [
                            {
                                "role": "user",
                                "message_type": "revision_note",
                                "content": "CTA를 더 직접적으로 바꿔줘",
                            }
                        ],
                    },
                    planning_mode="revise",
                    force_ready=False,
                )
            )

        self.assertEqual(captured_state["latest_generation_feedback"]["generation_quality_review"]["verdict"], "CTA가 약합니다.")
        self.assertIn("CTA 문장을 더 직접적으로 바꿔라", captured_state["revision_focus"]["carryover_targets"])
        self.assertIn("직전 generation reviewer verdict", captured_state["brief_review_feedback"])
        self.assertIn("planning_llm_context", captured_state)
        self.assertIn("deep_dive_summary", captured_state["planning_llm_context"])
        self.assertIn("generation_feedback_summary", captured_state["planning_llm_context"])
        self.assertEqual(
            captured_state["planning_llm_context"]["revision_focus_summary"]["revision_goal"],
            "CTA가 약합니다.",
        )

    def test_build_planning_detail_result_async_surfaces_single_next_question(self):
        readiness = {
            "slot_readiness": {
                "core_subject": {"score": 3, "reason": "ok"},
                "target_audience": {"score": 3, "reason": "ok"},
                "viewer_problem": {"score": 3, "reason": "ok"},
                "main_benefit": {"score": 2, "reason": "benefit is too generic"},
                "proof_source": {"score": 1, "reason": "proof is missing concrete scene"},
                "cta_goal": {"score": 2, "reason": "cta could be clearer"},
                "benchmark_transfer_intent": {"score": 3, "reason": "ok"},
                "production_constraints": {"score": 3, "reason": "ok"},
            },
            "planning_readiness": {
                "level": "concept_ready",
                "overall_score": 78,
                "can_generate_concept": True,
                "can_generate_filming_guide": False,
                "blocking_slots": ["proof_source"],
                "weak_slots": ["main_benefit", "cta_goal"],
                "strong_slots": ["core_subject", "target_audience"],
                "reason": "proof detail is not enough",
            },
        }
        with patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=readiness),
        ), patch(
            "src.platform.runtime_entrypoints.maybe_run_llm_planning_pipeline",
            new=AsyncMock(side_effect=AssertionError("detail loop should not call heavy planning")),
        ):
            result = asyncio.run(
                build_planning_detail_result_async(
                    {
                        "projectId": "project-detail",
                        "planningSessionId": "session-detail",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "core_benefits": ["가볍다"],
                            "target_customer": "1인가구",
                            "cta_goal": "상세페이지 클릭 유도",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "target_duration_sec": 20,
                        },
                        "latestBrief": {
                            "project_brief": {
                                "story_direction": "문제 제기 후 해결",
                                "target_reaction": "신뢰",
                            },
                        },
                        "messages": [
                            {"role": "user", "message_type": "planning_workspace_entered", "content": "pt2 시작", "payload": {}}
                        ],
                    },
                    planning_mode="revise",
                )
            )

        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertFalse(result["readyForApproval"])
        self.assertEqual(len(result["clarifyingQuestions"]), 1)
        self.assertEqual(result["clarifyingQuestions"][0]["slotKey"], "proof_source")
        self.assertIn("questionId", result["clarifyingQuestions"][0])
        self.assertIn("referenceInsight", result["clarifyingQuestions"][0])
        self.assertIn("reasonWhyAsked", result["clarifyingQuestions"][0])
        self.assertIn("responseType", result["clarifyingQuestions"][0])
        self.assertEqual(result["assistantMessage"], result["clarifyingQuestions"][0]["question"])
        self.assertIn("detail_gap_state", result["planningArtifacts"])
        self.assertFalse(result["planningArtifacts"]["ready_to_finalize"])
        self.assertFalse(result["planningSurface"]["ready_to_finalize"])

    def test_build_planning_detail_result_async_marks_ready_to_finalize_when_no_gap_remains(self):
        readiness = {
            "slot_readiness": {
                slot: {"score": 3, "reason": "ok"}
                for slot in (
                    "core_subject",
                    "target_audience",
                    "viewer_problem",
                    "main_benefit",
                    "proof_source",
                    "cta_goal",
                    "benchmark_transfer_intent",
                    "production_constraints",
                )
            },
            "planning_readiness": {
                "level": "guide_ready",
                "overall_score": 92,
                "can_generate_concept": True,
                "can_generate_filming_guide": True,
                "blocking_slots": [],
                "weak_slots": [],
                "strong_slots": ["core_subject"],
                "reason": "enough for generation",
            },
        }
        with patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=readiness),
        ):
            result = asyncio.run(
                build_planning_detail_result_async(
                    {
                        "projectId": "project-detail-ready",
                        "planningSessionId": "session-detail-ready",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "core_benefits": ["가볍다"],
                            "target_customer": "1인가구",
                            "cta_goal": "상세페이지 클릭 유도",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "target_duration_sec": 20,
                            "shoot_environment": "거실 촬영 가능",
                        },
                        "latestBrief": {
                            "project_brief": {
                                "story_direction": "문제 제기 후 해결",
                                "target_reaction": "신뢰",
                            },
                        },
                        "messages": [
                            {
                                "role": "user",
                                "message_type": "slot_answer",
                                "content": "레퍼런스 적용 방식",
                                "payload": {
                                    "answer_source": "planning_pt1",
                                    "slot_key": "benchmark_transfer_intent",
                                    "selected_option_value": "문제 지적 후 해결로 전개",
                                },
                            }
                        ],
                    },
                    planning_mode="revise",
                )
            )

        self.assertFalse(result["readyForApproval"])
        self.assertEqual(result["planningStatus"], "WAITING_FOR_USER")
        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertTrue(result["planningArtifacts"]["detail_gap_state"]["is_sufficient"])
        self.assertTrue(result["planningArtifacts"]["ready_to_finalize"])
        self.assertTrue(result["planningSurface"]["ready_to_finalize"])
        self.assertEqual(result["assistantMessage"], "추가 질문 없이 최종 기획안 생성을 시작할 수 있습니다.")

    def test_build_planning_detail_result_async_stops_when_guide_ready_with_weak_core_subject(self):
        readiness = {
            "slot_readiness": {
                "core_subject": {"score": 1, "reason": "상품군만 있음"},
                "target_audience": {"score": 3, "reason": "ok"},
                "viewer_problem": {"score": 3, "reason": "ok"},
                "main_benefit": {"score": 3, "reason": "ok"},
                "proof_source": {"score": 3, "reason": "ok"},
                "cta_goal": {"score": 3, "reason": "ok"},
                "benchmark_transfer_intent": {"score": 3, "reason": "ok"},
                "production_constraints": {"score": 3, "reason": "ok"},
            },
            "planning_readiness": {
                "level": "guide_ready",
                "overall_score": 88,
                "can_generate_concept": True,
                "can_generate_filming_guide": True,
                "blocking_slots": [],
                "weak_slots": ["core_subject"],
                "strong_slots": ["target_audience", "viewer_problem"],
                "reason": "모델명은 약하지만 촬영 가이드는 생성 가능",
            },
        }
        with patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=readiness),
        ):
            result = asyncio.run(
                build_planning_detail_result_async(
                    {
                        "projectId": "project-detail-weak-core",
                        "planningSessionId": "session-detail-weak-core",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "",
                            "core_problem": "머리카락 청소가 반복 노동",
                            "core_benefits": ["번거로움 해소"],
                            "target_customer": "바쁜 직장인",
                            "cta_goal": "구매페이지",
                            "one_line_intro": "로봇청소기 홍보",
                            "proof_points": ["머리카락 흡입"],
                            "target_duration_sec": 30,
                            "shoot_environment": "집",
                        },
                        "messages": [
                            {
                                "role": "user",
                                "message_type": "free_text",
                                "content": "정보전달",
                                "payload": {
                                    "event_type": "pt2_answer",
                                    "answer_source": "planning_pt2",
                                    "slot_key": "benchmark_transfer_intent",
                                    "question_id": "q_benchmark_transfer_intent",
                                    "question_text": "벤치마킹할 영상의 스타일 중 무엇을 강조할까요?",
                                    "raw_answer": "정보전달",
                                },
                            }
                        ],
                    },
                    planning_mode="revise",
                )
            )

        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertTrue(result["planningArtifacts"]["detail_gap_state"]["is_sufficient"])
        self.assertEqual(
            result["planningArtifacts"]["detail_gap_state"]["completion_reason"],
            "filming_guide_ready_without_blocking_slots",
        )
        self.assertTrue(result["planningSurface"]["ready_to_finalize"])
        self.assertEqual(result["assistantMessage"], "추가 질문 없이 최종 기획안 생성을 시작할 수 있습니다.")

    def test_build_planning_detail_result_async_exhausts_repeated_pt2_slot(self):
        readiness = {
            "slot_readiness": {
                "core_subject": {"score": 3, "reason": "ok"},
                "target_audience": {"score": 3, "reason": "ok"},
                "viewer_problem": {"score": 3, "reason": "ok"},
                "main_benefit": {"score": 3, "reason": "ok"},
                "proof_source": {"score": 1, "reason": "proof is still too vague"},
                "cta_goal": {"score": 3, "reason": "ok"},
                "benchmark_transfer_intent": {"score": 3, "reason": "ok"},
                "production_constraints": {"score": 3, "reason": "ok"},
            },
            "planning_readiness": {
                "level": "concept_ready",
                "overall_score": 76,
                "can_generate_concept": True,
                "can_generate_filming_guide": False,
                "blocking_slots": ["proof_source"],
                "weak_slots": [],
                "strong_slots": ["core_subject", "target_audience"],
                "reason": "proof detail is not enough",
            },
        }
        with patch(
            "src.platform.runtime_entrypoints.evaluate_product_promotion_readiness",
            new=AsyncMock(return_value=readiness),
        ):
            result = asyncio.run(
                build_planning_detail_result_async(
                    {
                        "projectId": "project-detail-exhausted",
                        "planningSessionId": "session-detail-exhausted",
                        "category": "PRODUCT_PROMOTION",
                        "currentStep": "PLANNING",
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "core_benefits": ["가볍다"],
                            "target_customer": "1인가구",
                            "cta_goal": "상세페이지 클릭 유도",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "target_duration_sec": 20,
                            "shoot_environment": "거실 촬영 가능",
                        },
                        "latestBrief": {
                            "project_brief": {
                                "story_direction": "문제 제기 후 해결",
                                "target_reaction": "신뢰",
                            },
                        },
                        "messages": [
                            {
                                "role": "user",
                                "message_type": "free_text",
                                "content": "자동 비움 전후를 찍을 수 있어요.",
                                "payload": {
                                    "event_type": "pt2_answer",
                                    "answer_source": "planning_pt2",
                                    "slot_key": "proof_source",
                                },
                            },
                            {
                                "role": "user",
                                "message_type": "free_text",
                                "content": "반려동물 털 흡입 장면도 찍을 수 있어요.",
                                "payload": {
                                    "event_type": "pt2_answer",
                                    "answer_source": "planning_pt2",
                                    "slot_key": "proof_source",
                                },
                            },
                        ],
                    },
                    planning_mode="revise",
                )
            )

        detail_gap_state = result["planningArtifacts"]["detail_gap_state"]
        self.assertEqual(result["clarifyingQuestions"], [])
        self.assertEqual(detail_gap_state["exhausted_slots"], ["proof_source"])
        self.assertEqual(detail_gap_state["answered_counts"], {"proof_source": 2})
        self.assertTrue(detail_gap_state["is_sufficient"])

    def test_build_generation_result_returns_guide_and_script(self):
        result = build_generation_result(
            {
                "projectId": "project-1",
                "category": "PRODUCT_PROMOTION",
                "canonicalSlotState": {
                    "reopened_slots": ["hook_point", "cta_goal"],
                    "priority_slots": ["cta_goal", "hook_point"],
                    "revision_target_slots": ["cta_goal", "hook_point"],
                    "requested_values": {"cta_goal": "더 직접적인 클릭 유도"},
                    "revision_summary": "CTA와 후킹을 더 직접적으로 수정",
                },
                "projectBrief": {
                    "hook_direction": "문제 제기형",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "cta_direction": "상세페이지 클릭 유도",
                    "target_audience": "1인가구",
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "beat_1_hook",
                            "beat_goal": "문제를 바로 던진다.",
                            "visual_intent": "무거운 청소기를 드는 답답한 순간",
                            "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                            "subtitle_intent": "꺼내기도 버거운 청소기",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["hook_idea", "edit_pace"],
                        },
                        {
                            "beat_id": "beat_2_solution",
                            "beat_goal": "제품 해결을 바로 보여준다.",
                            "visual_intent": "가볍게 꺼내는 제품 손동작",
                            "spoken_intent": "이제는 가볍게 꺼내 바로 씁니다.",
                            "subtitle_intent": "가볍게 꺼내 바로 사용",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["structure", "proof"],
                        },
                        {
                            "beat_id": "beat_3_cta",
                            "beat_goal": "행동 유도로 닫는다.",
                            "visual_intent": "상세페이지 진입을 보여주는 손동작",
                            "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                            "subtitle_intent": "지금 바로 확인하기",
                            "transition_rule": "hold_and_resolve",
                            "reference_dimensions": ["cta"],
                        },
                    ],
                    "filming_guide_blueprint": {
                        "camera_energy": "fast",
                        "subtitle_system": "keyword_punch",
                        "face_exposure": "제품/손 위주",
                    },
                    "script_blueprint": {
                        "beat_script_outline": [
                            {
                                "beat_id": "beat_1_hook",
                                "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                "subtitle_intent": "꺼내기도 버거운 청소기",
                            },
                            {
                                "beat_id": "beat_2_solution",
                                "spoken_intent": "이제는 가볍게 꺼내 바로 씁니다.",
                                "subtitle_intent": "가볍게 꺼내 바로 사용",
                            },
                            {
                                "beat_id": "beat_3_cta",
                                "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_intent": "지금 바로 확인하기",
                            },
                        ]
                    },
                },
                "adaptationRules": {},
                "riskReport": {
                    "risk_items": [],
                    "claim_risk_level": "low",
                },
                "benchmarkProfile": {
                    "edit_pace": "fast",
                    "narration_mode": "voiceover",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {},
                "analysisRawPayload": {},
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "cta_goal": "상세페이지 클릭 유도",
                    "target_duration_sec": 20,
                },
            }
        )

        self.assertIn("guideContent", result)
        self.assertIn("scriptContent", result)
        self.assertIn("filming_guide", result["guideContent"])
        self.assertIn("script_payload", result["guideContent"])
        self.assertIn("planning_blueprint", result["guideContent"]["filming_guide"])
        self.assertIn("delivery_strategy", result["guideContent"]["filming_guide"])
        self.assertIn("delivery_strategy", result["guideContent"]["script_payload"])
        self.assertIn("output_audit_report", result["guideContent"])
        self.assertIn("production_surface", result["guideContent"])
        self.assertIn("evaluation_trace", result["guideContent"])
        self.assertEqual(result["guideContent"]["generation_strategy_context"]["revision_hints"]["reopened_slots"], ["hook_point", "cta_goal"])
        self.assertEqual(result["productionSurface"]["revision_focus"]["reopened_slots"], ["hook_point", "cta_goal"])
        self.assertGreaterEqual(len(result["productionSurface"]["revision_focus"]["scene_rewrite_targets"]), 2)
        self.assertIn("qaSurface", result)
        self.assertEqual(result["evaluationTrace"]["stage"], "generation")
        self.assertIn("evaluationSummary", result["evaluationTrace"])
        self.assertEqual(result["guideContent"]["evaluation_trace"]["selectedVariantId"], "balanced")
        self.assertEqual(result["categoryProfile"]["category"], "PRODUCT_PROMOTION")
        self.assertIn("evaluation_summary", result["qaSurface"])
        self.assertIn("scorecard_preview", result["qaSurface"])
        self.assertEqual(result["qaSurface"]["revision_focus"]["reopened_slot_count"], 2)
        self.assertEqual(result["guideContent"]["script_payload"]["scene_count"], 3)
        self.assertEqual(result["guideContent"]["filming_guide"]["scenes"][0]["subject"], "무거운 청소기를 드는 답답한 순간")
        self.assertTrue(result["scriptContent"].startswith("| 타임라인 |"))

    def test_build_generation_result_includes_variant_bundle_when_requested(self):
        result = build_generation_result(
            {
                "projectId": "project-variant",
                "generationMode": "explore",
                "variantCount": 3,
                "category": "PRODUCT_PROMOTION",
                "projectBrief": {
                    "hook_direction": "문제 제기형",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "cta_direction": "상세페이지 클릭 유도",
                    "target_audience": "1인가구",
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "beat_1_hook",
                            "beat_goal": "문제를 바로 던진다.",
                            "visual_intent": "무거운 청소기를 드는 답답한 순간",
                            "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                            "subtitle_intent": "꺼내기도 버거운 청소기",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["hook_idea"],
                        },
                        {
                            "beat_id": "beat_2_proof",
                            "beat_goal": "제품 해결을 바로 보여준다.",
                            "visual_intent": "가볍게 꺼내는 제품 손동작",
                            "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                            "subtitle_intent": "초경량 설계",
                            "proof_insertion": "초경량 설계",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["proof"],
                        },
                        {
                            "beat_id": "beat_3_cta",
                            "beat_goal": "행동 유도로 닫는다.",
                            "visual_intent": "상세페이지 진입을 보여주는 손동작",
                            "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                            "subtitle_intent": "지금 바로 확인하기",
                            "transition_rule": "hold_and_resolve",
                            "reference_dimensions": ["cta"],
                        },
                    ],
                    "filming_guide_blueprint": {
                        "camera_energy": "fast",
                        "subtitle_system": "keyword_punch",
                        "face_exposure": "제품/손 위주",
                    },
                    "script_blueprint": {
                        "hook_line_candidates": ["무거운 청소기, 꺼내기부터 지치지 않나요?"],
                        "cta_variants": ["상세페이지에서 지금 바로 확인해 보세요."],
                        "beat_script_outline": [
                            {
                                "beat_id": "beat_1_hook",
                                "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                "subtitle_intent": "꺼내기도 버거운 청소기",
                            },
                            {
                                "beat_id": "beat_2_proof",
                                "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "subtitle_intent": "초경량 설계",
                            },
                            {
                                "beat_id": "beat_3_cta",
                                "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_intent": "지금 바로 확인하기",
                            },
                        ],
                    },
                },
                "adaptationRules": {
                    "selection_policy": {
                        "priority_dimensions": ["hook_idea", "proof", "cta"],
                    }
                },
                "riskReport": {
                    "risk_items": [],
                    "claim_risk_level": "low",
                },
                "benchmarkProfile": {
                    "edit_pace": "fast",
                    "narration_mode": "voiceover",
                    "hook_summary": "문제 제기형 훅",
                },
                "benchmarkDna": {},
                "analysisRawPayload": {},
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "core_problem": "무거워서 자주 쓰기 어렵다",
                    "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                    "proof_points": ["초경량 설계"],
                    "cta_goal": "상세페이지 클릭 유도",
                    "target_duration_sec": 20,
                },
            }
        )

        self.assertIn("variant_bundle", result["guideContent"])
        self.assertIn("generation_scorecard", result["guideContent"])
        self.assertEqual(result["guideContent"]["variant_bundle"]["requested_variant_count"], 3)
        self.assertEqual(len(result["guideContent"]["variant_bundle"]["variants"]), 3)
        self.assertEqual(result["guideContent"]["variant_bundle"]["selected_variant_id"], "balanced")
        self.assertIn("comparison_summary", result["guideContent"]["variant_bundle"])
        self.assertIn("selected_variant_scorecard", result["guideContent"]["variant_bundle"])
        self.assertIn("scorecard", result["guideContent"]["variant_bundle"]["variants"][0])
        self.assertIn("script_payload", result["guideContent"]["variant_bundle"]["variants"][0])
        self.assertIn("output_audit_report", result["guideContent"]["variant_bundle"]["variants"][0])
        self.assertIn("production_surface", result["guideContent"])
        self.assertIn("variantBundle", result)
        self.assertEqual(result["evaluationTrace"]["variantCount"], 3)
        self.assertEqual(result["variantBundle"]["selected_variant_id"], "balanced")
        self.assertEqual(result["qaSurface"]["variant_overview"]["variant_count"], 3)
        self.assertGreaterEqual(result["qaSurface"]["evaluation_summary"]["metric_score_count"], 1)

    def test_build_generation_result_async_applies_quality_review(self):
        with patch(
            "src.platform.runtime_entrypoints.maybe_run_generation_quality_loop",
            new=AsyncMock(
                return_value=(
                    {
                        "meta": {"target_duration_sec": 20},
                        "production_specs": {
                            "target_cps": 5.0,
                            "target_silence_ratio": 0.12,
                            "recommended_cut_count": 3,
                            "person_appears": False,
                        },
                        "camera_guide": {"primary_angle": "제품/손 위주", "movement": "fast", "face_instruction": "얼굴 금지"},
                        "layout_guide": {"subtitle_zone": "하단", "text_density": "낮음"},
                        "differentiation": {
                            "inspired_from_reference": "빠른 템포",
                            "unique_to_creator": "proof를 앞당김",
                            "target_audience": "1인가구",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta": "상세페이지 클릭 유도",
                        },
                        "planning_blueprint": {},
                        "scenes": [
                            {
                                "scene_number": 1,
                                "time_range": "00:00~00:06",
                                "duration_sec": 6,
                                "shot_type": "클로즈업",
                                "camera_action": "빠른 줌인",
                                "subject": "수정된 훅 장면",
                                "narration": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                "subtitle_text": "꺼내기부터 버겁다",
                                "transition": "hard_cut",
                                "director_note": "문제를 더 직접적으로 보여준다",
                            },
                            {
                                "scene_number": 2,
                                "time_range": "00:06~00:13",
                                "duration_sec": 7,
                                "shot_type": "클로즈업",
                                "camera_action": "고정샷 후 하드컷",
                                "subject": "가볍게 들어 올리는 proof 장면",
                                "narration": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "subtitle_text": "초경량 설계",
                                "transition": "hard_cut",
                                "director_note": "proof를 앞당겨 보여준다",
                            },
                            {
                                "scene_number": 3,
                                "time_range": "00:13~00:20",
                                "duration_sec": 7,
                                "shot_type": "미디엄 샷",
                                "camera_action": "고정샷",
                                "subject": "상세페이지 유도 장면",
                                "narration": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_text": "지금 바로 확인하기",
                                "transition": "hold",
                                "director_note": "CTA를 크게 보여준다",
                            },
                        ],
                    },
                    "| 타임라인 |\n| :--- |\n| 00:00~00:06 | 수정 스크립트 |",
                    {
                        "approved": True,
                        "verdict": "proof와 CTA 반영이 충분합니다.",
                        "benchmark_fit_score": 5,
                        "claim_safety_score": 5,
                        "shootability_score": 4,
                        "script_alignment_score": 5,
                        "cta_clarity_score": 5,
                        "repair_count": 1,
                    },
                )
            ),
        ):
            result = asyncio.run(
                build_generation_result_async(
                    {
                        "projectId": "project-1",
                        "generationRequestId": "generation-1",
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "문제 제기형",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta_direction": "상세페이지 클릭 유도",
                            "target_audience": "1인가구",
                        },
                        "adaptationRules": {},
                        "riskReport": {
                            "risk_items": [],
                            "claim_risk_level": "low",
                        },
                        "benchmarkProfile": {
                            "edit_pace": "fast",
                            "narration_mode": "voiceover",
                            "hook_summary": "문제 제기형 훅",
                        },
                        "benchmarkDna": {},
                        "analysisRawPayload": {},
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "cta_goal": "상세페이지 클릭 유도",
                            "target_duration_sec": 20,
                        },
                    }
                )
            )

        self.assertEqual(result["guideContent"]["filming_guide"]["scenes"][0]["subject"], "수정된 훅 장면")
        self.assertEqual(result["guideContent"]["generation_quality_review"]["repair_count"], 1)
        self.assertEqual(result["generationQualityReview"]["repair_count"], 1)
        self.assertTrue(result["scriptContent"].startswith("| 타임라인 |"))

    def test_build_generation_result_async_selects_best_variant_by_review_score(self):
        async def fake_quality_loop(*, filming_guide, script_markdown, generation_strategy_context, validation_context, job_id):
            variant_id = generation_strategy_context.get("generation_variant", {}).get("variant_id")
            reviewed_guide = dict(filming_guide)
            reviewed_scenes = list(reviewed_guide.get("scenes") or [])
            if reviewed_scenes:
                reviewed_scenes[0] = {
                    **reviewed_scenes[0],
                    "subject": f"{variant_id} 첫 장면",
                }
            reviewed_guide["scenes"] = reviewed_scenes
            reviewed_script = f"| 타임라인 |\n| :--- |\n| 00:00~00:06 | {variant_id} 스크립트 |"

            score_map = {
                "balanced": 4,
                "hook_push": 4,
                "proof_push": 5,
            }
            score = score_map.get(variant_id, 3)
            approved = variant_id == "proof_push"
            return (
                reviewed_guide,
                reviewed_script,
                {
                    "approved": approved,
                    "verdict": f"{variant_id} 검수 결과",
                    "benchmark_fit_score": score,
                    "claim_safety_score": 5,
                    "shootability_score": score,
                    "script_alignment_score": score,
                    "cta_clarity_score": score,
                    "repair_count": 0,
                },
            )

        with patch(
            "src.platform.runtime_entrypoints.maybe_run_generation_quality_loop",
            new=AsyncMock(side_effect=fake_quality_loop),
        ):
            result = asyncio.run(
                build_generation_result_async(
                    {
                        "projectId": "project-variant-async",
                        "generationRequestId": "generation-variant-1",
                        "generationMode": "explore",
                        "variantCount": 3,
                        "category": "PRODUCT_PROMOTION",
                        "projectBrief": {
                            "hook_direction": "문제 제기형",
                            "core_message": "가볍게 꺼내 바로 쓰는 경험",
                            "cta_direction": "상세페이지 클릭 유도",
                            "target_audience": "1인가구",
                            "storyboard_rewrite_plan": [
                                {
                                    "beat_id": "beat_1_hook",
                                    "beat_goal": "문제를 바로 던진다.",
                                    "visual_intent": "무거운 청소기를 드는 답답한 순간",
                                    "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                    "subtitle_intent": "꺼내기도 버거운 청소기",
                                    "transition_rule": "hard_cut",
                                    "reference_dimensions": ["hook_idea"],
                                },
                                {
                                    "beat_id": "beat_2_proof",
                                    "beat_goal": "제품 해결을 바로 보여준다.",
                                    "visual_intent": "가볍게 꺼내는 제품 손동작",
                                    "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                    "subtitle_intent": "초경량 설계",
                                    "proof_insertion": "초경량 설계",
                                    "transition_rule": "hard_cut",
                                    "reference_dimensions": ["proof"],
                                },
                                {
                                    "beat_id": "beat_3_cta",
                                    "beat_goal": "행동 유도로 닫는다.",
                                    "visual_intent": "상세페이지 진입을 보여주는 손동작",
                                    "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                                    "subtitle_intent": "지금 바로 확인하기",
                                    "transition_rule": "hold_and_resolve",
                                    "reference_dimensions": ["cta"],
                                },
                            ],
                            "filming_guide_blueprint": {
                                "camera_energy": "fast",
                                "subtitle_system": "keyword_punch",
                                "face_exposure": "제품/손 위주",
                            },
                            "script_blueprint": {
                                "hook_line_candidates": ["무거운 청소기, 꺼내기부터 지치지 않나요?"],
                                "cta_variants": ["상세페이지에서 지금 바로 확인해 보세요."],
                                "beat_script_outline": [
                                    {
                                        "beat_id": "beat_1_hook",
                                        "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                        "subtitle_intent": "꺼내기도 버거운 청소기",
                                    },
                                    {
                                        "beat_id": "beat_2_proof",
                                        "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                        "subtitle_intent": "초경량 설계",
                                    },
                                    {
                                        "beat_id": "beat_3_cta",
                                        "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                                        "subtitle_intent": "지금 바로 확인하기",
                                    },
                                ],
                            },
                        },
                        "adaptationRules": {
                            "selection_policy": {
                                "priority_dimensions": ["hook_idea", "proof", "cta"],
                            }
                        },
                        "riskReport": {
                            "risk_items": [],
                            "claim_risk_level": "low",
                        },
                        "benchmarkProfile": {
                            "edit_pace": "fast",
                            "narration_mode": "voiceover",
                            "hook_summary": "문제 제기형 훅",
                        },
                        "benchmarkDna": {},
                        "analysisRawPayload": {},
                        "productFactSheet": {
                            "product_name": "테스트 상품",
                            "core_problem": "무거워서 자주 쓰기 어렵다",
                            "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                            "proof_points": ["초경량 설계"],
                            "cta_goal": "상세페이지 클릭 유도",
                            "target_duration_sec": 20,
                        },
                    }
                )
            )

        self.assertEqual(result["guideContent"]["variant_bundle"]["selected_variant_id"], "proof_push")
        self.assertEqual(result["guideContent"]["filming_guide"]["scenes"][0]["subject"], "proof_push 첫 장면")
        self.assertEqual(result["guideContent"]["generation_quality_review"]["benchmark_fit_score"], 5)
        self.assertEqual(result["guideContent"]["generation_scorecard"]["traceability"]["priority_dimensions"], ["hook_idea", "proof", "cta"])
        self.assertIn("output_audit_report", result["guideContent"])
        self.assertIn("production_surface", result["guideContent"])
        self.assertIn("scorecard", result["guideContent"]["variant_bundle"]["variants"][0])
        self.assertEqual(result["generationScorecard"]["traceability"]["priority_dimensions"], ["hook_idea", "proof", "cta"])
        self.assertEqual(result["qaSurface"]["selected_variant"]["variant_id"], "proof_push")
        self.assertIn("proof_push 스크립트", result["scriptContent"])


if __name__ == "__main__":
    unittest.main()
