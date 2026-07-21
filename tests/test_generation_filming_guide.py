import unittest

from src.platform.generation.generation_filming_guide import build_filming_guide
from src.platform.generation.reference_template_filming_guide_builder import ReferenceTemplateFilmingGuideBuilder


class GenerationFilmingGuideTest(unittest.TestCase):
    def test_reference_template_filming_guide_preserves_split_merge_source_scene_ids(self):
        guide = ReferenceTemplateFilmingGuideBuilder().build(
            {
                "reference_template": {
                    "selectedCreationMode": "reference_template",
                    "adaptedScenes": [
                        {
                            "sceneNumber": 1,
                            "sourceSceneIds": ["source_scene_1"],
                            "timeRange": "0.0s - 2.0s",
                            "role": "도입",
                            "finalScript": "첫 장면 앞",
                            "sceneCore": "첫 장면",
                        },
                        {
                            "sceneNumber": 2,
                            "sourceSceneIds": ["source_scene_1"],
                            "timeRange": "2.0s - 4.0s",
                            "role": "도입",
                            "finalScript": "첫 장면 뒤",
                            "sceneCore": "첫 장면",
                        },
                        {
                            "sceneNumber": 3,
                            "sourceSceneIds": ["source_scene_2", "source_scene_3"],
                            "timeRange": "4.0s - 9.0s",
                            "role": "마무리",
                            "finalScript": "합친 장면",
                            "sceneCore": "두 장면 결합",
                        },
                    ]
                }
            }
        )

        self.assertEqual(
            [scene["source_scene_ids"] for scene in guide["scenes"]],
            [["source_scene_1"], ["source_scene_1"], ["source_scene_2", "source_scene_3"]],
        )
        self.assertEqual([scene["scene_number"] for scene in guide["scenes"]], [1, 2, 3])

    def test_reference_template_filming_guide_preserves_authoritative_source_time_range(self):
        guide = ReferenceTemplateFilmingGuideBuilder().build(
            {
                "reference_template": {
                    "selectedCreationMode": "reference_template",
                    "adaptedScenes": [
                        {
                            "sceneNumber": 1,
                            "sourceSceneIds": ["source_scene_1"],
                            "sourceTimeRange": "10.0s - 20.0s",
                            "timeRange": "0.0s - 2.0s",
                            "finalScript": "새 대사",
                            "sceneCore": "분할 장면",
                        }
                    ],
                }
            }
        )

        self.assertEqual(guide["scenes"][0]["source_time_range"], "10.0s - 20.0s")

    def test_build_filming_guide_defaults_to_sixty_second_max_duration(self):
        guide = build_filming_guide(
            context={
                "projectBrief": {"core_message": "핵심 메시지", "storyboard_rewrite_plan": []},
                "benchmarkProfile": {},
                "benchmarkDna": {},
                "productFactSheet": {"product_name": "테스트 상품"},
            },
            validation_context={"total_cuts": 4},
            strategy_context={},
            benchmark_breakdown={"scenes": []},
        )

        self.assertEqual(guide["meta"]["target_duration_sec"], 60)
        self.assertAlmostEqual(sum(scene["duration_sec"] for scene in guide["scenes"]), 60)

    def test_build_filming_guide_preserves_blueprint_scene_shape(self):
        guide = build_filming_guide(
            context={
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
                            "beat_id": "beat_2_cta",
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
                        "retention_devices": ["빠른 문제 제기", "CTA 홀드"],
                    },
                    "script_blueprint": {
                        "message_ladder": {"hook": "문제 제기", "cta": "지금 확인"},
                        "subtitle_keywords": ["초경량"],
                        "beat_script_outline": [
                            {
                                "beat_id": "beat_1_hook",
                                "spoken_intent": "무거운 청소기, 꺼내기부터 지치지 않나요?",
                                "subtitle_intent": "꺼내기도 버거운 청소기",
                            },
                            {
                                "beat_id": "beat_2_cta",
                                "spoken_intent": "상세페이지에서 지금 바로 확인해 보세요.",
                                "subtitle_intent": "지금 바로 확인하기",
                            },
                        ],
                    },
                },
                "benchmarkProfile": {
                    "hook_summary": "문제 제기형",
                    "profile_summary": "빠른 컷 전환",
                    "edit_pace": "fast",
                    "subtitle_density": "medium",
                },
                "benchmarkDna": {
                    "face_presence_model": "hands-only",
                    "edit_rhythm": "fast_cut",
                },
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "target_duration_sec": 20,
                    "cta_goal": "상세페이지 클릭 유도",
                },
                "analysisRawPayload": {
                    "skeleton_data": {
                        "text_rhythm_metrics": {"dominant_text_zone": "bottom"},
                    }
                },
            },
            validation_context={
                "total_cuts": 2,
                "cps": 5.0,
                "silence_ratio": 0.0,
                "face_appears_in_video": False,
            },
            strategy_context={
                "analysis_headline": "첫 3초 리듬 유지",
                "target_audience_hint": "1인가구",
            },
            benchmark_breakdown={"scenes": [{"scene_point": "첫 컷 포인트"}]},
        )

        self.assertEqual(guide["meta"]["target_duration_sec"], 20)
        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 2)
        self.assertEqual(len(guide["scenes"]), 2)
        self.assertEqual(guide["scenes"][0]["scene_role"], "hook")
        self.assertEqual(guide["scenes"][0]["subject"], "무거운 청소기를 드는 답답한 순간")
        self.assertEqual(guide["layout_guide"]["subtitle_zone"], "하단 안전영역 중심")
        self.assertEqual(guide["delivery_strategy"]["message_ladder"]["hook"], "문제 제기")

    def test_build_filming_guide_preserves_llm_selected_long_blueprint_scene_count(self):
        storyboard = [
            {
                "beat_id": f"beat_{index}",
                "beat_goal": f"{index}번 목표",
                "visual_intent": f"{index}번 장면",
                "spoken_intent": f"{index}번 내레이션",
                "subtitle_intent": f"{index}번 자막",
            }
            for index in range(1, 10)
        ]
        script_outline = [
            {
                "beat_id": f"beat_{index}",
                "spoken_intent": f"{index}번 스크립트",
                "subtitle_intent": f"{index}번 스크립트 자막",
            }
            for index in range(1, 10)
        ]

        guide = build_filming_guide(
            context={
                "projectBrief": {
                    "hook_direction": "문제 제기형",
                    "core_message": "매일 머리카락 청소 시간을 줄이는 로봇청소기",
                    "cta_direction": "스마트스토어 링크 클릭",
                    "target_audience": "바쁜 직장인",
                    "storyboard_rewrite_plan": storyboard,
                    "script_blueprint": {"beat_script_outline": script_outline},
                },
                "benchmarkProfile": {
                    "hook_summary": "문제 제기형",
                    "profile_summary": "빠른 컷 전환",
                    "edit_pace": "medium",
                    "subtitle_density": "medium",
                },
                "benchmarkDna": {"face_presence_model": "hands-only"},
                "productFactSheet": {
                    "product_name": "로봇청소기",
                    "target_duration_sec": 30,
                    "cta_goal": "스마트스토어 링크 클릭",
                },
            },
            validation_context={
                "total_cuts": 5,
                "cps": 5.0,
                "silence_ratio": 0.0,
                "face_appears_in_video": False,
            },
            strategy_context={},
            benchmark_breakdown={"scenes": []},
        )

        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 9)
        self.assertEqual(len(guide["scenes"]), 9)
        self.assertEqual(len(guide["planning_blueprint"]["storyboard_rewrite_plan"]), 9)
        self.assertEqual(guide["scenes"][0]["subject"], "1번 장면")
        self.assertEqual(guide["scenes"][-1]["subject"], "9번 장면")

    def test_build_filming_guide_preserves_llm_selected_short_blueprint_scene_count(self):
        storyboard = [
            {
                "beat_id": f"beat_{index}",
                "beat_goal": f"{index}번 목표",
                "visual_intent": f"{index}번 장면",
                "spoken_intent": f"{index}번 내레이션",
                "subtitle_intent": f"{index}번 자막",
            }
            for index in range(1, 4)
        ]

        guide = build_filming_guide(
            context={
                "projectBrief": {
                    "hook_direction": "문제 제기형",
                    "core_message": "구석 청소 시간을 줄이는 로봇청소기",
                    "cta_direction": "상세페이지 클릭",
                    "target_audience": "바쁜 직장인",
                    "storyboard_rewrite_plan": storyboard,
                    "script_blueprint": {"beat_script_outline": []},
                },
                "benchmarkProfile": {
                    "hook_summary": "문제 제기형",
                    "profile_summary": "느린 빌드업",
                    "edit_pace": "medium",
                    "subtitle_density": "medium",
                },
                "benchmarkDna": {"face_presence_model": "hands-only"},
                "productFactSheet": {
                    "product_name": "로봇청소기",
                    "target_duration_sec": 30,
                    "cta_goal": "상세페이지 클릭",
                },
            },
            validation_context={
                "total_cuts": 8,
                "cps": 5.0,
                "silence_ratio": 0.0,
                "face_appears_in_video": False,
            },
            strategy_context={},
            benchmark_breakdown={"scenes": []},
        )

        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 3)
        self.assertEqual(len(guide["scenes"]), 3)
        self.assertEqual(len(guide["planning_blueprint"]["storyboard_rewrite_plan"]), 3)
        self.assertEqual(guide["scenes"][0]["subject"], "1번 장면")
        self.assertEqual(guide["scenes"][-1]["subject"], "3번 장면")

    def test_structure_transfer_preserves_reference_scenes_and_silent_gaps(self):
        reference_transfer = {
            "reference_usage_mode": "structure_transfer",
            "reference_focus_point": "장면 순서",
            "reference_scene_count": 3,
            "reference_timeline": [
                {
                    "scene_number": 1,
                    "role": "hook",
                    "time_range": "0.0s-2.0s",
                    "visual_summary": "완성 결과를 먼저 보여줌",
                    "scene_function": "결과 선공개",
                },
                {
                    "scene_number": 2,
                    "role": "proof",
                    "time_range": "3.7s-5.0s",
                    "visual_summary": "근거 장면",
                    "scene_function": "근거 제시",
                },
                {
                    "scene_number": 3,
                    "role": "cta",
                    "time_range": "5.0s-7.0s",
                    "visual_summary": "저장 CTA",
                    "scene_function": "행동 유도",
                },
            ],
            "silent_gap_beats": [
                {
                    "beat_id": "silent_gap_after_scene_1",
                    "from_scene_number": 1,
                    "to_scene_number": 2,
                    "from": "2.0s",
                    "to": "3.7s",
                    "duration_sec": 1.7,
                    "generation_rule": {"type": "silent_gap", "strict": True},
                }
            ],
        }

        guide = build_filming_guide(
            context={
                "category": "PRODUCT_PROMOTION",
                "projectBrief": {
                    "hook_direction": "결과 먼저 보여주기",
                    "core_message": "가볍게 바로 쓰는 경험",
                    "cta_direction": "상세페이지 클릭",
                },
                "benchmarkProfile": {"profile_summary": "구조 전이"},
                "benchmarkDna": {},
                "productFactSheet": {
                    "product_name": "테스트 상품",
                    "target_duration_sec": 20,
                    "core_problem": "무거워서 자주 못 씀",
                    "proof_points": ["초경량 설계"],
                    "cta_goal": "상세페이지 클릭",
                },
            },
            validation_context={"total_cuts": 3, "cps": 4.0, "silence_ratio": 0.1, "face_appears_in_video": False},
            strategy_context={
                "reference_transfer": reference_transfer,
                "filled_slots": {
                    "silent_gap_strategy": "레퍼런스처럼 말 없는 전환 호흡을 유지",
                    "core_message": "가볍게 바로 쓰는 경험",
                    "proof_source": "초경량 설계",
                    "cta_goal": "상세페이지 클릭",
                },
                "product_facts": {"product_name": "테스트 상품"},
            },
            benchmark_breakdown={"scenes": []},
        )

        self.assertEqual(len(guide["scenes"]), 4)
        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 4)
        self.assertEqual(guide["scenes"][1]["scene_role"], "silent_gap")
        self.assertEqual(guide["scenes"][1]["narration"], "")
        self.assertIn("silent gap", guide["scenes"][1]["reference_mapping"])
        self.assertIn("reference scene 3", guide["scenes"][-1]["reference_mapping"])

    def test_product_promotion_four_scene_contract_only_rewrites_empty_or_duplicate_subjects(self):
        repeated_visual = "핵심 재료(불닭, 계란, 냉면육수)를 빠르게 클로즈업"
        guide = build_filming_guide(
            context={
                "category": "PRODUCT_PROMOTION",
                "projectBrief": {
                    "hook_direction": "비밀 폭로형",
                    "core_message": "시원하고 자극적인 여름 레시피",
                    "cta_direction": "저장/공유 유도",
                    "target_audience": "불닭 조합이 지겨운 시청자",
                    "storyboard_rewrite_plan": [
                        {
                            "beat_id": "scene_1_hook",
                            "scene_role": "hook",
                            "visual_intent": "불닭, 계란, 냉면육수 조합 완성샷",
                            "spoken_intent": "이 조합 모르면 손해입니다.",
                            "subtitle_intent": "불닭 여름 조합",
                        },
                        {
                            "beat_id": "scene_2_problem",
                            "scene_role": "problem",
                            "visual_intent": repeated_visual,
                            "spoken_intent": "맨날 같은 불닭이 지겹다면",
                            "subtitle_intent": "맨날 같은 조합?",
                        },
                        {
                            "beat_id": "scene_3_proof",
                            "scene_role": "proof",
                            "visual_intent": repeated_visual,
                            "spoken_intent": "계란과 냉면육수로 바로 달라집니다.",
                            "subtitle_intent": "계란+냉면육수",
                        },
                        {
                            "beat_id": "scene_4_cta",
                            "scene_role": "cta",
                            "visual_intent": "핸드헬드 시연으로 계란과 냉면육수가 섞이는 순간을 클로즈업",
                            "spoken_intent": "계란과 냉면육수가 섞이는 순간을 보여줍니다.",
                            "subtitle_intent": "계란+냉면육수",
                        },
                    ],
                    "script_blueprint": {
                        "beat_script_outline": [
                            {"spoken_intent": "이 조합 모르면 손해입니다.", "subtitle_intent": "불닭 여름 조합"},
                            {"spoken_intent": "맨날 같은 불닭이 지겹다면", "subtitle_intent": "맨날 같은 조합?"},
                            {"spoken_intent": "계란과 냉면육수로 바로 달라집니다.", "subtitle_intent": "계란+냉면육수"},
                            {"spoken_intent": "계란과 냉면육수가 섞이는 순간을 보여줍니다.", "subtitle_intent": "계란+냉면육수"},
                        ]
                    },
                },
                "benchmarkProfile": {
                    "hook_summary": "비밀 폭로형 훅",
                    "structure_summary": "문제 후 해결",
                    "cta_summary": "저장 유도",
                },
                "benchmarkDna": {"face_presence_model": "hands-only"},
                "productFactSheet": {
                    "product_name": "불닭볶음면",
                    "core_problem": "불닭, 계란, 냉면육수 조합",
                    "proof_points": ["완성 비주얼과 실제 먹는 반응"],
                    "target_duration_sec": 30,
                    "cta_goal": "저장/공유 유도",
                },
            },
            validation_context={
                "total_cuts": 32,
                "cps": 5.0,
                "silence_ratio": 0.0,
                "face_appears_in_video": False,
            },
            strategy_context={
                "video_type": "상품홍보",
                "filled_slots": {
                    "hook_point": "불닭, 계란, 냉면육수 조합",
                    "story_direction": "문제 제기 후 해결",
                    "proof_source": "완성 비주얼과 실제 먹는 반응",
                    "cta_goal": "저장/공유 유도",
                },
            },
            benchmark_breakdown={"scenes": []},
        )

        scenes = guide["scenes"]
        self.assertEqual([scene["scene_role"] for scene in scenes], ["hook", "problem", "proof", "cta"])
        self.assertEqual(len({scene["subject"] for scene in scenes}), 4)
        self.assertEqual(scenes[1]["subject"], repeated_visual)
        self.assertIn("근거/시연", scenes[2]["subject"])
        self.assertEqual(
            scenes[3]["subject"],
            "핸드헬드 시연으로 계란과 냉면육수가 섞이는 순간을 클로즈업",
        )
        self.assertEqual(scenes[3].get("proof_insertion"), "")
        self.assertEqual(scenes[3].get("proof_requirement"), "")
        for scene in scenes:
            self.assertLessEqual(len(scene.get("narration", "")), scene["line_budget_chars"])
            self.assertLessEqual(len(scene.get("subtitle_text", "")), scene["subtitle_budget_chars"])


if __name__ == "__main__":
    unittest.main()
