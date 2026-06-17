import unittest

from src.platform.planning.planning_state_payload import build_planning_state_payload
from src.platform.planning.planning_runtime_bridge import build_planning_bridge_state


class PlanningRuntimeBridgeTest(unittest.TestCase):
    def test_reference_template_context_reaches_planning_state_and_payload(self):
        reference_template = {
            "displayFramework": {
                "scenes": [
                    {
                        "sceneId": "reference_scene_1",
                        "sceneNumber": 1,
                        "spokenTranscript": "[핵심 소재]를 보여준다",
                        "slotIds": ["slot-1"],
                    }
                ]
            },
            "slots": [
                {
                    "slotId": "slot-1",
                    "label": "핵심 소재",
                    "prompt": "새 소재",
                    "originalText": "원본 소재",
                    "required": True,
                }
            ],
            "sourceMappings": [],
            "replacementDirectives": [
                {
                    "slotId": "slot-1",
                    "label": "핵심 소재",
                    "originalText": "원본 소재",
                    "replacementText": "사용자 소재",
                    "source": "ai",
                    "applyTo": ["script", "visualGuide", "directorComment"],
                }
            ],
            "sceneAdaptationDrafts": [
                {
                    "sceneNumber": 1,
                    "sceneRole": "hook",
                    "scenePoint": "핵심 소재를 바로 보여주는 도입",
                    "referenceScript": "원본 소재를 보여준다",
                    "editableScript": "사용자 소재를 보여준다",
                    "adaptationNote": {"referenceSpecifics": ["원본 소재"]},
                }
            ],
            "adaptedScenes": [
                {
                    "sceneNumber": 1,
                    "finalScript": "사용자 소재를 보여준다",
                }
            ],
            "generationContext": {"sceneOutline": [{"sceneId": "reference_scene_1"}]},
        }
        context = {
            "projectId": "project-template",
            "planningSessionId": "planning-template",
            "category": "PRODUCT_PROMOTION",
            "selectedCreationMode": "reference_template",
            "referenceTemplatePreparationId": "prep-1",
            "referenceTemplatePreparation": reference_template,
            "referenceTemplatePayload": {"slotValues": {"slot-1": "사용자 소재"}},
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "20대 직장인",
                "one_line_intro": "가볍게 꺼내 쓰는 경험",
                "core_problem": "무거워서 자주 못 꺼냄",
                "proof_points": ["초경량 설계"],
                "cta_goal": "상세페이지 클릭",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 20,
                "upload_platforms": ["YOUTUBE"],
            },
            "messages": [],
        }

        state = build_planning_bridge_state(context, planning_mode="draft", force_ready=False)
        payload = build_planning_state_payload(state)["planning_input_payload"]

        self.assertEqual(state["reference_template"]["referenceTemplatePreparationId"], "prep-1")
        self.assertEqual(state["reference_template"]["slots"][0]["value"], "사용자 소재")
        self.assertEqual(
            state["planning_llm_context"]["reference_template"]["slots"][0]["value"],
            "사용자 소재",
        )
        self.assertEqual(payload["reference_template"]["slots"][0]["value"], "사용자 소재")
        self.assertEqual(
            payload["reference_template"]["replacementDirectives"][0]["replacementText"],
            "사용자 소재",
        )
        self.assertEqual(
            payload["reference_template"]["sceneAdaptationDrafts"][0]["editableScript"],
            "사용자 소재를 보여준다",
        )
        self.assertEqual(
            payload["reference_template"]["adaptedScenes"][0]["finalScript"],
            "사용자 소재를 보여준다",
        )
        self.assertNotIn("analysisRawPayload", payload["reference_template"]["generationContext"])

    def test_build_bridge_state_carries_fixed_inputs_and_shoot_environment_gap(self):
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
        self.assertNotIn("shoot_planned", state["filled_slots"])
        self.assertIn("upload_platforms", state["canonical_slot_state"]["supporting_slots"])
        self.assertEqual(state["open_decisions"][0]["slot"], "story_direction")
        self.assertEqual(
            state["canonical_slot_state"]["priority_slots"][:3],
            ["story_direction", "target_reaction", "shoot_environment"],
        )
        self.assertIn("shoot_environment", [item["slot"] for item in state["open_decisions"]])
        self.assertIn("canonical_slot_state", state)
        self.assertIn("core_subject", state["canonical_slot_state"]["required_slots"])
        self.assertEqual(state["filled_slots"]["core_subject"], "테스트 상품")
        self.assertIn("story_direction", state["canonical_slot_state"]["missing_slots"])

    def test_structure_transfer_adds_silent_gap_strategy_open_decision(self):
        context = {
            "projectId": "project-gap",
            "planningSessionId": "planning-gap",
            "category": "PRODUCT_PROMOTION",
            "reference_usage_mode": "structure_transfer",
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "20대 자취생",
                "one_line_intro": "가볍게 꺼내 쓰는 경험",
                "core_problem": "청소기가 무거워 자주 못 꺼냄",
                "core_benefits": ["초경량 설계"],
                "proof_points": ["초경량 설계"],
                "cta_goal": "상세페이지 클릭",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 30,
                "upload_platforms": ["YOUTUBE"],
                "shoot_environment": "거실",
            },
            "latestBrief": {
                "project_brief": {
                    "story_direction": "문제 후 해결",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "target_reaction": "신뢰",
                    "cta_direction": "상세페이지 클릭",
                    "hook_direction": "무거워 못 꺼내는 순간",
                }
            },
            "analysisRawPayload": {
                "benchmark_scene_transcripts": {
                    "scenes": [
                        {"sceneNumber": 1, "startSec": 0, "endSec": 2, "role": "hook"},
                        {"sceneNumber": 2, "startSec": 3.6, "endSec": 5, "role": "proof"},
                    ]
                }
            },
            "messages": [],
        }

        state = build_planning_bridge_state(context, planning_mode="draft", force_ready=False)

        self.assertEqual(state["canonical_slot_state"]["reference_usage_mode"], "structure_transfer")
        self.assertIn("silent_gap_strategy", state["canonical_slot_state"]["priority_slots"])
        self.assertIn("silent_gap_strategy", [item["slot"] for item in state["open_decisions"]])
        self.assertEqual(state["planning_llm_context"]["token_budget_report"]["reference_transfer_silent_gap_count"], 1)

    def test_build_bridge_state_prioritizes_hook_first_for_self_narrative(self):
        context = {
            "projectId": "project-3",
            "planningSessionId": "planning-3",
            "category": "SELF_NARRATIVE",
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

    def test_build_bridge_state_applies_pt1_slot_answer_payload(self):
        context = {
            "projectId": "project-4",
            "planningSessionId": "planning-4",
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
                    "story_direction": "데모 중심",
                    "core_message": "가볍게 꺼내 바로 쓰는 경험",
                    "target_reaction": "신뢰",
                    "cta_direction": "상세페이지 클릭",
                }
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "slot_answer",
                    "content": "후킹 방향: 문제 제기형",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "question_id": "q_hook_point",
                        "slot_key": "hook_point",
                        "selected_option_label": "문제 제기형",
                        "selected_option_value": "문제 제기형",
                    },
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertEqual(state["canonical_slot_state"]["filled_slots"]["benchmark_transfer_intent"], "문제 제기형")
        self.assertNotIn("benchmark_transfer_intent", state["canonical_slot_state"]["missing_slots"])

    def test_build_bridge_state_maps_reference_axis_payloads(self):
        context = {
            "projectId": "project-axis-payload",
            "planningSessionId": "planning-axis-payload",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 상품",
                "target_customer": "20대 직장인",
                "one_line_intro": "가볍게 꺼내 바로 쓰는 경험",
                "proof_points": ["초경량 설계"],
                "cta_goal": "상세페이지 클릭",
                "face_exposure_plan": "face_off",
                "target_duration_sec": 20,
                "upload_platforms": ["YOUTUBE"],
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "slot_answer",
                    "content": "좁은 집에서 무거운 청소기를 꺼내기 번거로운 문제",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "reference_hook_application",
                        "question_axis": "hook",
                        "custom_value": "좁은 집에서 무거운 청소기를 꺼내기 번거로운 문제",
                    },
                },
                {
                    "role": "user",
                    "message_type": "slot_answer",
                    "content": "전후 비교 구조를 상품 데모로 바꾼다",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "slot_key": "story",
                        "selected_option_value": "전후 비교 구조를 상품 데모로 바꾼다",
                    },
                },
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertEqual(
            state["canonical_slot_state"]["filled_slots"]["viewer_problem"],
            "좁은 집에서 무거운 청소기를 꺼내기 번거로운 문제",
        )
        self.assertEqual(
            state["canonical_slot_state"]["filled_slots"]["benchmark_transfer_intent"],
            "전후 비교 구조를 상품 데모로 바꾼다",
        )

    def test_llm_clarifying_question_override_replaces_fallback_question(self):
        context = {
            "projectId": "project-5",
            "planningSessionId": "planning-5",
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
            "messages": [],
            "latestBrief": {"project_brief": {"story_direction": "문제 제기 후 해결"}},
        }
        state = build_planning_bridge_state(context, planning_mode="draft", force_ready=False)
        state["clarifying_question_overrides"] = [
            {
                "question_id": "q_target_reaction",
                "slot_key": "target_reaction",
                "title": "시청자 반응 선택",
                "question": "이 영상을 본 사람이 가장 먼저 어떤 반응을 하길 원하나요?",
                "reference_insight": "레퍼런스는 초반에 문제를 먼저 고정해 이탈을 줄입니다.",
                "reason_why_asked": "이 답변은 훅 강도와 CTA 톤을 정합니다.",
                "options": [
                    {"option_id": "target_reaction:1", "label": "바로 사고 싶음", "value": "바로 사고 싶음"},
                    {"option_id": "target_reaction:2", "label": "내 얘기 같음", "value": "내 얘기 같음"},
                ],
                "allow_custom": True,
                "required": True,
                "priority": 1,
            }
        ]

        output = build_planning_state_payload(state)["planning_output_payload"]
        question = output["clarifying_questions"][0]

        self.assertEqual(question["slot_key"], "target_reaction")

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

        self.assertEqual(state["current_target_slots"], ["shoot_environment"])
        self.assertNotIn("cta_goal", state["canonical_slot_state"]["reopened_slots"])
        self.assertNotIn("cta_goal", state["canonical_slot_state"]["revision_target_canonical_slots"])

    def test_planning_workspace_entered_message_does_not_become_revision_note(self):
        context = {
            "projectId": "project-workspace",
            "planningSessionId": "planning-workspace",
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
            "messages": [
                {
                    "role": "user",
                    "message_type": "planning_workspace_entered",
                    "content": "AI 기획 pt.1 질문 답변을 마치고 pt.2 대화 단계로 진입합니다.",
                    "payload": {"answer_source": "planning_pt1", "answered_count": 3},
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertIsNone(state["revision_focus"]["user_revision_note"])
        self.assertEqual(state["revision_focus"]["combined_note"], "")
        self.assertEqual(state["canonical_slot_state"]["revision_summary"], "")

    def test_planning_workspace_entered_payload_does_not_become_slot_answer(self):
        context = {
            "projectId": "project-planning-workspace-entered",
            "planningSessionId": "planning-planning-workspace-entered",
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
            "messages": [
                {
                    "role": "user",
                    "message_type": "planning_workspace_entered",
                    "content": "AI 기획 pt.1 질문 답변을 마치고 pt.2 대화 단계로 진입합니다.",
                    "payload": {
                        "answer_source": "planning_pt1",
                        "question_id": "q_hook_point",
                        "slot_key": "hook_point",
                        "selected_option_value": "잘못 흡수되면 안 되는 값",
                    },
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertNotEqual(state["filled_slots"].get("hook_point"), "잘못 흡수되면 안 되는 값")
        self.assertNotEqual(state["canonical_slot_state"]["filled_slots"].get("benchmark_transfer_intent"), "잘못 흡수되면 안 되는 값")

    def test_pt2_answer_payload_updates_canonical_slot_memory(self):
        context = {
            "projectId": "project-pt2-answer",
            "planningSessionId": "planning-pt2-answer",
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
            "messages": [
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "거실에서 먼지통 자동 비움 전후 장면과 반려동물 털 흡입 장면을 찍을 수 있어요.",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "proof_source",
                        "question_id": "q_proof_source",
                    },
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        self.assertEqual(
            state["canonical_slot_state"]["filled_slots"]["proof_source"],
            "거실에서 먼지통 자동 비움 전후 장면과 반려동물 털 흡입 장면을 찍을 수 있어요.",
        )
        self.assertEqual(state["filled_slots"]["proof_source"], "거실에서 먼지통 자동 비움 전후 장면과 반려동물 털 흡입 장면을 찍을 수 있어요.")
        self.assertEqual(state["pt2_answer_counts"], {"proof_source": 1})
        self.assertIsNone(state["revision_focus"]["user_revision_note"])

    def test_pt2_short_answer_keeps_question_context_for_llm_readiness(self):
        context = {
            "projectId": "project-pt2-short",
            "planningSessionId": "planning-pt2-short",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 로봇청소기",
                "target_customer": "반려동물 키우는 가구",
                "one_line_intro": "청소를 직접 하지 않아도 되는 경험",
                "core_problem": "청소 직후에도 가루와 먼지가 다시 쌓임",
                "cta_goal": "상세페이지 확인",
                "target_duration_sec": 20,
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "네 가능",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "proof_source",
                        "question_id": "q_proof_source",
                        "question_text": "머리카락이나 과자 부스러기를 흡입하는 전후 비교 영상을 촬영할 수 있을까요?",
                        "raw_answer": "네 가능",
                    },
                }
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        proof_source = state["filled_slots"]["proof_source"]
        self.assertIn("질문 맥락", proof_source)
        self.assertIn("머리카락이나 과자 부스러기", proof_source)
        self.assertIn("사용자 답변: 네 가능", proof_source)

    def test_repeated_pt2_answers_merge_without_overwriting_question_context(self):
        context = {
            "projectId": "project-pt2-merge",
            "planningSessionId": "planning-pt2-merge",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 로봇청소기",
                "target_customer": "반려동물 키우는 가구",
                "one_line_intro": "청소를 직접 하지 않아도 되는 경험",
                "core_problem": "청소 직후에도 가루와 먼지가 다시 쌓임",
                "cta_goal": "상세페이지 확인",
                "target_duration_sec": 20,
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "네 가능",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "proof_source",
                        "question_text": "머리카락이나 과자 부스러기를 흡입하는 전후 비교 영상을 촬영할 수 있을까요?",
                        "raw_answer": "네 가능",
                    },
                },
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "흡입 테스트",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "proof_source",
                        "question_text": "먼지 흡입 테스트나 장애물 회피 장면 중 어떤 상황을 집에서 직접 촬영하실 수 있나요?",
                        "raw_answer": "흡입 테스트",
                    },
                },
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        proof_source = state["filled_slots"]["proof_source"]
        self.assertIn("과자 부스러기", proof_source)
        self.assertIn("먼지 흡입 테스트", proof_source)
        self.assertIn("사용자 답변: 흡입 테스트", proof_source)
        self.assertEqual(state["pt2_answer_counts"], {"proof_source": 2})

    def test_pt2_related_evidence_keeps_cross_slot_context_for_llm_evaluator(self):
        context = {
            "projectId": "project-pt2-evidence",
            "planningSessionId": "planning-pt2-evidence",
            "category": "PRODUCT_PROMOTION",
            "productFactSheet": {
                "product_name": "테스트 로봇청소기",
                "target_customer": "반려동물 키우는 가구",
                "cta_goal": "상세페이지 확인",
                "target_duration_sec": 20,
            },
            "messages": [
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "소파아래의 먼지들로 하자",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "proof_source",
                        "question_text": "로봇청소기의 성능을 시각적으로 가장 잘 보여줄 수 있는 구체적인 상황은 무엇인가요?",
                        "raw_answer": "소파아래의 먼지들로 하자",
                    },
                },
                {
                    "role": "user",
                    "message_type": "free_text",
                    "content": "손도 잘 안닿는 곳이니까 아주 편하지",
                    "payload": {
                        "event_type": "pt2_answer",
                        "answer_source": "planning_pt2",
                        "slot_key": "main_benefit",
                        "question_text": "소파 아래 먼지를 청소할 때 기존 청소 방식에서 겪던 가장 큰 불편함은 무엇인가요?",
                        "raw_answer": "손도 잘 안닿는 곳이니까 아주 편하지",
                    },
                },
            ],
        }

        state = build_planning_bridge_state(context, planning_mode="revise", force_ready=False)

        evidence = state["filled_slots"]["pt2_context_evidence"]
        self.assertEqual(evidence["purpose"], "LLM slot evaluator cross-slot evidence")
        self.assertEqual(len(evidence["answers"]), 2)
        self.assertEqual(evidence["answers"][0]["slot_key"], "proof_source")
        self.assertIn("소파아래의 먼지들", evidence["answers"][0]["raw_answer"])
        self.assertEqual(evidence["answers"][1]["slot_key"], "main_benefit")
        self.assertIn("손도 잘 안닿는 곳", evidence["answers"][1]["raw_answer"])
        self.assertIn("pt2_context_evidence", state["canonical_slot_state"])


if __name__ == "__main__":
    unittest.main()
