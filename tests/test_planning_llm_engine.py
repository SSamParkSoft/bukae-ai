import asyncio
import unittest
from unittest.mock import patch

from src.platform.planning import planning_llm_engine
from src.platform.planning import planning_llm_stage_runner
from src.platform.planning.planning_llm_engine import maybe_run_llm_planning_pipeline
from src.platform.planning.planning_llm_stage_runner import PlanningLlmStageRunner
from src.platform.planning.planning_state_payload import PlanningArtifacts


class PlanningLlmEngineTest(unittest.TestCase):
    def test_normalize_angle_judge_scores_accepts_ten_point_llm_output(self):
        result = planning_llm_engine._normalize_angle_judge_scores(
            {
                "winning_angle": {
                    "angle_id": "angle_a",
                    "title": "A",
                    "overall": 9.5,
                    "score_breakdown": {
                        "selection_fidelity": 8.2,
                        "product_fit": 0.76,
                    },
                },
                "angle_scorecard": [
                    {
                        "angle_id": "angle_a",
                        "title": "A",
                        "scores": {
                            "selection_fidelity": 8.2,
                            "product_fit": 7.5,
                        },
                        "overall": 9.5,
                        "recommended": True,
                        "verdict": "좋음",
                    }
                ],
            }
        )

        self.assertEqual(result["winning_angle"]["overall"], 0.95)
        self.assertEqual(result["winning_angle"]["score_breakdown"]["selection_fidelity"], 0.82)
        self.assertEqual(result["winning_angle"]["score_breakdown"]["product_fit"], 0.76)
        self.assertEqual(result["angle_scorecard"][0]["overall"], 0.95)
        self.assertEqual(result["angle_scorecard"][0]["scores"]["selection_fidelity"], 0.82)
        self.assertEqual(result["angle_scorecard"][0]["scores"]["product_fit"], 0.75)

    def test_generate_json_routes_planning_review_to_fast_by_default(self):
        captured = {}

        async def fake_generate_json_structured_async(**kwargs):
            captured["route"] = kwargs["route"]
            captured["temperature"] = kwargs["temperature"]
            return {"ok": True}

        with patch.object(planning_llm_stage_runner.llm_client, "load_prompt", return_value={"system_instruction": "sys"}), \
             patch.object(
                 planning_llm_stage_runner.llm_client,
                 "generate_json_structured_async",
                 side_effect=fake_generate_json_structured_async,
             ):
            result = asyncio.run(
                PlanningLlmStageRunner()._generate_json(
                    "planning_quality_critic_prompt",
                    "prompt",
                    {"type": "object"},
                    route="review",
                )
            )

        self.assertEqual(result, {"ok": True})
        self.assertEqual(captured["route"], "fast")
        self.assertEqual(captured["temperature"], 0.24)

    def test_clarifying_question_polish_uses_fast_route(self):
        captured = {}

        async def fake_generate_json(prompt_name, prompt, schema, route):
            captured["prompt_name"] = prompt_name
            captured["route"] = route
            return {
                "questions": [
                    {
                        "question_id": "q_hook_point",
                        "slot_key": "hook_point",
                        "title": "초반 훅",
                        "question": "첫 2초에 어떤 불편을 가장 먼저 찌를까요?",
                        "reference_insight": "레퍼런스는 초반 문제를 먼저 고정합니다.",
                        "reason_why_asked": "첫 장면 자막과 내레이션 방향을 정합니다.",
                        "question_type": "single_select_with_custom",
                        "options": [
                            {"option_id": "hook_point:1", "label": "무거움", "value": "무거움"},
                            {"option_id": "hook_point:2", "label": "시간 낭비", "value": "시간 낭비"},
                        ],
                        "allow_custom": True,
                        "custom_placeholder": "직접 입력",
                        "required": True,
                        "priority": 1,
                    }
                ]
            }

        with patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._format_prompt", return_value="prompt"), \
             patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fake_generate_json):
            questions = asyncio.run(
                PlanningLlmStageRunner().run_clarifying_question_polish(
                    {"current_target_slots": ["hook_point"]},
                    reference_dimension_cards=[],
                    selection_policy={},
                    angle_judge={},
                    blueprint={},
                    critic={},
                    execution_polish={},
                )
            )

        self.assertEqual(captured["prompt_name"], "planning_clarifying_question_prompt")
        self.assertEqual(captured["route"], "fast")
        self.assertEqual(questions[0]["slot_key"], "hook_point")

    def test_reference_forensics_prompt_receives_reference_template_context(self):
        captured = {}

        async def fake_generate_json(prompt_name, prompt, schema, route):
            captured["prompt"] = prompt
            captured["route"] = route
            return {"reference_dimension_cards": []}

        state = {
            "reference_template": {
                "selectedCreationMode": "reference_template",
                "referenceTemplatePreparationId": "prep-1",
                "slots": [{"slotId": "slot-1", "value": "사용자 소재"}],
                "displayFrameworkSummary": {"sceneCount": 1},
                "generationContext": {"sceneOutline": [{"sceneId": "reference_scene_1"}]},
            },
            "planning_llm_context": {
                "reference_template": {
                    "selectedCreationMode": "reference_template",
                    "referenceTemplatePreparationId": "prep-1",
                    "slots": [{"slotId": "slot-1", "value": "사용자 소재"}],
                    "displayFrameworkSummary": {"sceneCount": 1},
                    "generationContext": {"sceneOutline": [{"sceneId": "reference_scene_1"}]},
                }
            },
        }

        with patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fake_generate_json):
            result = asyncio.run(PlanningLlmStageRunner().run_reference_forensics(state))

        self.assertEqual(result, [])
        self.assertEqual(captured["route"], "quality")
        self.assertIn("reference_template:", captured["prompt"])
        self.assertIn("사용자 소재", captured["prompt"])
        self.assertIn("prep-1", captured["prompt"])

    def test_maybe_run_llm_planning_pipeline_returns_empty_when_unavailable(self):
        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=False):
            result = asyncio.run(maybe_run_llm_planning_pipeline({}))

        self.assertEqual(result, {})

    def test_fast_product_promotion_finalize_skips_heavy_llm_chain_when_slots_are_ready(self):
        async def fail_generate_json(prompt_name, prompt, schema, route):
            raise AssertionError(f"heavy LLM stage should not run: {prompt_name}")

        state = {
            "category": "PRODUCT_PROMOTION",
            "planning_mode": "finalize",
            "canonical_slot_state": {
                "missing_slots": [],
                "filled_slots": {
                    "core_subject": "불닭볶음면",
                    "hook_point": "불닭, 계란, 냉면육수 조합",
                    "story_direction": "문제 제기 후 해결",
                    "core_message": "시원하고 자극적인 여름 레시피",
                    "target_reaction": "저장하고 따라 해보고 싶다는 반응",
                    "cta_goal": "저장/공유 유도",
                    "proof_source": "완성 비주얼과 실제 먹는 반응",
                },
            },
            "product_facts": {
                "product_name": "불닭볶음면",
                "proof_points": ["완성 비주얼과 실제 먹는 반응"],
                "cta_goal": "저장/공유 유도",
            },
            "creative_brief": {
                "target_audience": "매번 같은 불닭 조합이 지겨운 숏폼 시청자",
                "core_message": "시원하고 자극적인 여름 레시피",
            },
            "planning_llm_context": {
                "benchmark_summary": {
                    "hook_summary": "레퍼런스는 초반에 비밀을 폭로하는 훅으로 멈춰 세웁니다.",
                    "structure_summary": "문제 제기 후 근거와 해결을 빠르게 보여줍니다.",
                    "cta_summary": "마지막에 저장/댓글 행동을 유도합니다.",
                }
            },
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True), \
             patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fail_generate_json):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        artifacts = result["planning_llm_artifacts"]
        PlanningArtifacts.model_validate(artifacts)
        storyboard = artifacts["storyboard_rewrite_plan"]
        self.assertEqual(result["candidate_angles"], [])
        self.assertTrue(artifacts["planning_trace"]["fast_finalize"])
        self.assertEqual([beat["beat_id"] for beat in storyboard], ["scene_1_hook", "scene_2_problem", "scene_3_proof", "scene_4_cta"])
        self.assertIn("불닭, 계란, 냉면육수", storyboard[0]["visual_intent"])
        self.assertIn("저장/공유 유도", storyboard[3]["subtitle_intent"])
        self.assertEqual(result["clarifying_question_overrides"], [])

    def test_fast_product_promotion_structure_transfer_accepts_two_reference_events(self):
        state = {
            "category": "PRODUCT_PROMOTION",
            "planning_mode": "finalize",
            "canonical_slot_state": {
                "missing_slots": [],
                "filled_slots": {
                    "core_subject": "식칼",
                    "hook_point": "무뎌진 칼날",
                    "story_direction": "결과 먼저 보여주기",
                    "core_message": "체감되는 절삭력",
                    "target_reaction": "구매 욕구",
                    "cta_goal": "런칭 특가 구매",
                    "proof_source": "과일 썰기",
                },
            },
            "product_facts": {
                "product_name": "에리카 장미식칼",
                "proof_points": ["과일 썰기"],
            },
            "reference_transfer": {
                "reference_usage_mode": "structure_transfer",
                "reference_timeline": [
                    {"scene_number": 1, "role": "hook", "scene_function": "결과 선공개"},
                    {"scene_number": 2, "role": "cta", "scene_function": "행동 유도"},
                ],
                "silent_gap_beats": [],
                "has_meaningful_silent_gaps": False,
            },
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        artifacts = result["planning_llm_artifacts"]
        storyboard = artifacts["storyboard_rewrite_plan"]
        self.assertEqual([beat["beat_id"] for beat in storyboard], ["reference_scene_1", "reference_scene_2"])
        self.assertEqual(len(artifacts["filming_guide_blueprint"]["must_capture_shots"]), 2)
        self.assertEqual(artifacts["script_blueprint"]["hook_line_candidates"], [storyboard[0]["spoken_intent"]])
        self.assertEqual(result["creative_brief_review"]["hook_line"], storyboard[0]["spoken_intent"])

    def test_fast_product_promotion_finalize_sanitizes_contextual_slot_values_for_summary(self):
        state = {
            "category": "PRODUCT_PROMOTION",
            "planning_mode": "finalize",
            "canonical_slot_state": {
                "missing_slots": [],
                "filled_slots": {
                    "core_subject": "불닭볶음면",
                    "hook_point": "불닭, 계란, 냉면육수 조합",
                    "story_direction": (
                        "질문 맥락: 불닭볶음면의 매력을 어떤 순서로 보여주는 것이 가장 효과적일까요? "
                        "/ 사용자 답변: 결과 먼저 보여주기 / 질문 의도: 레퍼런스는 균형 잡힌 템포를 사용합니다. "
                        "/ 대상 슬롯: story_direction"
                    ),
                    "core_message": "시원하고 자극적인 여름 레시피",
                    "target_reaction": "댓글로 따라 해보고 싶다는 반응",
                    "cta_goal": (
                        "질문 맥락: 영상의 마지막에 시청자가 어떤 행동을 하길 원하시나요? "
                        "/ 사용자 답변: 댓글로 레시피 문의하기 / 질문 의도: 명확한 행동 추천을 유도합니다. "
                        "/ 대상 슬롯: cta_goal"
                    ),
                    "proof_source": "완성 비주얼과 실제 먹는 반응",
                },
            },
            "product_facts": {
                "product_name": "불닭볶음면",
                "proof_points": ["완성 비주얼과 실제 먹는 반응"],
            },
            "planning_llm_context": {
                "benchmark_summary": {
                    "hook_summary": "초반에 결과를 먼저 보여주는 구조",
                    "structure_summary": "문제 제기 후 근거와 해결을 빠르게 보여줍니다.",
                    "cta_summary": "마지막에 댓글 행동을 유도합니다.",
                }
            },
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        review = result["creative_brief_review"]
        summary = review["proposed_summary"]
        self.assertIn("결과 먼저 보여주기 구조", summary)
        self.assertIn("댓글로 레시피 문의하기", summary)
        self.assertIn("숏폼 기획", summary)
        self.assertNotIn("상품홍보 기획", summary)
        self.assertNotIn("질문 맥락", summary)
        self.assertNotIn("질문 의도", summary)
        self.assertNotIn("대상 슬롯", summary)
        artifacts = result["planning_llm_artifacts"]
        self.assertNotIn("질문 맥락", artifacts["winning_angle"]["summary"])
        self.assertIn("댓글로 레시피 문의하기", artifacts["script_blueprint"]["cta_variants"][0])

    def test_fast_product_promotion_finalize_extracts_short_product_name_from_core_subject_summary(self):
        state = {
            "category": "PRODUCT_PROMOTION",
            "planning_mode": "finalize",
            "canonical_slot_state": {
                "missing_slots": [],
                "filled_slots": {
                    "core_subject": (
                        "상품명: 불닭볶음면 / 핵심 기능: 매운 볶음면 / 차별점: 냉면육수 조합 "
                        "/ target_customer: 매번 같은 메뉴가 지겨운 사람"
                    ),
                    "hook_point": "불닭, 계란, 냉면육수 조합",
                    "story_direction": "결과 먼저 보여주기",
                    "core_message": "시원하고 자극적인 여름 레시피",
                    "target_reaction": "댓글로 따라 해보고 싶다는 반응",
                    "cta_goal": "댓글로 레시피 문의하기",
                    "proof_source": "완성 비주얼과 실제 먹는 반응",
                },
            },
            "product_facts": {"proof_points": ["완성 비주얼과 실제 먹는 반응"]},
            "planning_llm_context": {
                "benchmark_summary": {
                    "hook_summary": "초반에 결과를 먼저 보여주는 구조",
                    "structure_summary": "문제 제기 후 근거와 해결을 빠르게 보여줍니다.",
                    "cta_summary": "마지막에 댓글 행동을 유도합니다.",
                }
            },
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        artifacts = result["planning_llm_artifacts"]
        rendered = str(artifacts["winning_angle"]) + str(artifacts["storyboard_rewrite_plan"])
        self.assertIn("불닭볶음면", artifacts["winning_angle"]["title"])
        self.assertNotIn("target_customer", rendered)
        self.assertNotIn("핵심 기능:", rendered)
        self.assertNotIn("차별점:", rendered)
        self.assertIn("불닭볶음면", artifacts["storyboard_rewrite_plan"][0]["must_show"])

    def test_product_promotion_finalize_uses_fast_path_even_when_nonblocking_slot_is_weak(self):
        async def fail_generate_json(prompt_name, prompt, schema, route):
            raise AssertionError(f"heavy LLM stage should not run: {prompt_name}")

        state = {
            "category": "PRODUCT_PROMOTION",
            "planning_mode": "finalize",
            "canonical_slot_state": {
                "missing_slots": ["target_audience"],
                "filled_slots": {
                    "core_subject": "식칼",
                    "hook_point": "무뎌진 칼날",
                    "story_direction": "결과 먼저 보여주기",
                    "core_message": "체감되는 절삭력",
                    "target_reaction": "구매 욕구",
                    "cta_goal": "런칭 특가 구매",
                },
            },
            "product_facts": {
                "product_name": "에리카 장미식칼",
                "proof_points": ["과일 썰기"],
            },
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True), \
             patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fail_generate_json):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        artifacts = result["planning_llm_artifacts"]
        self.assertTrue(artifacts["planning_trace"]["fast_finalize"])
        self.assertEqual([beat["beat_id"] for beat in artifacts["storyboard_rewrite_plan"]], [
            "scene_1_hook",
            "scene_2_problem",
            "scene_3_proof",
            "scene_4_cta",
        ])
        self.assertIn("런칭 특가 구매", artifacts["script_blueprint"]["cta_variants"][0])

    def test_non_product_heavy_chain_is_opt_in(self):
        async def fail_generate_json(prompt_name, prompt, schema, route):
            raise AssertionError(f"heavy LLM stage should not run by default: {prompt_name}")

        state = {
            "category": "INFORMATION",
            "planning_mode": "finalize",
            "canonical_slot_state": {"missing_slots": [], "filled_slots": {}},
        }

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True), \
             patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fail_generate_json):
            result = asyncio.run(maybe_run_llm_planning_pipeline(state))

        self.assertEqual(result, {})

    def test_maybe_run_llm_planning_pipeline_logs_failed_stage(self):
        async def fake_generate_json(prompt_name, prompt, schema, route):
            if prompt_name == "planning_blueprint_prompt":
                raise ValueError("invalid json from blueprint")
            if prompt_name == "planning_reference_forensics_prompt":
                return {"reference_dimension_cards": []}
            if prompt_name == "planning_selection_policy_prompt":
                return {
                    "priority_dimensions": [],
                    "transfer_principle": "",
                    "note_interpretation": "",
                    "borrow_rules": [],
                    "adapt_rules": [],
                    "avoid_rules": [],
                    "originality_rule": "",
                }
            if prompt_name == "planning_angle_explorer_prompt":
                return {"candidate_angles": []}
            if prompt_name == "planning_angle_judge_prompt":
                return {
                    "winning_angle": {},
                    "angle_scorecard": [],
                    "brief_review": {
                        "confirmed_summary": "",
                        "proposed_summary": "",
                        "pending_summary": "",
                        "final_angle": "",
                        "hook_line": "",
                        "tone_direction": "",
                        "audience_frame": "",
                        "core_promise": "",
                        "shot_focus": "",
                        "differentiation_note": "",
                        "must_keep_signals": [],
                        "risk_checks": [],
                    },
                }
            raise AssertionError(f"Unexpected prompt: {prompt_name}")

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True), \
             patch.object(planning_llm_engine.settings, "planning_llm_heavy_chain_enabled", True), \
             patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fake_generate_json), \
             patch("src.platform.planning.planning_llm_engine.logger.warning") as warning_mock:
            with self.assertRaises(ValueError):
                asyncio.run(maybe_run_llm_planning_pipeline({}))

        warning_message = warning_mock.call_args[0][0]
        self.assertIn("stage=blueprint_builder", warning_message)
        self.assertIn("ValueError", warning_message)

    def test_maybe_run_llm_planning_pipeline_repairs_failed_critic_result(self):
        quality_critic_call_count = {"count": 0}
        repair_call_count = {"count": 0}

        async def fake_generate_json(prompt_name, prompt, schema, route):
            if prompt_name == "planning_reference_forensics_prompt":
                return {
                    "reference_dimension_cards": [
                        {
                            "dimension_id": "hook_idea",
                            "label": "훅 아이디어",
                            "action": "adapt",
                            "priority": 1,
                            "rationale": "문제를 먼저 찌르는 훅이 가장 적합하다.",
                            "evidence": ["문제 제기형 훅"],
                            "application_rule": "문제 장면 후 바로 해결 장면으로 전환한다.",
                            "copy_risk": "문구는 반드시 새로 작성한다.",
                        },
                        {
                            "dimension_id": "proof",
                            "label": "증거 배치",
                            "action": "keep",
                            "priority": 2,
                            "rationale": "proof가 전환과 신뢰를 만든다.",
                            "evidence": ["초경량 설계"],
                            "application_rule": "중반 beat에서 proof를 직접 보여준다.",
                            "copy_risk": "증거 장면의 순서는 바꿔도 된다.",
                        },
                    ]
                }
            if prompt_name == "planning_selection_policy_prompt":
                return {
                    "priority_dimensions": ["hook_idea", "proof"],
                    "preferred_dimensions": ["hook_idea", "proof"],
                    "avoided_dimensions": ["subtitle_style"],
                    "dimension_priorities": {"hook_idea": 1, "proof": 2},
                    "dimension_strengths": {"hook_idea": "high", "proof": "high"},
                    "selection_rationale_cards": [
                        {
                            "dimension_id": "hook_idea",
                            "intent": "prefer",
                            "priority": 1,
                            "strength": "high",
                            "reason": "첫 문제 훅을 가장 강하게 참고한다.",
                        }
                    ],
                    "transfer_principle": "문제-해결-증거를 빠르게 잇는다.",
                    "note_interpretation": "proof를 강하게 참고하되 자막은 새로 쓴다.",
                    "borrow_rules": ["문제 장면 뒤 바로 해결 장면으로 전환"],
                    "adapt_rules": ["자막과 카피는 새로 작성"],
                    "avoid_rules": ["레퍼런스 문장 직접 차용 금지"],
                    "originality_rule": "작동 원리만 차용하고 표현은 모두 새로 쓴다.",
                }
            if prompt_name == "planning_angle_explorer_prompt":
                if "problem_first" in prompt:
                    return {
                        "candidate_angles": [
                            {
                                "angle_id": "angle_problem",
                                "title": "문제 공감 직격형",
                                "summary": "문제를 먼저 찌르고 바로 해결로 간다.",
                                "why_it_fits": ["타겟 공감이 빠르다"],
                                "tradeoffs": ["감성 톤은 약해질 수 있다"],
                                "recommended": False,
                            }
                        ]
                    }
                if "proof_first" in prompt:
                    return {
                        "candidate_angles": [
                            {
                                "angle_id": "angle_proof",
                                "title": "증거 선행 설득형",
                                "summary": "proof를 먼저 보여주고 문제를 역으로 정리한다.",
                                "why_it_fits": ["proof 반영이 강하다"],
                                "tradeoffs": ["초반 감정 공감은 줄 수 있다"],
                                "recommended": True,
                            }
                        ]
                    }
                if "cta_first" in prompt:
                    return {
                        "candidate_angles": [
                            {
                                "angle_id": "angle_cta",
                                "title": "행동 유도 선명형",
                                "summary": "행동 유도를 초반부터 암시한다.",
                                "why_it_fits": ["전환 목적이 분명하다"],
                                "tradeoffs": ["광고감이 세질 수 있다"],
                                "recommended": False,
                            }
                        ]
                    }
                return {
                    "candidate_angles": [
                        {
                            "angle_id": "angle_proof_dup",
                            "title": "증거 선행 설득형",
                            "summary": "proof를 먼저 보여주고 문제를 역으로 정리한다.",
                            "why_it_fits": ["proof 반영이 강하다"],
                            "tradeoffs": ["초반 감정 공감은 줄 수 있다"],
                            "recommended": False,
                        }
                    ]
                }
            if prompt_name == "planning_angle_judge_prompt":
                return {
                    "winning_angle": {
                        "angle_id": "angle_proof",
                        "title": "증거 선행 설득형",
                        "overall": 0.9,
                        "score_breakdown": {
                            "selection_fidelity": 0.92,
                            "product_fit": 0.9,
                        },
                        "selected_dimensions": ["hook_idea", "proof"],
                        "summary": "proof를 앞세워 신뢰와 전환을 동시에 노린다.",
                    },
                    "angle_scorecard": [
                        {
                            "angle_id": "angle_problem",
                            "title": "문제 공감 직격형",
                            "scores": {"selection_fidelity": 0.88},
                            "overall": 0.84,
                            "recommended": False,
                            "verdict": "공감은 강하지만 proof 연계가 약하다.",
                        },
                        {
                            "angle_id": "angle_proof",
                            "title": "증거 선행 설득형",
                            "scores": {"selection_fidelity": 0.92},
                            "overall": 0.9,
                            "recommended": True,
                            "verdict": "proof와 CTA를 가장 잘 살린다.",
                        },
                    ],
                    "brief_review": {
                        "confirmed_summary": "핵심 문제와 proof를 잡았다.",
                        "proposed_summary": "proof 선행형이 가장 강하다.",
                        "pending_summary": "",
                        "final_angle": "증거 선행 설득형",
                        "hook_line": "무거운 청소기, 아직도 참고 쓰시나요?",
                        "tone_direction": "생활 밀착형, 빠른 템포",
                        "audience_frame": "1인가구",
                        "core_promise": "가볍게 꺼내 바로 쓰는 경험",
                        "shot_focus": "손과 제품 데모 중심",
                        "differentiation_note": "문장과 장면은 새로 쓴다.",
                        "must_keep_signals": ["빠른 템포"],
                        "risk_checks": ["카피 문구 금지"],
                    },
                }
            if prompt_name == "planning_blueprint_prompt":
                return {
                    "evidence_pack": [
                        {
                            "evidence_id": "proof-1",
                            "source": "product_fact_sheet",
                            "insight": "초경량 설계",
                            "usage_rule": "중반 proof beat에서 보여준다.",
                        }
                    ],
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "beat_1_hook",
                            "beat_goal": "문제를 찌른다",
                            "visual_intent": "무거운 청소기를 드는 순간",
                            "spoken_intent": "무거운 청소기, 아직도 참고 쓰시나요?",
                            "subtitle_intent": "꺼내기도 버거운 청소기",
                            "proof_insertion": "",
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
                        "hook_line_candidates": ["무거운 청소기, 아직도 참고 쓰시나요?"],
                        "beat_script_outline": [
                            {
                                "beat_id": "beat_1_hook",
                                "spoken_intent": "무거운 청소기, 아직도 참고 쓰시나요?",
                                "subtitle_intent": "꺼내기도 버거운 청소기",
                            }
                        ],
                        "cta_variants": ["상세페이지에서 바로 확인하기"],
                    },
                }
            if prompt_name == "planning_quality_critic_prompt":
                quality_critic_call_count["count"] += 1
                if quality_critic_call_count["count"] == 1:
                    return {
                        "quality_scores": {
                            "selection_fidelity": 0.82,
                            "evidence_coverage": 0.84,
                            "persuasion_potential": 0.87,
                            "production_feasibility": 0.9,
                            "originality": 0.9,
                            "script_readiness": 0.8,
                            "hook_strength": 0.82,
                            "proof_clarity": 0.84,
                            "cta_force": 0.8,
                            "brand_voice_fit": 0.83,
                            "overall": 0.842,
                        },
                        "approval_blockers": [
                            "레퍼런스 차원이 각 beat에 충분히 연결되지 않았습니다.",
                            "script readiness가 아직 부족합니다.",
                            "첫 훅의 압축도가 아직 약합니다.",
                            "proof 장면의 직접성이 부족합니다.",
                        ],
                        "execution_must_haves": [
                            "첫 장면은 문제를 1문장으로 찌른다.",
                            "proof는 문제 직후 한 컷 안에 들어온다.",
                            "CTA는 마지막 컷에서 행동 동사를 남긴다.",
                        ],
                        "risk_watchouts": ["generic 표현 재유입 주의"],
                        "proposed_summary": "reference selection 반영과 script 전개를 보강해야 합니다.",
                    }
                return {
                    "quality_scores": {
                        "selection_fidelity": 0.94,
                        "evidence_coverage": 0.91,
                        "persuasion_potential": 0.92,
                        "production_feasibility": 0.91,
                        "originality": 0.93,
                        "script_readiness": 0.92,
                        "hook_strength": 0.94,
                        "proof_clarity": 0.93,
                        "cta_force": 0.9,
                        "brand_voice_fit": 0.89,
                        "overall": 0.919,
                    },
                    "approval_blockers": [],
                    "execution_must_haves": [
                        "첫 장면은 문제를 1문장으로 찌른다.",
                        "proof는 문제 직후 한 컷 안에 들어온다.",
                        "CTA는 마지막 컷에서 행동 동사를 남긴다.",
                    ],
                    "risk_watchouts": ["generic 표현 재유입 주의"],
                    "proposed_summary": "현재 blueprint는 repair 이후 production-ready에 가깝습니다.",
                }
            if prompt_name == "planning_repair_prompt":
                repair_call_count["count"] += 1
                return {
                    "revised_brief_review": {
                        "confirmed_summary": "문제와 proof 연결을 강화했다.",
                        "proposed_summary": "proof를 첫 구조부터 더 직접적으로 연결했다.",
                        "pending_summary": "",
                        "final_angle": "증거 선행 설득형",
                        "hook_line": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                        "tone_direction": "생활 밀착형, 빠른 템포",
                        "audience_frame": "1인가구",
                        "core_promise": "가볍게 꺼내 바로 쓰는 경험",
                        "shot_focus": "문제 직후 바로 proof를 보여주는 데모 중심",
                        "differentiation_note": "레퍼런스 구조만 차용하고 문구는 전부 새로 쓴다.",
                        "must_keep_signals": ["빠른 템포", "문제-증거 연결"],
                        "risk_checks": ["카피 문구 금지", "proof 과장 금지"],
                    },
                    "evidence_pack": [
                        {
                            "evidence_id": "proof-1",
                            "source": "product_fact_sheet",
                            "insight": "초경량 설계",
                            "usage_rule": "hook 직후 proof beat에 바로 연결한다.",
                        }
                    ],
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "beat_1_hook",
                            "beat_goal": "문제를 찌른다",
                            "visual_intent": "무거운 청소기를 들다 멈칫하는 순간",
                            "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                            "subtitle_intent": "꺼내기부터 버겁다",
                            "proof_insertion": "",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["hook_idea", "proof"],
                        },
                        {
                            "beat_id": "beat_2_proof",
                            "beat_goal": "proof를 바로 보여준다",
                            "visual_intent": "가볍게 들어 올리는 데모",
                            "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                            "subtitle_intent": "초경량 설계",
                            "proof_insertion": "초경량 설계",
                            "transition_rule": "hard_cut",
                            "reference_dimensions": ["proof"],
                        },
                    ],
                    "filming_guide_blueprint": {
                        "camera_energy": "fast",
                        "subtitle_system": "keyword_punch",
                        "face_exposure": "제품/손 위주",
                        "must_capture_shots": ["문제를 찌르는 첫 장면", "가볍게 들어 올리는 proof 샷"],
                        "editing_rules": ["문제 직후 즉시 proof 샷으로 전환"],
                    },
                    "script_blueprint": {
                        "hook_line_candidates": ["무거운 청소기, 꺼내기부터 지치지 않나요?"],
                        "beat_script_outline": [
                            {
                                "beat_id": "beat_1_hook",
                                "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                "subtitle_intent": "꺼내기부터 버겁다",
                            },
                            {
                                "beat_id": "beat_2_proof",
                                "spoken_intent": "초경량 설계라 바로 꺼내 쓰기 편합니다.",
                                "subtitle_intent": "초경량 설계",
                            },
                        ],
                        "cta_variants": ["상세페이지에서 지금 바로 확인하기"],
                    },
                    "repair_summary": "selection fidelity와 script readiness를 보강했다.",
                }
            if prompt_name == "planning_execution_polish_prompt":
                return {
                    "filming_guide_blueprint_additions": {
                        "visual_motif": "문제 순간의 멈칫함과 proof 순간의 가벼움 대비",
                        "transition_motif": "hook 뒤 즉시 proof로 박아 넣는 하드컷",
                        "retention_devices": [
                            "첫 1초 안에 타깃 불편을 찌르는 자막",
                            "문제 직후 바로 들어오는 proof 데모",
                            "마지막 2초 CTA 고정",
                        ],
                        "performance_notes": [
                            "과장보다 생활 밀착형 직설 화법 유지",
                            "proof 장면에서는 체감 표현보다 실제 근거를 먼저 말하기",
                        ],
                        "scene_emphasis": {
                            "hook": "불편을 자기 일처럼 느끼게 만드는 첫 문장",
                            "proof": "왜 믿어야 하는지가 한 컷에 보이게 하기",
                            "cta": "행동 문장을 마지막에 크게 남기기",
                        },
                        "execution_guardrails": [
                            "레퍼런스 자막 문장을 직접 옮기지 않는다",
                            "hook은 길게 설명하지 말고 문제만 찌른다",
                            "proof는 데모와 자막이 같은 사실을 가리키게 맞춘다",
                        ],
                    },
                    "script_blueprint_additions": {
                        "message_ladder": {
                            "hook": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                            "problem": "자주 쓰고 싶어도 무거우면 손이 잘 안 갑니다.",
                            "proof": "초경량 설계라 바로 꺼내 써도 부담이 적습니다.",
                            "cta": "상세페이지에서 지금 바로 확인해 보세요.",
                        },
                        "subtitle_keywords": ["무거움", "초경량", "바로 사용", "지금 확인"],
                        "proof_bridge_lines": ["문제 직후 바로 proof를 보여줘 광고감보다 신뢰를 먼저 만든다."],
                        "cta_close_variants": ["상세페이지에서 지금 바로 확인해 보세요."],
                        "tone_anchors": ["생활 밀착형", "직설적", "빠른 템포"],
                        "forbidden_generic_lines": ["좋아요", "한 번 써보세요"],
                    },
                    "polish_summary": "execution metadata를 보강해 hook, proof, CTA가 더 직접적으로 연결되도록 sharpen했습니다.",
                }
            if prompt_name == "planning_clarifying_question_prompt":
                return {
                    "questions": [
                        {
                            "question_id": "q_hook_point",
                            "slot_key": "hook_point",
                            "title": "초반 훅",
                            "question": "첫 2초에 어떤 불편을 가장 먼저 찌를까요?",
                            "reference_insight": "레퍼런스는 초반에 문제를 먼저 고정해 이탈을 줄입니다.",
                            "reason_why_asked": "이 답변은 첫 장면 자막과 내레이션 방향을 정합니다.",
                            "question_type": "single_select_with_custom",
                            "options": [
                                {"option_id": "hook_point:1", "label": "꺼내기 귀찮음", "value": "꺼내기 귀찮음"},
                                {"option_id": "hook_point:2", "label": "무거움", "value": "무거움"},
                                {"option_id": "hook_point:3", "label": "보관 불편", "value": "보관 불편"},
                            ],
                            "allow_custom": True,
                            "custom_placeholder": "직접 겪은 불편을 적어주세요.",
                            "required": True,
                            "priority": 1,
                        }
                    ]
                }
            raise AssertionError(f"unexpected prompt name: {prompt_name}")

        with patch("src.platform.planning.planning_llm_engine.is_planning_llm_available", return_value=True), \
             patch.object(planning_llm_engine.settings, "planning_llm_heavy_chain_enabled", True), \
             patch.object(planning_llm_engine.settings, "planning_llm_repair_max", 1):
            with patch("src.platform.planning.planning_llm_stage_runner.PlanningLlmStageRunner._generate_json", side_effect=fake_generate_json):
                result = asyncio.run(
                    maybe_run_llm_planning_pipeline(
                        {
                            "product_facts": {
                                "product_name": "테스트 청소기",
                                "problem_statement": "무거워서 자주 꺼내기 어렵다",
                                "proof_points": ["초경량 설계"],
                                "cta_goal": "상세페이지 클릭 유도",
                            },
                            "creative_brief": {
                                "target_audience": "1인가구",
                                "core_message": "가볍게 꺼내 바로 쓰는 경험",
                                "cta_intent": "상세페이지 클릭 유도",
                            },
                            "reference_selection": {
                                "selected_dimensions": ["hook_idea", "proof"],
                                "selection_notes": "proof를 강하게 참고하되 문구는 새로 쓰기",
                            },
                            "benchmark_dna": {
                                "hook_model": "problem_first",
                            },
                            "analysis_evidence_summary": {
                                "headline": "문제 제기 후 빠른 해결",
                            },
                            "open_decisions": [
                                {
                                    "slot": "hook_point",
                                    "question": "초반 훅 방향을 정해야 합니다.",
                                    "reason": "첫 2초 이탈을 줄이는 훅이 필요합니다.",
                                }
                            ],
                            "skeleton_data": {
                                "benchmark_profile": {
                                    "hook_summary": "문제 제기형 훅",
                                },
                                "benchmark_breakdown": {
                                    "scenes": [
                                        {"scene_role": "hook"},
                                        {"scene_role": "proof"},
                                    ]
                                },
                            },
                        }
                    )
                )

        self.assertEqual(repair_call_count["count"], 1)
        self.assertEqual(quality_critic_call_count["count"], 2)
        self.assertAlmostEqual(result["planning_llm_artifacts"]["quality_scores"]["overall"], 0.919, places=3)
        self.assertEqual(result["creative_brief_review"]["hook_line"], "무거운 청소기, 꺼내기부터 지치지 않나요?")
        self.assertEqual(len(result["candidate_angles"]), 2)
        self.assertEqual(result["planning_llm_artifacts"]["approval_blockers"], [])
        self.assertIn("planning_trace", result["planning_llm_artifacts"])
        self.assertEqual(
            result["planning_llm_artifacts"]["planning_trace"]["critic_arbitration"]["execution_must_haves"][0],
            "첫 장면은 문제를 1문장으로 찌른다.",
        )
        self.assertEqual(
            result["planning_llm_artifacts"]["filming_guide_blueprint"]["visual_motif"],
            "문제 순간의 멈칫함과 proof 순간의 가벼움 대비",
        )
        self.assertEqual(
            result["planning_llm_artifacts"]["script_blueprint"]["message_ladder"]["proof"],
            "초경량 설계라 바로 꺼내 써도 부담이 적습니다.",
        )
        self.assertEqual(
            result["planning_llm_artifacts"]["storyboard_rewrite_plan"][0]["reference_dimensions"],
            ["hook_idea", "proof"],
        )
        self.assertEqual(result["clarifying_question_overrides"][0]["slot_key"], "hook_point")
        self.assertEqual(result["clarifying_question_overrides"][0]["options"][0]["value"], "꺼내기 귀찮음")


if __name__ == "__main__":
    unittest.main()
