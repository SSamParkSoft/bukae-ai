import unittest

from src.platform.generation.generation_filming_guide import build_filming_guide


class GenerationFilmingGuideTest(unittest.TestCase):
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

    def test_build_filming_guide_fits_long_blueprint_to_benchmark_cut_count(self):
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

        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 5)
        self.assertEqual(len(guide["scenes"]), 5)
        self.assertEqual(len(guide["planning_blueprint"]["storyboard_rewrite_plan"]), 5)
        self.assertEqual(guide["scenes"][0]["subject"], "1번 장면")
        self.assertEqual(guide["scenes"][-1]["subject"], "9번 장면")

    def test_build_filming_guide_expands_short_blueprint_to_benchmark_cut_count(self):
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

        self.assertEqual(guide["production_specs"]["recommended_cut_count"], 8)
        self.assertEqual(len(guide["scenes"]), 8)
        self.assertEqual(len(guide["planning_blueprint"]["storyboard_rewrite_plan"]), 8)
        self.assertEqual(guide["scenes"][0]["subject"], "1번 장면")
        self.assertEqual(guide["scenes"][-1]["subject"], "3번 장면")


if __name__ == "__main__":
    unittest.main()
