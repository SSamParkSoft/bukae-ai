import unittest

from src.platform.benchmark.scene_transcript_sanitizer import sanitize_scene_transcript_repetition


class SceneTranscriptSanitizerTest(unittest.TestCase):
    def test_removes_previous_scene_tail_from_next_adjacent_scene(self):
        payload = _payload(
            [
                _scene(
                    1,
                    0.0,
                    5.0,
                    "오늘은 새 메뉴를 소개합니다. 이제 다음 단계로 넘어갑니다.",
                ),
                _scene(
                    2,
                    5.0,
                    10.0,
                    "이제 다음 단계로 넘어갑니다. 파란 버튼을 누르고 결과를 확인합니다.",
                ),
            ]
        )

        sanitized = sanitize_scene_transcript_repetition(payload)

        scene = sanitized["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_transcript"]
        self.assertEqual(scene["spoken_transcript"], "파란 버튼을 누르고 결과를 확인합니다.")
        self.assertEqual(scene["display_script"], "파란 버튼을 누르고 결과를 확인합니다.")
        self.assertIn("인접 scene 중복 문구 정리", scene["notes"])

    def test_collapses_long_phrase_repetition_inside_single_scene(self):
        payload = _payload(
            [
                _scene(
                    1,
                    0.0,
                    5.0,
                    "파란 버튼을 눌렀고 파란 버튼을 눌렀고 결과 화면이 열렸습니다.",
                ),
                _scene(2, 5.0, 10.0, "다음 화면에서 저장 버튼을 확인합니다."),
            ]
        )

        sanitized = sanitize_scene_transcript_repetition(payload)

        scene = sanitized["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene["spoken_transcript"], "파란 버튼을 눌렀고 결과 화면이 열렸습니다.")
        self.assertEqual(scene["display_script"], "파란 버튼을 눌렀고 결과 화면이 열렸습니다.")
        self.assertIn("scene 내부 반복 문구 정리", scene["notes"])

    def test_preserves_short_emotional_repetition(self):
        payload = _payload(
            [
                _scene(1, 0.0, 5.0, "아 아 정말 열렸네요."),
                _scene(2, 5.0, 10.0, "다음 화면으로 넘어갑니다."),
            ]
        )

        sanitized = sanitize_scene_transcript_repetition(payload)

        scene = sanitized["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene["spoken_transcript"], "아 아 정말 열렸네요.")
        self.assertEqual(scene["display_script"], "아 아 정말 열렸네요.")
        self.assertEqual(scene["notes"], "")

    def test_sanitizes_existing_api_scene_transcripts(self):
        payload = _payload(
            [
                _scene(1, 0.0, 5.0, "첫 화면에서 제목을 보여줍니다. 이제 목록을 확인합니다."),
                _scene(2, 5.0, 10.0, "이제 목록을 확인합니다. 항목을 하나 선택합니다."),
            ],
            include_api_scenes=True,
        )

        sanitized = sanitize_scene_transcript_repetition(payload)

        api_scene = sanitized["benchmark_scene_transcripts"]["scenes"][1]
        self.assertEqual(api_scene["spoken_transcript"], "항목을 하나 선택합니다.")
        self.assertEqual(api_scene["display_script"], "항목을 하나 선택합니다.")


def _payload(scenes: list[dict], *, include_api_scenes: bool = False) -> dict:
    payload = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": scenes,
            },
        },
    }
    if include_api_scenes:
        payload["benchmark_scene_transcripts"] = {
            "scene_count": len(scenes),
            "scenes": [_api_scene(scene) for scene in scenes],
        }
    return payload


def _scene(scene_number: int, start_time_sec: float, end_time_sec: float, spoken_transcript: str) -> dict:
    return {
        "scene_number": scene_number,
        "scene_role": "hook" if scene_number == 1 else "proof_or_demo",
        "start_time_sec": start_time_sec,
        "end_time_sec": end_time_sec,
        "duration_sec": end_time_sec - start_time_sec,
        "visual_summary": f"{scene_number}번 합성 장면",
        "narration_excerpt": spoken_transcript,
        "scene_transcript": {
            "spoken_transcript": spoken_transcript,
            "on_screen_text": [],
            "display_script": spoken_transcript,
            "display_script_source": "narration",
            "transcript_availability": "PRESENT",
            "confidence": "OBSERVED",
            "notes": "",
        },
    }


def _api_scene(scene: dict) -> dict:
    transcript = dict(scene["scene_transcript"])
    return {
        "scene_number": scene["scene_number"],
        "scene_role": scene["scene_role"],
        "start_time_sec": scene["start_time_sec"],
        "end_time_sec": scene["end_time_sec"],
        "duration_sec": scene["duration_sec"],
        "spoken_transcript": transcript["spoken_transcript"],
        "on_screen_text": list(transcript["on_screen_text"]),
        "display_script": transcript["display_script"],
        "display_script_source": transcript["display_script_source"],
        "transcript_availability": transcript["transcript_availability"],
        "confidence": transcript["confidence"],
        "notes": transcript["notes"],
    }


if __name__ == "__main__":
    unittest.main()
