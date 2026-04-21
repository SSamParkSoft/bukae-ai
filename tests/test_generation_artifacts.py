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
                    "forbidden_moves": [],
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

        self.assertTrue(markdown.startswith("| 타임라인 |"))
        self.assertEqual(payload["scene_count"], 2)
        self.assertEqual(payload["hook_line"], "꺼내기부터 버겁지 않나요?")
        self.assertEqual(payload["cta_line"], "지금 바로 확인하세요.")
        self.assertEqual(payload["beats"][0]["scene_role"], "hook")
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
        self.assertIn("proof_scene_missing", report["failed_checks"])
        self.assertEqual(report["coverage"]["required_cut_count"], 2)


if __name__ == "__main__":
    unittest.main()
