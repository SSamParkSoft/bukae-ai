import json
import unittest

from src.platform.prompt_budgeting import _section_char_budget, budgeted_json_dump, estimate_json_size


class PromptBudgetingTest(unittest.TestCase):
    def test_estimate_json_size_returns_positive_length(self):
        size = estimate_json_size({"hello": "world"})
        self.assertGreater(size, 0)

    def test_budgeted_json_dump_keeps_small_payload_unchanged(self):
        dumped = budgeted_json_dump(
            prompt_name="planning_reference_forensics_prompt",
            section_name="benchmark_dna_dump",
            payload={"hook_model": "problem_first"},
        )
        self.assertEqual(json.loads(dumped), {"hook_model": "problem_first"})

    def test_budgeted_json_dump_shrinks_large_payload(self):
        payload = {
            "items": [
                {
                    "title": f"title-{index}",
                    "summary": "x" * 1200,
                    "details": ["y" * 500 for _ in range(10)],
                }
                for index in range(12)
            ]
        }
        dumped = budgeted_json_dump(
            prompt_name="planning_blueprint_prompt",
            section_name="latest_generation_feedback_dump",
            payload=payload,
        )

        self.assertLessEqual(len(dumped), 900)
        self.assertIsInstance(json.loads(dumped), dict)

    def test_budgeted_json_dump_uses_explicit_quality_critic_budget(self):
        payload = {"summary": "x" * 5000}
        dumped = budgeted_json_dump(
            prompt_name="planning_quality_critic",
            section_name="revision_focus_dump",
            payload=payload,
        )

        self.assertLessEqual(len(dumped), 700)
        self.assertIsInstance(json.loads(dumped), dict)

    def test_budgeted_json_dump_uses_slot_readiness_wildcard_budget(self):
        self.assertEqual(
            _section_char_budget(
                "self_narrative_slot_readiness_evaluator_prompt",
                "context_summary_dump",
            ),
            4200,
        )

        payload = {"context_summary": {"notes": "x" * 20000}, "filled_slots": {"core_subject": "y" * 5000}}
        dumped = budgeted_json_dump(
            prompt_name="self_narrative_slot_readiness_evaluator_prompt",
            section_name="context_summary_dump",
            payload=payload,
        )

        self.assertLessEqual(len(dumped), 4200)
        self.assertIsInstance(json.loads(dumped), dict)

    def test_budgeted_json_dump_preserves_candidate_angle_structure(self):
        payload = [
            {
                "angle_id": f"angle-{index}",
                "title": "문제 공감 직격형" * 20,
                "summary": "요약" * 200,
                "recommended": index == 0,
                "why_it_fits": ["적합 이유" * 50 for _ in range(5)],
                "tradeoffs": ["리스크" * 50 for _ in range(5)],
            }
            for index in range(6)
        ]
        dumped = budgeted_json_dump(
            prompt_name="planning_blueprint_prompt",
            section_name="candidate_angles_dump",
            payload=payload,
        )
        parsed = json.loads(dumped)

        self.assertLessEqual(len(dumped), 2400)
        self.assertIsInstance(parsed, list)
        self.assertTrue(parsed)
        self.assertIn("angle_id", parsed[0])
        self.assertIn("summary", parsed[0])
        self.assertIn("why_it_fits", parsed[0])

    def test_budgeted_json_dump_preserves_blueprint_shape_after_compaction(self):
        payload = {
            "evidence_pack": [
                {
                    "evidence_id": f"e-{index}",
                    "source": "benchmark",
                    "insight": "통찰" * 28,
                    "usage_rule": "활용 규칙" * 24,
                }
                for index in range(10)
            ],
            "storyboard_rewrite_plan": [
                {
                    "beat_id": f"beat-{index}",
                    "beat_goal": "목표" * 18,
                    "visual_intent": "비주얼" * 22,
                    "spoken_intent": "대사" * 22,
                    "subtitle_intent": "자막" * 18,
                    "proof_insertion": "증거" * 18,
                    "transition_rule": "hard_cut",
                    "reference_dimensions": ["hook_idea", "proof", "tone", "demo_style", "extra"],
                    "must_show": ["화면" * 12 for _ in range(6)],
                    "must_say": ["문장" * 12 for _ in range(6)],
                }
                for index in range(6)
            ],
            "filming_guide_blueprint": {
                "camera_energy": "fast",
                "subtitle_system": "키워드" * 22,
                "face_exposure": "핸즈온" * 18,
                "must_capture_shots": ["샷" * 18 for _ in range(8)],
                "editing_rules": ["규칙" * 18 for _ in range(8)],
                "proof_focus": "증거" * 22,
                "reference_dimensions": ["hook_idea", "proof", "tone", "demo_style"],
                "execution_contract": [{"beat_id": f"beat-{index}", "must_show": ["x" * 24 for _ in range(4)]} for index in range(6)],
            },
            "script_blueprint": {
                "hook_line_candidates": ["후크" * 20 for _ in range(6)],
                "beat_script_outline": [{"beat_id": f"beat-{index}", "spoken_intent": "말" * 24} for index in range(6)],
                "cta_variants": ["CTA" * 18 for _ in range(6)],
                "message_ladder": {"top": "상단" * 20, "mid": "중단" * 20, "bottom": "하단" * 20},
                "subtitle_keywords": ["키워드" * 12 for _ in range(10)],
            },
        }
        dumped = budgeted_json_dump(
            prompt_name="planning_quality_critic",
            section_name="blueprint_dump",
            payload=payload,
        )
        parsed = json.loads(dumped)

        self.assertLessEqual(len(dumped), 4200)
        self.assertIn("storyboard_rewrite_plan", parsed)
        self.assertIn("filming_guide_blueprint", parsed)
        self.assertIn("script_blueprint", parsed)

    def test_budgeted_json_dump_preserves_critic_shape_after_compaction(self):
        payload = {
            "quality_scores": {"hook_strength": 0.7, "proof_clarity": 0.6},
            "approval_blockers": ["블로커" * 40 for _ in range(12)],
            "proposed_summary": "요약" * 200,
            "critic_bundle": {
                "selection": {
                    "selection_fidelity": 0.7,
                    "evidence_coverage": 0.6,
                    "approval_blockers": ["선택 블로커" * 30 for _ in range(5)],
                    "summary": "선택 요약" * 40,
                },
                "production": {
                    "production_feasibility": 0.5,
                    "script_readiness": 0.4,
                    "approval_blockers": ["제작 블로커" * 30 for _ in range(5)],
                    "summary": "제작 요약" * 40,
                },
            },
            "critic_arbitration": {
                "summary": "중재 요약" * 50,
                "approval_blockers": ["중재 블로커" * 30 for _ in range(8)],
                "execution_must_haves": ["필수" * 30 for _ in range(8)],
                "risk_watchouts": ["주의" * 30 for _ in range(8)],
            },
        }
        dumped = budgeted_json_dump(
            prompt_name="planning_repair_prompt",
            section_name="critic_dump",
            payload=payload,
        )
        parsed = json.loads(dumped)

        self.assertLessEqual(len(dumped), 3200)
        self.assertIn("critic_bundle", parsed)
        self.assertIn("critic_arbitration", parsed)
        self.assertIn("quality_scores", parsed)

    def test_budgeted_json_dump_preserves_generation_feedback_shape_after_compaction(self):
        payload = {
            "generation_quality_review": {
                "verdict": "수정 필요" * 40,
                "corrective_actions": ["교정 액션" * 30 for _ in range(8)],
                "risk_flags": ["리스크" * 30 for _ in range(8)],
            },
            "selected_variant_summary": {
                "focus": "증거 선행형" * 20,
                "title": "우승안" * 20,
            },
            "variant_scorecards": [
                {
                    "variant_id": f"variant-{index}",
                    "overall_score": 0.9 - (index * 0.1),
                    "approved": index == 0,
                    "verdict": "평가" * 30,
                    "focus": "포커스" * 20,
                    "huge_blob": "x" * 4000,
                }
                for index in range(6)
            ],
            "variant_bundle": {
                "variants": [{"script_markdown": "y" * 4000, "filming_guide": {"body": "z" * 4000}} for _ in range(6)]
            },
        }
        dumped = budgeted_json_dump(
            prompt_name="planning_blueprint_prompt",
            section_name="latest_generation_feedback_dump",
            payload=payload,
        )
        parsed = json.loads(dumped)

        self.assertLessEqual(len(dumped), 900)
        self.assertIn("reviewer_verdict", parsed)
        self.assertIn("corrective_actions", parsed)
        self.assertIn("variant_scorecard", parsed)


if __name__ == "__main__":
    unittest.main()
