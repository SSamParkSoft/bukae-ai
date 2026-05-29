import unittest

from src.platform.generation.generation_artifacts import (
    build_output_audit_report,
    build_script_markdown,
    build_script_payload,
)


class GenerationArtifactsTest(unittest.TestCase):
    def test_build_script_payload_preserves_scene_and_tracks(self):
        filming_guide = {
            "delivery_strategy": {
                "message_ladder": {"hook": "문제 제기"},
                "subtitle_keywords": ["초경량"],
            },
            "scenes": [
                {
                    "scene_number": 1,
                    "beat_id": "beat_1_hook",
                    "scene_role": "hook",
                    "time_range": "00:00~00:04",
                    "duration_sec": 4,
                    "subject": "무거운 청소기",
                    "shot_type": "클로즈업",
                    "camera_action": "빠른 줌인",
                    "narration": "꺼내기부터 버겁지 않나요?",
                    "subtitle_text": "꺼내기부터 버겁다",
                    "transition": "hard_cut",
                    "reference_dimensions": ["hook_idea"],
                    "must_show": ["무거운 청소기"],
                    "must_say": ["버겁지 않나요"],
                    "forbidden_moves": ["레퍼런스에 없는 장면 추가 금지"],
                    "scene_emphasis": "hook",
                },
                {
                    "scene_number": 2,
                    "beat_id": "beat_2_cta",
                    "scene_role": "cta",
                    "time_range": "00:04~00:08",
                    "duration_sec": 4,
                    "subject": "상세페이지 진입",
                    "shot_type": "미디엄",
                    "camera_action": "정지",
                    "narration": "지금 바로 확인하세요.",
                    "subtitle_text": "지금 바로 확인",
                    "transition": "hold",
                    "reference_dimensions": ["cta"],
                    "must_show": ["상세페이지 진입"],
                    "must_say": ["지금 바로 확인"],
                    "forbidden_moves": [],
                    "scene_emphasis": "cta",
                },
            ],
        }

        markdown = build_script_markdown(filming_guide)
        payload = build_script_payload(filming_guide, markdown)

        self.assertTrue(markdown.startswith("# 촬영가이드 & 스크립트"))
        self.assertIn("## Scene 1", markdown)
        self.assertIn("# Shotlist", markdown)
        self.assertIn("| 타임라인 |", markdown)
        self.assertNotIn("금지 연출", markdown)
        self.assertNotIn("레퍼런스에 없는 장면 추가 금지", markdown)
        self.assertEqual(payload["scene_count"], 2)
        self.assertEqual(payload["hook_line"], "꺼내기부터 버겁지 않나요?")
        self.assertEqual(payload["cta_line"], "지금 바로 확인하세요.")
        self.assertEqual(payload["beats"][0]["scene_role"], "hook")
        self.assertEqual(payload["beats"][0]["forbidden_moves"], ["레퍼런스에 없는 장면 추가 금지"])
        self.assertEqual(payload["subtitle_track"][1]["text"], "지금 바로 확인")
        self.assertEqual(payload["message_ladder"]["hook"], "문제 제기")

    def test_build_output_audit_report_flags_missing_proof_when_required(self):
        filming_guide = {
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "subject": "문제 장면",
                    "narration": "문제를 먼저 보여줍니다.",
                    "subtitle_text": "문제 먼저",
                },
                {
                    "scene_number": 2,
                    "scene_role": "cta",
                    "subject": "행동 유도",
                    "narration": "지금 확인하세요.",
                    "subtitle_text": "지금 확인",
                },
            ]
        }
        script_payload = {
            "beats": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "subject": "문제 장면",
                    "narration": "문제를 먼저 보여줍니다.",
                    "subtitle_text": "문제 먼저",
                    "must_show": [],
                    "must_say": [],
                    "forbidden_moves": [],
                    "line_budget_chars": None,
                    "subtitle_budget_chars": None,
                    "proof_insertion": "",
                    "proof_requirement": "",
                },
                {
                    "scene_number": 2,
                    "scene_role": "cta",
                    "subject": "행동 유도",
                    "narration": "지금 확인하세요.",
                    "subtitle_text": "지금 확인",
                    "must_show": [],
                    "must_say": [],
                    "forbidden_moves": [],
                    "line_budget_chars": None,
                    "subtitle_budget_chars": None,
                    "proof_insertion": "",
                    "proof_requirement": "",
                },
            ]
        }

        report = build_output_audit_report(
            filming_guide=filming_guide,
            script_payload=script_payload,
            generation_strategy_context={
                "selection_policy": {"priority_dimensions": ["proof"]},
                "product_facts": {"product_name": "테스트 상품", "proof_points": ["초경량 설계"]},
            },
            validation_context={"total_cuts": 2},
        )

        self.assertIn("hook_scene_present", report["passed_checks"])
        self.assertIn("cta_scene_present", report["passed_checks"])
        self.assertNotIn("proof_scene_missing", report["failed_checks"])
        self.assertEqual(report["coverage"]["required_cut_count"], 2)

    def test_output_audit_does_not_apply_forbidden_phrase_rules(self):
        filming_guide = {"scenes": []}
        script_payload = {
            "beats": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "subject": "문제 장면",
                    "narration": "문제를 먼저 보여줍니다.",
                    "subtitle_text": "문제 먼저",
                    "must_show": ["문제"],
                    "must_say": ["문제"],
                    "forbidden_moves": ["첫 장면에서 긴 설명 금지"],
                    "line_budget_chars": 30,
                    "subtitle_budget_chars": 12,
                    "proof_insertion": "",
                    "proof_requirement": "",
                    "planning_rationale": "레퍼런스의 초반 문제 제기 구조를 반영",
                    "reference_mapping": "초반 후킹 구조",
                    "role_purpose": "초반 이탈 방지",
                },
                {
                    "scene_number": 2,
                    "scene_role": "problem",
                    "subject": "상품 문제",
                    "narration": "문제 제기 후 해결.",
                    "subtitle_text": "문제 해결",
                    "must_show": ["상품"],
                    "must_say": ["문제"],
                    "forbidden_moves": [],
                    "line_budget_chars": 30,
                    "subtitle_budget_chars": 12,
                    "proof_insertion": "",
                    "proof_requirement": "",
                    "planning_rationale": "사용자 문제 맥락 반영",
                    "reference_mapping": "상황 제시 구조",
                    "role_purpose": "문제 제기",
                },
                {
                    "scene_number": 3,
                    "scene_role": "proof",
                    "subject": "초경량 설계",
                    "narration": "근거를 바로 보여줍니다.",
                    "subtitle_text": "초경량 설계",
                    "must_show": ["초경량"],
                    "must_say": ["초경량"],
                    "forbidden_moves": [],
                    "line_budget_chars": 30,
                    "subtitle_budget_chars": 12,
                    "proof_insertion": "초경량 설계",
                    "proof_requirement": "초경량 설계",
                    "planning_rationale": "사용자 근거 반영",
                    "reference_mapping": "근거 제시 구조",
                    "role_purpose": "근거 제시",
                },
                {
                    "scene_number": 4,
                    "scene_role": "cta",
                    "subject": "지금 확인",
                    "narration": "지금 확인하세요.",
                    "subtitle_text": "지금 확인",
                    "must_show": ["확인"],
                    "must_say": ["확인"],
                    "forbidden_moves": ["모호한 행동 유도 금지"],
                    "line_budget_chars": 30,
                    "subtitle_budget_chars": 12,
                    "proof_insertion": "",
                    "proof_requirement": "",
                    "planning_rationale": "CTA 반영",
                    "reference_mapping": "행동 유도 구조",
                    "role_purpose": "행동 유도",
                },
            ]
        }

        report = build_output_audit_report(
            filming_guide=filming_guide,
            script_payload=script_payload,
            generation_strategy_context={
                "selection_policy": {"priority_dimensions": ["proof"]},
                "product_facts": {"product_name": "상품", "proof_points": ["초경량 설계"]},
            },
            validation_context={"total_cuts": 4},
        )

        self.assertNotIn("forbidden_moves", report["failed_checks"])


if __name__ == "__main__":
    unittest.main()
