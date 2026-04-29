import unittest

from src.platform.generation.generation_patch import apply_generation_patches


class GenerationPatchTest(unittest.TestCase):
    def test_apply_generation_patches_updates_scene_and_rerenders_script(self):
        guide = {
            "hook_strategy": "기존 훅",
            "production_specs": {"recommended_cut_count": 2},
            "scenes": [
                {
                    "scene_number": 1,
                    "time_range": "00:00~00:05",
                    "scene_role": "hook",
                    "shot_type": "클로즈업",
                    "subject": "기존 장면",
                    "subtitle_text": "기존 자막",
                    "narration": "기존 나레이션",
                    "camera_action": "고정",
                    "director_note": "기존 지시",
                },
                {
                    "scene_number": 2,
                    "time_range": "00:05~00:10",
                    "scene_role": "cta",
                    "shot_type": "미디엄",
                    "subject": "CTA",
                    "subtitle_text": "확인",
                    "narration": "확인해보세요.",
                    "camera_action": "고정",
                    "director_note": "마무리",
                },
            ],
        }
        patch_response = {
            "scene_patches": [
                {
                    "scene_number": 1,
                    "updates": {
                        "subject": "빠르게 접히는 자전거 클로즈업",
                        "subtitle_text": "3초 컷!",
                        "narration": "자전거가 이렇게 작아진다고요?",
                        "director_note": "접히는 순간을 손 클로즈업으로 바로 보여준다.",
                        "unknown": "ignored",
                    },
                }
            ],
            "filming_guide_patches": [
                {"path": "hook_strategy", "value": "3초 폴딩 훅"},
                {"path": "differentiation.cta", "value": "상세페이지에서 가격 확인"},
            ],
            "polish_summary": "hook 강화",
        }

        updated_guide, updated_script = apply_generation_patches(
            filming_guide=guide,
            script_markdown="old script",
            patch_response=patch_response,
        )

        self.assertEqual(updated_guide["hook_strategy"], "3초 폴딩 훅")
        self.assertEqual(updated_guide["differentiation"]["cta"], "상세페이지에서 가격 확인")
        self.assertEqual(updated_guide["scenes"][0]["subtitle_text"], "3초 컷!")
        self.assertNotIn("unknown", updated_guide["scenes"][0])
        self.assertIn("3초 컷!", updated_script)
        self.assertIn("자전거가 이렇게 작아진다고요?", updated_script)


if __name__ == "__main__":
    unittest.main()
