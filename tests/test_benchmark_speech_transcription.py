from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.platform.benchmark.speech_transcription import transcribe_benchmark_speech_with_faster_whisper
from src.platform.benchmark.transcript_extraction import apply_transcript_payload_to_normalized_analysis


class BenchmarkSpeechTranscriptionTest(unittest.TestCase):
    def test_faster_whisper_uses_word_timestamps_as_timed_confirmation_segments(self):
        segment = SimpleNamespace(
            start=1.8,
            end=5.2,
            text=" 유니클로 감사제 이 두 가지만 알면 손해 안 봅니다.",
            words=[
                SimpleNamespace(start=1.81, end=2.15, word="유니클로"),
                SimpleNamespace(start=2.16, end=2.55, word="감사제"),
                SimpleNamespace(start=2.56, end=3.0, word="이"),
                SimpleNamespace(start=3.01, end=3.3, word="두"),
                SimpleNamespace(start=3.31, end=3.65, word="가지만"),
                SimpleNamespace(start=3.66, end=4.0, word="알면"),
                SimpleNamespace(start=4.01, end=4.35, word="손해"),
                SimpleNamespace(start=4.36, end=4.7, word="안"),
                SimpleNamespace(start=4.71, end=5.15, word="봅니다."),
            ],
        )
        model = _FakeModel([segment])
        with TemporaryDirectory() as tmpdir:
            video_path = Path(tmpdir) / "source.mp4"
            video_path.write_bytes(b"video")
            with patch("src.platform.benchmark.speech_transcription._faster_whisper_model", return_value=model), \
                 patch("src.platform.benchmark.speech_transcription.settings.benchmark_faster_whisper_batch_size", 1):
                payload, trace = transcribe_benchmark_speech_with_faster_whisper(video_path)

        self.assertTrue(trace["word_timestamp_segments"])
        self.assertEqual(trace["segment_count"], 9)
        self.assertEqual(trace["faster_whisper_segment_count"], 9)
        self.assertEqual(trace["faster_whisper_segments"][0]["text"], "유니클로")
        self.assertEqual(trace["faster_whisper_segments"][0]["notes"], "faster-whisper-word")
        self.assertTrue(model.calls[0][1]["word_timestamps"])
        self.assertEqual(payload["segments"][0]["start_time_sec"], 1.81)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 2.15)
        self.assertEqual(payload["segments"][0]["text"], "유니클로")
        self.assertEqual(payload["segments"][0]["notes"], "faster-whisper-word")

    def test_word_timestamp_confirmation_segments_become_scene_local_evidence(self):
        normalized = {
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 2.0,
                            "scene_transcript": {},
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 2.0,
                            "end_time_sec": 5.5,
                            "scene_transcript": {},
                        },
                    ],
                }
            }
        }
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 5.5,
                    "type": "ON_SCREEN_TEXT",
                    "text": "화면 자막",
                    "confidence": "OBSERVED",
                }
            ],
            "speech_confirmation_segments": [
                _segment(1, 1.81, 2.15, "유니클로"),
                _segment(2, 2.16, 2.55, "감사제"),
                _segment(3, 2.56, 3.0, "이"),
                _segment(4, 3.01, 3.3, "두"),
                _segment(5, 3.31, 3.65, "가지만"),
                _segment(6, 3.66, 4.0, "알면"),
                _segment(7, 4.01, 4.35, "손해"),
                _segment(8, 4.36, 4.7, "안"),
                _segment(9, 4.71, 5.15, "봅니다."),
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]

        self.assertEqual(api_scenes[0]["speech_recognition_transcript"], "유니클로")
        self.assertEqual(api_scenes[0]["speech_recognition_evidence"][0]["scope"], "scene_local")
        self.assertEqual(
            api_scenes[1]["speech_recognition_transcript"],
            "감사제 이 두 가지만 알면 손해 안 봅니다.",
        )
        self.assertTrue(all(item["scope"] == "scene_local" for item in api_scenes[1]["speech_recognition_evidence"]))


class _FakeModel:
    def __init__(self, segments):
        self._segments = segments
        self.calls = []

    def transcribe(self, path, **kwargs):
        self.calls.append((path, kwargs))
        return iter(self._segments), SimpleNamespace(language="ko")


def _segment(index: int, start: float, end: float, text: str) -> dict:
    return {
        "index": index,
        "start_time_sec": start,
        "end_time_sec": end,
        "type": "SPEECH",
        "text": text,
        "confidence": "OBSERVED",
        "notes": "faster-whisper-word",
    }
