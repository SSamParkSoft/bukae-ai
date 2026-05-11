import unittest

from src.platform.planning.pt2_detail_gap_engine import build_pt2_detail_gap_state


def _ready_slots(overrides=None):
    slots = {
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
    }
    slots.update(overrides or {})
    return slots


def _choice_card(slot="proof_source"):
    return {
        "slot": slot,
        "slot_key": slot,
        "question_id": f"pt2_q_{slot}",
        "question_axis": "proof",
        "title": "보여줄 증명 장면",
        "question": (
            "이 레퍼런스의 성공 구조는 화면 근거로 주장을 먼저 믿게 만드는 방식입니다. "
            "이걸 테스트 상품에 적용하려면, 어떤 증명 장면이 가장 현실적인가요?"
        ),
        "reference_insight": "레퍼런스는 말보다 화면 근거로 신뢰를 만듭니다.",
        "reference_application": "사용자 상품의 실제 사용 장면으로 변환합니다.",
        "reason_why_asked": "이 답변은 proof 컷과 촬영가이드 필수 장면으로 쓰입니다.",
        "response_type": "single_select_with_custom",
        "options": [
            {"id": "a", "label": "실제 사용 전후", "value": "실제 사용 전후 비교"},
            {"id": "b", "label": "핵심 기능 클로즈업", "value": "핵심 기능 클로즈업"},
            {"id": "c", "label": "사용자 반응", "value": "직접 사용 후 반응"},
        ],
        "allow_custom": True,
        "custom_placeholder": "직접 보여줄 수 있는 증명 장면을 입력하세요",
    }


class Pt2DetailGapEngineTest(unittest.TestCase):
    def test_detail_gap_sufficient_only_when_llm_says_proceed(self):
        state = build_pt2_detail_gap_state(
            canonical_slot_state={
                "missing_slots": ["core_subject"],
                "filled_slots": {
                    "proof_source": "머리카락 흡입 데모",
                    "target_audience": "바쁜 직장인",
                },
            },
            slot_readiness=_ready_slots({
                "core_subject": {"score": 1, "reason": "상품군만 있음"},
            }),
            planning_readiness={
                "can_generate_filming_guide": True,
                "guide_ready": True,
                "finalize_ready": True,
                "next_action": "proceed",
                "blocking_slots": [],
                "weak_slots": ["core_subject"],
            },
            pt2_answer_counts={
                "proof_source": 1,
                "main_benefit": 1,
                "viewer_problem": 1,
                "target_audience": 1,
                "cta_goal": 1,
                "benchmark_transfer_intent": 1,
            },
        )

        self.assertTrue(state["is_sufficient"])
        self.assertEqual(state["remaining_gap_count"], 0)
        self.assertIsNone(state["next_question"])
        self.assertEqual(state["completion_reason"], "llm_next_action_proceed")

    def test_detail_gap_uses_llm_next_question_choice_card(self):
        state = build_pt2_detail_gap_state(
            canonical_slot_state={"missing_slots": [], "filled_slots": {"proof_source": "실제 사용 장면"}},
            slot_readiness=_ready_slots({"proof_source": {"score": 3, "reason": "usable but broad"}}),
            planning_readiness={
                "can_generate_filming_guide": True,
                "guide_ready": True,
                "finalize_ready": False,
                "next_action": "ask_one",
                "blocking_slots": [],
                "weak_slots": ["proof_source"],
                "soft_gaps": ["proof_source"],
                "highest_value_question_slot": "proof_source",
                "next_question": _choice_card("proof_source"),
            },
            pt2_answer_counts={"proof_source": 1},
        )

        self.assertFalse(state["is_sufficient"])
        self.assertEqual(state["next_question"]["slot"], "proof_source")
        self.assertEqual(state["next_question"]["response_type"], "single_select_with_custom")
        self.assertEqual(len(state["next_question"]["options"]), 3)
        self.assertEqual(state["next_action"], "ask_one")

    def test_detail_gap_rejects_missing_next_action(self):
        with self.assertRaisesRegex(ValueError, "next_action"):
            build_pt2_detail_gap_state(
                canonical_slot_state={"missing_slots": [], "filled_slots": {}},
                slot_readiness=_ready_slots(),
                planning_readiness={
                    "can_generate_filming_guide": True,
                    "guide_ready": True,
                    "finalize_ready": True,
                    "blocking_slots": [],
                    "weak_slots": [],
                },
            )

    def test_detail_gap_rejects_proceed_without_finalize_ready(self):
        with self.assertRaisesRegex(ValueError, "finalize_ready"):
            build_pt2_detail_gap_state(
                canonical_slot_state={"missing_slots": [], "filled_slots": {}},
                slot_readiness=_ready_slots(),
                planning_readiness={
                    "can_generate_filming_guide": True,
                    "guide_ready": True,
                    "finalize_ready": False,
                    "next_action": "proceed",
                    "blocking_slots": [],
                    "weak_slots": [],
                },
            )

    def test_detail_gap_rejects_malformed_choice_card(self):
        malformed = {**_choice_card("proof_source"), "options": [{"id": "a", "label": "하나", "value": "하나"}]}
        with self.assertRaisesRegex(ValueError, "3 to 5 options"):
            build_pt2_detail_gap_state(
                canonical_slot_state={"missing_slots": [], "filled_slots": {}},
                slot_readiness=_ready_slots(),
                planning_readiness={
                    "can_generate_filming_guide": True,
                    "guide_ready": True,
                    "finalize_ready": False,
                    "next_action": "ask_one",
                    "blocking_slots": [],
                    "weak_slots": ["proof_source"],
                    "soft_gaps": ["proof_source"],
                    "highest_value_question_slot": "proof_source",
                    "next_question": malformed,
                },
            )


if __name__ == "__main__":
    unittest.main()
