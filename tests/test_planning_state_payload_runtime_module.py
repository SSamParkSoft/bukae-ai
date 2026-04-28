import unittest
from types import SimpleNamespace

from src.platform.planning.planning_state_payload_runtime import (
    _build_benchmark_dna_payload,
    _build_planning_artifacts_model,
    _build_avoid_phrases,
    _derive_planning_status,
    _map_category,
    _normalize_narration_mode,
    _normalize_planning_mode,
)


class _ArtifactModel(SimpleNamespace):
    @classmethod
    def model_validate(cls, payload):
        return cls(**payload)

    def model_dump(self, mode="python"):
        return dict(self.__dict__)


class PlanningStatePayloadRuntimeModuleTest(unittest.TestCase):
    def test_build_benchmark_dna_payload_maps_curve_and_structure(self):
        payload = _build_benchmark_dna_payload(
            {
                "hook_model": "problem_first",
                "edit_rhythm": "fast",
                "subtitle_style": "keyword_punch",
                "subtitle_density": "high",
                "voice_style": "AI_TTS",
                "story_arc": ["hook", "problem", "proof", "cta"],
            },
            safe_float=lambda value, default=0.0: float(value or default),
            normalize_narration_mode=_normalize_narration_mode,
            build_persuasion_structure=lambda benchmark_dna: list(benchmark_dna.get("story_arc", [])),
        )

        self.assertEqual(payload["hook_pattern"]["type"], "problem_first")
        self.assertEqual(payload["edit_rhythm"]["tempo_curve"], "front_loaded")
        self.assertEqual(payload["voice_style"]["narration_mode"], "voiceover")
        self.assertEqual(payload["persuasion_pattern"]["structure"], ["hook", "problem", "proof", "cta"])

    def test_status_and_normalizers_follow_contract(self):
        self.assertEqual(_derive_planning_status({"current_question": "질문"}), "WAITING_FOR_USER")
        self.assertEqual(_normalize_planning_mode("delta"), "revise")
        self.assertEqual(_normalize_narration_mode("직접녹음"), "onscreen_or_human")
        self.assertEqual(_build_avoid_phrases({"risky_claims": ["평생 깨끗", ""]}), ["평생 깨끗"])
        self.assertEqual(
            _map_category(
                "상품홍보",
                {"product_info": {}},
                normalize_project_category=lambda value: value,
                category_from_video_type_label=lambda value, default=None: "PRODUCT_PROMOTION",
            ),
            "PRODUCT_PROMOTION",
        )

    def test_build_planning_artifacts_model_merges_llm_artifacts(self):
        artifact = _build_planning_artifacts_model(
            {
                "planning_llm_artifacts": {
                    "winning_angle": {"angle_id": "angle_llm", "title": "LLM 보정"},
                    "quality_scores": {"overall": 0.99},
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "beat_llm",
                            "beat_goal": "LLM 목표",
                            "visual_intent": "LLM 장면",
                            "spoken_intent": "",
                            "subtitle_intent": "LLM 자막",
                            "line_budget_chars": 0,
                            "subtitle_budget_chars": 0,
                        }
                    ],
                }
            },
            updated_brief=SimpleNamespace(),
            candidate_angles=[],
            clarifying_questions=[],
            planning_artifacts_factory=_ArtifactModel,
            reference_dimension_card_factory=lambda **kwargs: SimpleNamespace(**kwargs),
            angle_score_factory=lambda **kwargs: SimpleNamespace(**kwargs),
            evidence_item_factory=lambda **kwargs: SimpleNamespace(**kwargs),
            storyboard_beat_factory=lambda **kwargs: SimpleNamespace(**kwargs),
            build_reference_dimension_cards=lambda *args, **kwargs: [SimpleNamespace(dimension_id="hook_idea")],
            build_selection_policy=lambda *args, **kwargs: {"priority_dimensions": ["hook_idea"]},
            build_angle_scorecard=lambda *args, **kwargs: ([SimpleNamespace(angle_id="angle_1")], {"angle_id": "angle_1", "title": "기본"}),
            build_evidence_pack=lambda *args, **kwargs: [SimpleNamespace(evidence_id="audience-fit")],
            build_storyboard_rewrite_plan=lambda *args, **kwargs: [
                SimpleNamespace(
                    beat_id="beat_1",
                    beat_goal="기본 목표",
                    visual_intent="기본 장면",
                    spoken_intent="기본 내레이션",
                    subtitle_intent="기본 자막",
                    line_budget_chars=42,
                    subtitle_budget_chars=18,
                )
            ],
            build_filming_guide_blueprint=lambda *args, **kwargs: {"camera_energy": "fast"},
            build_script_blueprint=lambda *args, **kwargs: {"hook_line_candidates": ["훅"]},
            build_quality_scores=lambda *args, **kwargs: {"overall": 0.88},
            build_approval_blockers=lambda *args, **kwargs: [],
            build_planning_trace=lambda *args, **kwargs: {"trace": "ok"},
        )

        self.assertEqual(artifact.winning_angle["angle_id"], "angle_llm")
        self.assertEqual(artifact.quality_scores["overall"], 0.99)
        self.assertEqual(artifact.selection_policy["priority_dimensions"], ["hook_idea"])
        self.assertEqual(artifact.storyboard_rewrite_plan[0]["spoken_intent"], "기본 내레이션")
        self.assertEqual(artifact.storyboard_rewrite_plan[0]["line_budget_chars"], 42)
        self.assertEqual(artifact.storyboard_rewrite_plan[0]["subtitle_budget_chars"], 18)


if __name__ == "__main__":
    unittest.main()
