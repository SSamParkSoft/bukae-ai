import unittest

from src.platform.benchmark.transcript_extraction import (
    apply_transcript_payload_to_normalized_analysis,
    merge_benchmark_transcript_chunks,
    normalize_benchmark_transcript_payload,
)


class BenchmarkTranscriptExtractionTest(unittest.TestCase):
    def test_normalizes_transcript_segments_and_full_text(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "language": "ko",
                "segments": [
                    {
                        "index": 2,
                        "start_time_sec": 2.0,
                        "end_time_sec": 4.0,
                        "type": "speech",
                        "text": "전자레인지에 1분 돌려주고",
                        "confidence": "observed",
                        "notes": "",
                    },
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 2.0,
                        "type": "speech",
                        "text": "먼저 소스를 넣고",
                        "confidence": "partial",
                        "notes": "",
                    },
                    {
                        "index": 3,
                        "start_time_sec": 2.0,
                        "end_time_sec": 4.0,
                        "type": "on_screen_text",
                        "text": "전자레인지 1분",
                        "confidence": "observed",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(payload["version"], "benchmark_transcript.v2")
        self.assertEqual(
            payload["full_spoken_transcript"],
            "먼저 소스를 넣고 전자레인지에 1분 돌려주고",
        )
        self.assertEqual(payload["full_on_screen_text"], ["전자레인지 1분"])
        self.assertEqual([segment["index"] for segment in payload["segments"]], [1, 2, 3])
        self.assertEqual(payload["segments"][0]["confidence"], "PARTIAL")
        self.assertFalse(payload["repetition_guard"]["collapsed"])

    def test_collapses_repeated_phrase_inside_transcript_segment(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "full_spoken_transcript": "2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고",
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 4.0,
                        "type": "SPEECH",
                        "text": "2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고 2분 뒤에 가고",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(
            payload["segments"][0]["text"],
            "2분 뒤에 가고 2분 뒤에 가고 ...",
        )
        self.assertEqual(payload["segments"][0]["confidence"], "PARTIAL")
        self.assertIn("반복 발화로 축약", payload["segments"][0]["notes"])
        self.assertEqual(payload["full_spoken_transcript"], payload["segments"][0]["text"])
        self.assertTrue(payload["repetition_guard"]["collapsed"])
        self.assertNotIn("[반복]", payload["full_spoken_transcript"])
        self.assertNotIn("[중복]", payload["full_spoken_transcript"])

    def test_marks_meaningful_speech_as_narration_script_source(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "이 크림은 바르고 나면 피부결이 바로 정돈돼요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "피부결 정돈 크림",
                        "confidence": "OBSERVED",
                    },
                ]
            }
        )

        self.assertEqual(payload["script"], "이 크림은 바르고 나면 피부결이 바로 정돈돼요")
        self.assertEqual(payload["script_source"], "narration")
        self.assertIn("meaningful", payload["script_source_reason"])

    def test_uses_subtitle_when_audio_is_only_reaction_or_noise(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "와 하하하",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 0,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ]
            }
        )

        self.assertEqual(payload["script"], "3초 만에 흡수되는 선크림")
        self.assertEqual(payload["script_source"], "subtitle")
        self.assertIn("no meaningful narration", payload["script_source_reason"])
        self.assertEqual(payload["full_spoken_transcript"], "와 하하하")

    def test_subtitle_source_scene_does_not_promote_reaction_audio_to_script(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "reaction",
                            "start_time_sec": 0,
                            "end_time_sec": 1,
                            "visual_summary": "짧은 리액션 장면",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "copy",
                            "start_time_sec": 1,
                            "end_time_sec": 3,
                            "visual_summary": "화면 자막으로 핵심을 전달하는 장면",
                        },
                    ]
                }
            },
            {
                "script_source": "subtitle",
                "script_source_confidence": "high",
                "script_source_reason": "no meaningful narration; using on-screen text",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "와 하하하",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 1,
                        "end_time_sec": 3,
                        "text": "3초 만에 흡수되는 선크림",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(scenes[0]["spoken_transcript"], "와 하하하")
        self.assertEqual(scenes[0]["script_source"], "scene_context")
        self.assertEqual(scenes[0]["script"], "")
        self.assertEqual(scenes[0]["display_script"], "")
        self.assertEqual(scenes[1]["script_source"], "subtitle")
        self.assertEqual(scenes[1]["script"], "3초 만에 흡수되는 선크림")

    def test_collapses_character_repetition_without_marker(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "subtitle",
                "full_spoken_transcript": "하하하하하하하하하하",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 1,
                        "text": "하하하하하하하하하하",
                        "confidence": "OBSERVED",
                    }
                ],
            }
        )

        self.assertEqual(payload["full_spoken_transcript"], "하하하하하...")
        self.assertNotIn("[반복]", payload["full_spoken_transcript"])
        self.assertNotIn("[중복]", payload["full_spoken_transcript"])

    def test_merges_adjacent_duplicate_transcript_segments(self):
        payload = normalize_benchmark_transcript_payload(
            {
                "script_source": "narration",
                "segments": [
                    {
                        "index": 1,
                        "start_time_sec": 0.0,
                        "end_time_sec": 1.0,
                        "type": "SPEECH",
                        "text": "지금 바로 저장하세요",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 2,
                        "start_time_sec": 1.2,
                        "end_time_sec": 2.1,
                        "type": "SPEECH",
                        "text": "지금 바로 저장하세요",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                    {
                        "index": 3,
                        "start_time_sec": 3.0,
                        "end_time_sec": 4.0,
                        "type": "SPEECH",
                        "text": "다음 장면으로 넘어갑니다",
                        "confidence": "OBSERVED",
                        "notes": "",
                    },
                ],
            }
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["segments"][0]["start_time_sec"], 0.0)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 2.1)
        self.assertIn("반복 segment 병합", payload["segments"][0]["notes"])
        self.assertEqual(
            payload["full_spoken_transcript"],
            "지금 바로 저장하세요 다음 장면으로 넘어갑니다",
        )

    def test_applies_transcript_segments_to_existing_analysis_scenes(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 5.0,
                            "narration_excerpt": "짧은 기존 발화",
                            "scene_transcript": {
                                "spoken_transcript": "짧은 기존 발화",
                                "on_screen_text": ["기존 자막"],
                                "display_script": "짧은 기존 발화",
                                "transcript_availability": "PRESENT",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        },
                        {
                            "scene_number": 2,
                            "start_time_sec": 5.0,
                            "end_time_sec": 12.0,
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 2.0,
                    "type": "SPEECH",
                    "text": "불닭볶음면 가장 맛있게 먹는 두 가지 방법",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
                {
                    "index": 2,
                    "start_time_sec": 2.0,
                    "end_time_sec": 4.5,
                    "type": "SPEECH",
                    "text": "첫 번째는 소스를 먼저 넣는 거예요",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
                {
                    "index": 3,
                    "start_time_sec": 6.0,
                    "end_time_sec": 8.0,
                    "type": "ON_SCREEN_TEXT",
                    "text": "전자레인지 1분",
                    "confidence": "OBSERVED",
                    "notes": "",
                },
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

        self.assertEqual(
            scenes[0]["scene_transcript"]["spoken_transcript"],
            "불닭볶음면 가장 맛있게 먹는 두 가지 방법 첫 번째는 소스를 먼저 넣는 거예요",
        )
        self.assertEqual(
            scenes[0]["scene_transcript"]["display_script"],
            scenes[0]["scene_transcript"]["spoken_transcript"],
        )
        self.assertEqual(scenes[0]["narration_excerpt"], scenes[0]["scene_transcript"]["spoken_transcript"])
        self.assertEqual(scenes[1]["scene_transcript"]["spoken_transcript"], "")
        self.assertEqual(scenes[1]["scene_transcript"]["on_screen_text"], ["전자레인지 1분"])
        self.assertEqual(scenes[1]["scene_transcript"]["display_script"], "전자레인지 1분")
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(result["benchmark_scene_transcripts"]["source"], "gemini_transcript_extraction")
        self.assertEqual(len(api_scenes), 2)
        self.assertEqual(api_scenes[0]["spoken_transcript"], scenes[0]["scene_transcript"]["spoken_transcript"])
        self.assertEqual(api_scenes[1]["on_screen_text"], ["전자레인지 1분"])

    def test_clips_scene_transcript_copy_but_keeps_canonical_transcript_full(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "start_time_sec": 0.0,
                            "end_time_sec": 20.0,
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        long_text = " ".join([f"문장{i}" for i in range(80)])
        transcript = {
            "segments": [
                {
                    "index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "type": "SPEECH",
                    "text": long_text,
                    "confidence": "OBSERVED",
                    "notes": "",
                },
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        scene = result["normalized_analysis_tabs"]["structure"]["scenes"][0]

        self.assertLess(len(scene["scene_transcript"]["spoken_transcript"]), len(long_text))
        self.assertEqual(result["benchmark_transcript"]["full_spoken_transcript"], long_text)
        self.assertEqual(result["benchmark_scene_transcripts"]["scenes"][0]["spoken_transcript"], long_text)

    def test_narrated_video_keeps_silent_visual_section_as_scene_context(self):
        result = apply_transcript_payload_to_normalized_analysis(
            {
                "normalized_analysis_tabs": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "problem",
                            "visual_summary": "문제를 말로 제기하는 장면",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "proof",
                            "visual_summary": "제품 질감과 사용 장면을 말 없이 보여주는 장면",
                        },
                    ]
                }
            },
            {
                "script_source": "narration",
                "script_source_confidence": "high",
                "script_source_reason": "meaningful narration detected by model",
                "segments": [
                    {
                        "type": "SPEECH",
                        "start_time_sec": 0,
                        "end_time_sec": 2,
                        "text": "왜 바르면 답답한 선크림만 있을까요",
                        "confidence": "OBSERVED",
                    },
                    {
                        "type": "ON_SCREEN_TEXT",
                        "start_time_sec": 3,
                        "end_time_sec": 5,
                        "text": "끈적임 없이 산뜻하게",
                        "confidence": "OBSERVED",
                    },
                ]
            },
        )

        transcript = result["benchmark_transcript"]
        self.assertEqual(transcript["script_source"], "narration")
        self.assertEqual(transcript["script"], "왜 바르면 답답한 선크림만 있을까요")

        scenes = result["benchmark_scene_transcripts"]["scenes"]
        self.assertEqual(scenes[0]["script_source"], "narration")
        self.assertEqual(scenes[0]["script"], "왜 바르면 답답한 선크림만 있을까요")
        self.assertEqual(scenes[1]["script_source"], "scene_context")
        self.assertEqual(scenes[1]["script"], "")
        self.assertIn("말 없이 보여주는 장면", scenes[1]["visual_summary"])

    def test_builds_api_transcript_scenes_from_transcript_segments_not_analysis_scene_count(self):
        normalized = {
            "analysisVersion": "temporal.benchmark.v3",
            "normalized_analysis_tabs": {
                "structure": {
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "start_time_sec": 0.0,
                            "end_time_sec": 3.0,
                            "visual_summary": "완성 컷 훅",
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "proof_or_demo",
                            "start_time_sec": 3.0,
                            "end_time_sec": 38.0,
                            "visual_summary": "레시피 시연 전체",
                            "scene_transcript": {
                                "spoken_transcript": "",
                                "on_screen_text": [],
                                "display_script": "",
                                "transcript_availability": "NO_SPEECH_OR_TEXT",
                                "confidence": "UNAVAILABLE",
                                "notes": "",
                            },
                        },
                    ],
                },
            },
        }
        transcript = {
            "segments": [
                {
                    "index": index,
                    "start_time_sec": start,
                    "end_time_sec": end,
                    "type": "SPEECH",
                    "text": text,
                    "confidence": "OBSERVED",
                    "notes": "",
                }
                for index, (start, end, text) in enumerate(
                    [
                        (0.0, 3.0, "훅 발화"),
                        (3.0, 7.0, "레시피 소개"),
                        (7.0, 12.0, "물과 면을 넣어요"),
                        (12.0, 17.0, "면수를 버려요"),
                        (17.0, 22.0, "소스를 넣어요"),
                        (22.0, 28.0, "치즈를 넣어요"),
                        (28.0, 33.0, "김가루와 참기름"),
                        (33.0, 38.0, "완성 CTA"),
                    ],
                    1,
                )
            ],
        }

        result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
        api_scenes = result["benchmark_scene_transcripts"]["scenes"]

        self.assertGreater(len(api_scenes), len(normalized["normalized_analysis_tabs"]["structure"]["scenes"]))
        self.assertTrue(all(scene["duration_sec"] <= 8.0 for scene in api_scenes))
        for previous, current in zip(api_scenes, api_scenes[1:]):
            self.assertLessEqual(previous["end_time_sec"], current["start_time_sec"])
        self.assertEqual(api_scenes[0]["scene_role"], "hook")
        self.assertEqual(api_scenes[1]["scene_role"], "proof_or_demo")
        self.assertEqual(api_scenes[1]["visual_summary"], "레시피 시연 전체")
        self.assertIn("레시피 소개", api_scenes[1]["spoken_transcript"])

    def test_merges_overlapping_chunks_with_full_text_preferred(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 22.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.5,
                                "end_time_sec": 21.0,
                                "type": "SPEECH",
                                "text": "이 제품을 쓰면",
                                "confidence": "PARTIAL",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.0,
                                "end_time_sec": 21.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "촬영 시간 단축",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.7,
                                "end_time_sec": 23.2,
                                "type": "SPEECH",
                                "text": "이 제품을 쓰면 촬영 시간이 줄어요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 19.1,
                                "end_time_sec": 21.1,
                                "type": "ON_SCREEN_TEXT",
                                "text": "촬영 시간 단축",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["segments"][0]["type"], "SPEECH")
        self.assertEqual(payload["segments"][0]["text"], "이 제품을 쓰면 촬영 시간이 줄어요")
        self.assertEqual(payload["segments"][1]["type"], "ON_SCREEN_TEXT")
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 2)
        self.assertEqual(payload["coverage_report"]["raw_segment_count"], 4)
        self.assertEqual(payload["coverage_report"]["merged_segment_count"], 2)

    def test_merges_chunk_script_source_without_promoting_reaction_audio(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 10.0,
                    "payload": {
                        "script_source": "subtitle",
                        "script_source_confidence": "high",
                        "script_source_reason": "no meaningful narration; using on-screen text",
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 0.0,
                                "end_time_sec": 1.0,
                                "type": "SPEECH",
                                "text": "와 하하하",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                            {
                                "index": 2,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "ON_SCREEN_TEXT",
                                "text": "3초 만에 흡수되는 선크림",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=10.0,
        )

        self.assertEqual(payload["script_source"], "subtitle")
        self.assertEqual(payload["script"], "3초 만에 흡수되는 선크림")
        self.assertEqual(payload["script_source_confidence"], "high")

    def test_offsets_local_chunk_times_before_merge(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 0.5,
                                "end_time_sec": 2.0,
                                "type": "SPEECH",
                                "text": "경계 근처 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(payload["segments"][0]["start_time_sec"], 18.5)
        self.assertEqual(payload["segments"][0]["end_time_sec"], 20.0)

    def test_keeps_ambiguous_overlap_segments_instead_of_merging(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 22.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.5,
                                "end_time_sec": 21.0,
                                "type": "SPEECH",
                                "text": "가격을 먼저 보여줘요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 42.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 18.8,
                                "end_time_sec": 21.2,
                                "type": "SPEECH",
                                "text": "재료를 먼저 보여줘요",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=42.0,
        )

        self.assertEqual(len(payload["segments"]), 2)
        self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 0)

    def test_reports_failed_chunk_as_uncovered_range(self):
        payload = merge_benchmark_transcript_chunks(
            [
                {
                    "chunk_index": 1,
                    "start_time_sec": 0.0,
                    "end_time_sec": 20.0,
                    "payload": {
                        "segments": [
                            {
                                "index": 1,
                                "start_time_sec": 1.0,
                                "end_time_sec": 3.0,
                                "type": "SPEECH",
                                "text": "첫 문장",
                                "confidence": "OBSERVED",
                                "notes": "",
                            },
                        ],
                    },
                },
            ],
            duration_sec=40.0,
            failed_chunks=[
                {
                    "chunk_index": 2,
                    "start_time_sec": 18.0,
                    "end_time_sec": 40.0,
                    "status": "max_tokens",
                }
            ],
        )

        report = payload["coverage_report"]
        self.assertEqual(report["chunk_count"], 2)
        self.assertEqual(report["failed_chunk_count"], 1)
        self.assertEqual(report["uncovered_ranges"][0]["reason"], "max_tokens")


if __name__ == "__main__":
    unittest.main()
