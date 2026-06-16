from __future__ import annotations

import unittest
from unittest.mock import patch

from src.platform.benchmark.scene_script_resolution import (
    resolve_scene_display_scripts_from_transcript_evidence,
)
from src.platform.benchmark.scene_script_resolution.evidence import build_scene_script_resolution_evidence
from src.platform.benchmark.scene_script_resolution.prompt import build_scene_script_resolution_prompt
from src.platform.benchmark.scene_script_resolution.resolver import (
    _apply_field_scoped_corrections,
    _correct_spoken_transcript_with_fw_flow,
)
from src.platform.benchmark.scene_script_resolution.scene_evidence_validator import (
    SceneScriptResolutionValidationError,
    collect_scene_script_resolution_validation_errors,
    validate_scene_script_resolution,
)
from src.platform.benchmark.scene_script_resolution.sentence_units import build_sentence_units
from src.platform.benchmark.scene_script_resolution.timeline import build_full_timeline_resolutions
from src.platform.benchmark.scene_script_resolution.unit_coverage_validator import (
    build_display_unit_assignment_retry_input,
    build_sentence_assignment_retry_input,
    validate_display_unit_coverage,
    validate_unit_coverage,
)


class SceneScriptResolutionTest(unittest.TestCase):
    def test_build_sentence_units_preserves_spoken_unit_as_sentence(self):
        result = build_sentence_units(
            speech_units=[
                {
                    "unit_id": "s_011",
                    "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
                    "start_time_sec": 58.78,
                    "end_time_sec": 70.79,
                }
            ],
            display_units=[],
        )

        self.assertEqual(
            result["spoken"],
            [
                {
                    "sentence_id": "ss_001",
                    "unit_ids": ["s_011"],
                    "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
                    "start_time_sec": 58.78,
                    "end_time_sec": 70.79,
                }
            ],
        )

    def test_build_sentence_units_splits_spoken_unit_by_sentence_boundary(self):
        result = build_sentence_units(
            speech_units=[
                {
                    "unit_id": "s_011",
                    "text": "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요. 알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 운동 퍼포먼스를 높일 수 있습니다.",
                    "start_time_sec": 55.0,
                    "end_time_sec": 70.0,
                }
            ],
            display_units=[],
        )

        self.assertEqual([item["sentence_id"] for item in result["spoken"]], ["ss_001", "ss_002"])
        self.assertEqual([item["unit_ids"] for item in result["spoken"]], [["s_011"], ["s_011"]])
        self.assertEqual(
            result["spoken"][0]["text"],
            "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.",
        )
        self.assertEqual(
            result["spoken"][1]["text"],
            "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 운동 퍼포먼스를 높일 수 있습니다.",
        )
        self.assertEqual(result["spoken"][0]["start_time_sec"], 55.0)
        self.assertEqual(result["spoken"][1]["end_time_sec"], 70.0)

    def test_build_sentence_units_groups_display_units_until_sentence_boundary(self):
        result = build_sentence_units(
            speech_units=[],
            display_units=[
                {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0, "is_overlay": False},
                {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0, "is_overlay": False},
                {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0, "is_overlay": False},
                {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0, "is_overlay": False},
                {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0, "is_overlay": False},
                {"unit_id": "d_016", "text": "여러 번 옮겨야 하고", "start_time_sec": 16.0, "end_time_sec": 17.5, "is_overlay": False},
                {"unit_id": "d_017", "text": "검지 손가락은", "start_time_sec": 17.5, "end_time_sec": 18.5, "is_overlay": False},
                {"unit_id": "d_018", "text": "과장해서 사용합니다.", "start_time_sec": 18.5, "end_time_sec": 20.3, "is_overlay": False},
            ],
        )

        self.assertEqual(result["display"][0]["sentence_id"], "ds_001")
        self.assertEqual(
            result["display"][0]["unit_ids"],
            ["d_011", "d_012", "d_013", "d_014", "d_015", "d_016", "d_017", "d_018"],
        )
        self.assertTrue(result["display"][0]["text"].endswith("과장해서 사용합니다."))

    def test_unit_coverage_mixed_route_reports_unassigned_spoken_sentence_with_candidate_scenes(self):
        result = validate_unit_coverage(
            route="mixed_narration_subtitle",
            scenes=[
                {
                    "scene_number": 7,
                    "time_range": "00:55 - 01:05",
                    "start_time_sec": 55.0,
                    "end_time_sec": 65.0,
                    "spoken_sentence_ids": ["ss_010"],
                    "display_sentence_ids": [],
                },
                {
                    "scene_number": 8,
                    "time_range": "01:05 - 01:10",
                    "start_time_sec": 65.0,
                    "end_time_sec": 70.0,
                    "spoken_sentence_ids": [],
                    "display_sentence_ids": [],
                },
                {
                    "scene_number": 9,
                    "time_range": "01:10 - 01:16",
                    "start_time_sec": 70.0,
                    "end_time_sec": 76.0,
                    "spoken_sentence_ids": ["ss_012"],
                    "display_sentence_ids": [],
                },
            ],
            sentence_units={
                "spoken": [
                    {"sentence_id": "ss_010", "text": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.", "start_time_sec": 51.0, "end_time_sec": 59.0},
                    {"sentence_id": "ss_011", "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.", "start_time_sec": 58.78, "end_time_sec": 70.79},
                    {"sentence_id": "ss_012", "text": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.", "start_time_sec": 70.95, "end_time_sec": 75.87},
                ],
                "display": [],
            },
        )

        self.assertEqual(result["primary_field"], "spoken")
        self.assertEqual(result["unassigned_sentences"][0]["sentence_id"], "ss_011")
        self.assertEqual(result["unassigned_sentences"][0]["candidate_scene_numbers"], [7, 8, 9])

    def test_unit_coverage_subtitle_dominant_reports_display_not_spoken_as_primary(self):
        result = validate_unit_coverage(
            route="subtitle_dominant",
            scenes=[
                {
                    "scene_number": 1,
                    "time_range": "00:00 - 00:05",
                    "start_time_sec": 0.0,
                    "end_time_sec": 5.0,
                    "spoken_sentence_ids": [],
                    "display_sentence_ids": [],
                }
            ],
            sentence_units={
                "spoken": [
                    {"sentence_id": "ss_001", "text": "짧은 소리", "start_time_sec": 0.5, "end_time_sec": 1.0}
                ],
                "display": [
                    {"sentence_id": "ds_001", "text": "자막으로 진행되는 영상입니다.", "start_time_sec": 0.0, "end_time_sec": 4.0}
                ],
            },
        )

        self.assertEqual(result["primary_field"], "display")
        self.assertEqual([item["sentence_id"] for item in result["unassigned_sentences"]], ["ds_001"])

    def test_display_unit_coverage_finds_missing_units_in_mixed_route(self):
        coverage = validate_display_unit_coverage(
            route="mixed_narration_subtitle",
            scenes=[
                {
                    "scene_number": 2,
                    "time_range": "00:05 - 00:15",
                    "start_time_sec": 5.0,
                    "end_time_sec": 15.0,
                    "display_unit_ids": ["d_007", "d_008", "d_009", "d_010"],
                    "spoken_transcript": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선제압하는 담당입니다.",
                },
                {
                    "scene_number": 3,
                    "time_range": "00:15 - 00:25",
                    "start_time_sec": 15.0,
                    "end_time_sec": 25.0,
                    "display_unit_ids": ["d_015"],
                    "spoken_transcript": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여있을 때 자석은 한 번이 아니라 여러 번 옮겨야 하고",
                },
            ],
            display_units=[
                {"unit_id": "d_007", "text": "연출 담당", "start_time_sec": 5.0, "end_time_sec": 6.0},
                {"unit_id": "d_008", "text": "전술 자석판을 꺼내 펼쳐서", "start_time_sec": 6.0, "end_time_sec": 7.5},
                {"unit_id": "d_009", "text": "행동으로 기선 제압하는", "start_time_sec": 7.5, "end_time_sec": 9.0},
                {"unit_id": "d_010", "text": "담당입니다.", "start_time_sec": 9.0, "end_time_sec": 10.0},
                {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0},
                {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0},
                {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0},
                {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0},
                {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0},
            ],
            display_sentence_units=[
                {
                    "sentence_id": "ds_002",
                    "unit_ids": ["d_011", "d_012", "d_013", "d_014", "d_015"],
                    "text": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여 있을 때 자석은 한 번이 아니라",
                    "start_time_sec": 10.0,
                    "end_time_sec": 16.0,
                }
            ],
        )

        self.assertTrue(coverage["has_failures"])
        self.assertEqual(
            [item["unit_id"] for item in coverage["missing_units"]],
            ["d_011", "d_012", "d_013", "d_014"],
        )
        self.assertEqual(coverage["affected_scene_numbers"], [2, 3])

    def test_display_unit_assignment_retry_input_keeps_scene_assignment_with_llm(self):
        retry_input = build_display_unit_assignment_retry_input(
            route="mixed_narration_subtitle",
            scenes=[
                {
                    "scene_number": 2,
                    "time_range": "00:05 - 00:15",
                    "start_time_sec": 5.0,
                    "end_time_sec": 15.0,
                    "spoken_transcript": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선제압하는 담당입니다.",
                    "display_unit_ids": ["d_007", "d_008", "d_009", "d_010"],
                    "display_script": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선 제압하는 담당입니다.",
                },
                {
                    "scene_number": 3,
                    "time_range": "00:15 - 00:25",
                    "start_time_sec": 15.0,
                    "end_time_sec": 25.0,
                    "spoken_transcript": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여있을 때 자석은 한 번이 아니라 여러 번 옮겨야 하고",
                    "display_unit_ids": ["d_015"],
                    "display_script": "자석은 한 번이 아니라",
                },
            ],
            display_units=[
                {"unit_id": "d_007", "text": "연출 담당", "start_time_sec": 5.0, "end_time_sec": 6.0},
                {"unit_id": "d_008", "text": "전술 자석판을 꺼내 펼쳐서", "start_time_sec": 6.0, "end_time_sec": 7.5},
                {"unit_id": "d_009", "text": "행동으로 기선 제압하는", "start_time_sec": 7.5, "end_time_sec": 9.0},
                {"unit_id": "d_010", "text": "담당입니다.", "start_time_sec": 9.0, "end_time_sec": 10.0},
                {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0},
                {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0},
                {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0},
                {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0},
                {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0},
            ],
            display_sentence_units=[
                {
                    "sentence_id": "ds_002",
                    "unit_ids": ["d_011", "d_012", "d_013", "d_014", "d_015"],
                    "text": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여 있을 때 자석은 한 번이 아니라",
                    "start_time_sec": 10.0,
                    "end_time_sec": 16.0,
                }
            ],
            coverage={
                "missing_units": [
                    {"unit_id": "d_011", "candidate_scene_numbers": [2, 3]},
                    {"unit_id": "d_012", "candidate_scene_numbers": [2, 3]},
                    {"unit_id": "d_013", "candidate_scene_numbers": [2, 3]},
                    {"unit_id": "d_014", "candidate_scene_numbers": [2, 3]},
                ],
                "affected_scene_numbers": [2, 3],
            },
        )

        self.assertEqual(retry_input["primary_field"], "display")
        self.assertEqual([scene["scene_number"] for scene in retry_input["candidate_scenes"]], [2, 3])
        self.assertEqual(
            retry_input["candidate_scenes"][0]["current_display_unit_ids"],
            ["d_007", "d_008", "d_009", "d_010"],
        )
        self.assertEqual(
            [unit["unit_id"] for unit in retry_input["display_units"][:4]],
            ["d_011", "d_012", "d_013", "d_014"],
        )
        self.assertIn("server only validates ids", retry_input["rules"][0])

    def test_build_sentence_assignment_retry_input_includes_current_and_unassigned_sentences(self):
        retry_input = build_sentence_assignment_retry_input(
            route="mixed_narration_subtitle",
            primary_field="spoken",
            scenes=[
                {"scene_number": 7, "time_range": "00:55 - 01:05", "spoken_sentence_ids": ["ss_010"]},
                {"scene_number": 8, "time_range": "01:05 - 01:10", "spoken_sentence_ids": []},
                {"scene_number": 9, "time_range": "01:10 - 01:16", "spoken_sentence_ids": ["ss_012"]},
            ],
            sentence_units={
                "spoken": [
                    {"sentence_id": "ss_010", "text": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."},
                    {"sentence_id": "ss_011", "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다."},
                    {"sentence_id": "ss_012", "text": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."},
                ],
                "display": [],
            },
            unassigned_sentences=[
                {"field": "spoken", "sentence_id": "ss_011", "candidate_scene_numbers": [7, 8, 9]}
            ],
        )

        self.assertEqual(retry_input["route"], "mixed_narration_subtitle")
        self.assertEqual(retry_input["primary_field"], "spoken")
        self.assertEqual([scene["scene_number"] for scene in retry_input["candidate_scenes"]], [7, 8, 9])
        self.assertEqual(retry_input["candidate_scenes"][1]["current_sentences"], [])
        self.assertEqual(retry_input["unassigned_sentences"][0]["sentence_id"], "ss_011")

    def test_mixed_route_coverage_retry_assigns_unassigned_spoken_sentence_to_one_scene(self):
        normalized_payload = _normalized_payload(
            [
                _scene(7, 55.0, 65.0, "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."),
                _scene(8, 65.0, 70.0, ""),
                _scene(9, 70.0, 76.0, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 51.0, 59.0, "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."),
                _segment(
                    2,
                    "SPEECH",
                    58.78,
                    70.79,
                    "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
                ),
                _segment(3, "SPEECH", 70.95, 75.87, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
            ]
        )
        transcript_payload["pipeline_route"] = "mixed_narration_subtitle"

        def generate_resolution(evidence):
            if evidence.get("sentence_assignment_retry"):
                return {
                    "version": "scene_script_resolution.v1",
                    "scenes": [
                        {"scene_number": 7, "spoken_sentence_ids": ["ss_001"], "display_sentence_ids": [], "spoken_transcript": "", "display_script": "", "reason": "문장 유지", "confidence": "OBSERVED"},
                        {"scene_number": 8, "spoken_sentence_ids": ["ss_002"], "display_sentence_ids": [], "spoken_transcript": "", "display_script": "", "reason": "누락 문장 배정", "confidence": "OBSERVED"},
                        {"scene_number": 9, "spoken_sentence_ids": ["ss_003"], "display_sentence_ids": [], "spoken_transcript": "", "display_script": "", "reason": "문장 유지", "confidence": "OBSERVED"},
                    ],
                }
            return {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 7,
                        "spoken_transcript": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.",
                        "spoken_unit_ids": ["s_001"],
                        "display_script": "",
                        "display_unit_ids": [],
                        "reason": "초기 배정",
                        "confidence": "OBSERVED",
                    },
                    {
                        "scene_number": 8,
                        "spoken_transcript": "",
                        "spoken_unit_ids": [],
                        "display_script": "",
                        "display_unit_ids": [],
                        "reason": "초기 배정 누락",
                        "confidence": "OBSERVED",
                    },
                    {
                        "scene_number": 9,
                        "spoken_transcript": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.",
                        "spoken_unit_ids": ["s_003"],
                        "display_script": "",
                        "display_unit_ids": [],
                        "reason": "초기 배정",
                        "confidence": "OBSERVED",
                    },
                ],
            }

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=generate_resolution,
        )

        api_scenes = {
            scene["scene_number"]: scene
            for scene in resolved["benchmark_scene_transcripts"]["scenes"]
        }
        self.assertEqual(api_scenes[8]["spoken_sentence_ids"], ["ss_002"])
        self.assertEqual(api_scenes[8]["spoken_unit_ids"], ["s_002"])
        self.assertIn("알파 스위치로", api_scenes[8]["spoken_transcript"])
        trace = resolved["benchmark_transcript_unit_trace"]
        self.assertEqual(trace["primary_field"], "spoken")
        self.assertEqual(trace["retry_inputs"][0]["unassigned_sentences"][0]["sentence_id"], "ss_002")
        self.assertEqual(trace["unassigned_sentences"], [])

    def test_mixed_route_spoken_layout_repair_moves_second_sentence_to_empty_scene(self):
        normalized_payload = _normalized_payload(
            [
                _scene(7, 55.0, 65.0, "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."),
                _scene(8, 65.0, 70.0, ""),
                _scene(9, 70.0, 76.0, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(
                    1,
                    "SPEECH",
                    55.0,
                    70.0,
                    "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요. 알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 운동 퍼포먼스를 높일 수 있습니다.",
                ),
                _segment(2, "SPEECH", 70.5, 76.0, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
                _segment(3, "ON_SCREEN_TEXT", 55.0, 60.0, "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."),
                _segment(4, "ON_SCREEN_TEXT", 65.0, 70.0, "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 운동 퍼포먼스를 높일 수 있습니다."),
                _segment(5, "ON_SCREEN_TEXT", 70.5, 76.0, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
            ]
        )
        transcript_payload["pipeline_route"] = "mixed_narration_subtitle"

        def generate_resolution(evidence):
            if evidence.get("display_unit_assignment_retry"):
                return {
                    "version": "scene_script_resolution.v1",
                    "scenes": [
                        {
                            "scene_number": 7,
                            "spoken_transcript": "",
                            "spoken_unit_ids": [],
                            "display_script": "",
                            "display_unit_ids": ["d_001"],
                            "reason": "자막 유지",
                            "confidence": "OBSERVED",
                        },
                        {
                            "scene_number": 8,
                            "spoken_transcript": "",
                            "spoken_unit_ids": [],
                            "display_script": "",
                            "display_unit_ids": ["d_002"],
                            "reason": "나레이션 보정 결과와 같은 흐름에 자막 배정",
                            "confidence": "OBSERVED",
                        },
                        {
                            "scene_number": 9,
                            "spoken_transcript": "",
                            "spoken_unit_ids": [],
                            "display_script": "",
                            "display_unit_ids": ["d_003"],
                            "reason": "자막 유지",
                            "confidence": "OBSERVED",
                        },
                    ],
                }
            return {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 7,
                        "spoken_transcript": "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요. 알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 운동 퍼포먼스를 높일 수 있습니다.",
                        "spoken_unit_ids": ["s_001"],
                        "display_script": "쉽게 피곤하고 활력이 감소하고 자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.",
                        "display_unit_ids": ["d_001"],
                        "reason": "초기 배정",
                        "confidence": "OBSERVED",
                    },
                    {
                        "scene_number": 8,
                        "spoken_transcript": "",
                        "spoken_unit_ids": [],
                        "display_script": "",
                        "display_unit_ids": [],
                        "reason": "초기 빈 씬",
                        "confidence": "PARTIAL",
                    },
                    {
                        "scene_number": 9,
                        "spoken_transcript": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.",
                        "spoken_unit_ids": ["s_002"],
                        "display_script": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.",
                        "display_unit_ids": ["d_003"],
                        "reason": "초기 배정",
                        "confidence": "OBSERVED",
                    },
                ],
            }

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=generate_resolution,
        )

        api_scenes = {
            scene["scene_number"]: scene
            for scene in resolved["benchmark_scene_transcripts"]["scenes"]
        }
        self.assertEqual(api_scenes[7]["spoken_sentence_ids"], ["ss_001"])
        self.assertEqual(api_scenes[8]["spoken_sentence_ids"], ["ss_002"])
        self.assertIn("쉽게 피곤하고", api_scenes[7]["spoken_transcript"])
        self.assertNotIn("알파 스위치로", api_scenes[7]["spoken_transcript"])
        self.assertIn("알파 스위치로", api_scenes[8]["spoken_transcript"])
        self.assertEqual(api_scenes[8]["display_unit_ids"], ["d_002"])
        self.assertIn("알파 스위치로", api_scenes[8]["display_script"])
        trace = resolved["benchmark_transcript_unit_trace"]
        self.assertEqual(trace["scene_assignments"][1]["spoken_sentence_ids"], ["ss_002"])
        self.assertEqual(trace["display_retry_inputs"][0]["missing_units"][0]["unit_id"], "d_002")

    def test_applies_llm_resolution_to_structure_and_api_scene_transcripts(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 8.0, "첫 문장 두 번째 문장 첫 문장 두 번째 문장"),
                _scene(2, 8.0, 14.0, "다음 장면 문장"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 4.0, "첫 문장 두 번째 문장"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 4.0, "첫 문장"),
                _segment(3, "ON_SCREEN_TEXT", 4.0, 8.0, "두 번째 문장"),
                _segment(4, "SPEECH", 8.0, 14.0, "다음 장면 문장"),
            ]
        )

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "첫 문장 두 번째 문장",
                        "display_script": "첫 문장 두 번째 문장",
                        "reason": "나레이션과 자막을 각각 정리",
                        "confidence": "OBSERVED",
                    },
                    {
                        "scene_number": 2,
                        "spoken_transcript": "다음 장면 문장",
                        "display_script": "",
                        "reason": "나레이션 중심 장면",
                        "confidence": "OBSERVED",
                    },
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["display_script"], "첫 문장 두 번째 문장")
        self.assertEqual(scene_transcript["spoken_transcript"], "첫 문장 두 번째 문장")
        self.assertFalse(scene_transcript["spoken_transcript_inference"])
        self.assertEqual(scene_transcript["spoken_transcript_inference_reason"], "")
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])
        self.assertEqual(scene_transcript["spoken_transcript_inaccurate_reason"], "")
        self.assertNotIn("display_script_source", scene_transcript)
        self.assertNotIn("script_source", scene_transcript)
        self.assertNotIn("script_source_reason", scene_transcript)
        self.assertIn("나레이션/자막 evidence 기반 문장 정리", scene_transcript["notes"])

        second_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_transcript"]
        self.assertEqual(second_transcript["spoken_transcript"], "다음 장면 문장")
        self.assertEqual(second_transcript["display_script"], "")

        api_scene = resolved["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(api_scene["display_script"], "첫 문장 두 번째 문장")
        self.assertNotIn("display_script_source", api_scene)
        debug = resolved["scene_script_resolution_debug"]
        self.assertEqual(debug["last_llm_response"]["scenes"][0]["spoken_transcript"], "첫 문장 두 번째 문장")
        self.assertEqual(debug["llm_response_history"][0]["attempt"], 1)
        self.assertFalse(debug["llm_response_history"][0]["inference_mode"])
        self.assertEqual(
            debug["llm_response_history"][0]["scenes"][0]["display_script"],
            "첫 문장 두 번째 문장",
        )
        self.assertEqual(debug["unit_catalog"]["display_units"][0]["unit_id"], "d_001")
        self.assertEqual(debug["unit_catalog"]["display_units"][0]["text"], "첫 문장")
        self.assertEqual(debug["unit_catalog"]["speech_units"][0]["unit_id"], "s_001")
        self.assertEqual(debug["unit_catalog"]["speech_units"][0]["text"], "첫 문장 두 번째 문장")
        self.assertEqual(debug["validation_failures"], [])

    def test_evidence_builds_server_owned_unit_ids(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 3.0, "첫 장면"),
                _scene(2, 3.0, 6.0, "둘째 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 1.0, "첫 발화"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 1.0, "첫 자막"),
                _segment(3, "SPEECH", 3.0, 4.0, "둘째 발화"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _fw_word(1, "첫", 0.0, 0.2),
            _fw_word(2, "발화", 0.2, 0.5),
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        self.assertEqual([unit["unit_id"] for unit in evidence["speech_units"]], ["s_001", "s_002"])
        self.assertEqual([unit["unit_id"] for unit in evidence["display_units"]], ["d_001"])
        self.assertEqual([unit["unit_id"] for unit in evidence["fw_word_units"]], ["w_001", "w_002"])
        self.assertEqual(evidence["scenes"][0]["spoken_unit_candidates"][0]["unit_id"], "s_001")
        self.assertEqual(evidence["scenes"][0]["display_unit_candidates"][0]["unit_id"], "d_001")

    def test_near_timed_spoken_and_display_units_share_scene_candidate(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 5.0, "첫 장면"),
                _scene(2, 5.0, 10.0, "둘째 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 4.7, 6.1, "본인이 빵꾸냈겠지."),
                _segment(2, "ON_SCREEN_TEXT", 4.8, 6.0, "본인이 빵꾸냈겠지"),
            ]
        )

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        spoken_unit = evidence["speech_units"][0]
        display_unit = evidence["display_units"][0]
        self.assertEqual(spoken_unit["preferred_scene_number"], display_unit["preferred_scene_number"])
        preferred_scene = spoken_unit["preferred_scene_number"]
        scene = next(item for item in evidence["scenes"] if item["scene_number"] == preferred_scene)
        self.assertIn("s_001", [unit["unit_id"] for unit in scene["spoken_unit_candidates"]])
        self.assertIn("d_001", [unit["unit_id"] for unit in scene["display_unit_candidates"]])

    def test_resolution_unit_ids_are_preserved_in_structure_and_api_scene_transcripts(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 4.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 2.0, "실제 발화"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 2.0, "실제 자막"),
            ]
        )

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "실제 발화",
                        "spoken_unit_ids": ["s_001"],
                        "display_script": "실제 자막",
                        "display_unit_ids": ["d_001"],
                        "reason": "unit 기반 정리",
                        "confidence": "OBSERVED",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_unit_ids"], ["s_001"])
        self.assertEqual(scene_transcript["display_unit_ids"], ["d_001"])
        api_scene = resolved["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(api_scene["spoken_unit_ids"], ["s_001"])
        self.assertEqual(api_scene["display_unit_ids"], ["d_001"])

    def test_rejects_duplicate_unit_ownership_across_scenes(self):
        evidence = {
            "scenes": [
                {
                    "scene_number": 1,
                    "speech_full_text": "반복 발화",
                    "speech_candidates": [{"text": "반복 발화"}],
                    "spoken_unit_candidates": [{"unit_id": "s_001", "text": "반복 발화"}],
                    "subtitle_full_text": "",
                    "subtitle_candidates": [],
                    "display_unit_candidates": [],
                    "speech_presence_signal": {"present": False},
                },
                {
                    "scene_number": 2,
                    "speech_full_text": "반복 발화",
                    "speech_candidates": [{"text": "반복 발화"}],
                    "spoken_unit_candidates": [{"unit_id": "s_001", "text": "반복 발화"}],
                    "subtitle_full_text": "",
                    "subtitle_candidates": [],
                    "display_unit_candidates": [],
                    "speech_presence_signal": {"present": False},
                },
            ]
        }
        response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "반복 발화",
                    "spoken_unit_ids": ["s_001"],
                    "display_script": "",
                    "display_unit_ids": [],
                    "reason": "",
                    "confidence": "OBSERVED",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "반복 발화",
                    "spoken_unit_ids": ["s_001"],
                    "display_script": "",
                    "display_unit_ids": [],
                    "reason": "",
                    "confidence": "OBSERVED",
                },
            ],
        }

        with self.assertRaises(SceneScriptResolutionValidationError):
            validate_scene_script_resolution(response_payload=response, evidence=evidence)

    def test_rejects_text_outside_selected_unit_ids(self):
        evidence = {
            "scenes": [
                {
                    "scene_number": 1,
                    "speech_full_text": "선택 발화 추가 발화",
                    "speech_candidates": [{"text": "선택 발화"}, {"text": "추가 발화"}],
                    "spoken_unit_candidates": [
                        {"unit_id": "s_001", "text": "선택 발화"},
                        {"unit_id": "s_002", "text": "추가 발화"},
                    ],
                    "subtitle_full_text": "",
                    "subtitle_candidates": [],
                    "display_unit_candidates": [],
                    "speech_presence_signal": {"present": False},
                }
            ]
        }
        response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "선택 발화 추가 발화",
                    "spoken_unit_ids": ["s_001"],
                    "display_script": "",
                    "display_unit_ids": [],
                    "reason": "",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with self.assertRaises(SceneScriptResolutionValidationError):
            validate_scene_script_resolution(response_payload=response, evidence=evidence)

    def test_allows_existing_display_unit_outside_scene_candidates(self):
        evidence = {
            "display_units": [
                {"unit_id": "d_023", "text": "소리로 기선제압하는"},
                {"unit_id": "d_024", "text": "담당입니다."},
            ],
            "scenes": [
                {
                    "scene_number": 3,
                    "speech_full_text": "",
                    "speech_candidates": [],
                    "spoken_unit_candidates": [],
                    "subtitle_full_text": "소리로 기선제압하는 담당입니다.",
                    "subtitle_candidates": [{"text": "소리로 기선제압하는"}, {"text": "담당입니다."}],
                    "display_unit_candidates": [{"unit_id": "d_023", "text": "소리로 기선제압하는"}],
                    "speech_presence_signal": {"present": False},
                }
            ],
        }
        response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 3,
                    "spoken_transcript": "",
                    "spoken_unit_ids": [],
                    "display_script": "소리로 기선제압하는 담당입니다.",
                    "display_unit_ids": ["d_023", "d_024"],
                    "reason": "",
                    "confidence": "OBSERVED",
                }
            ],
        }

        result = validate_scene_script_resolution(response_payload=response, evidence=evidence)

        self.assertEqual(result[3]["display_unit_ids"], ["d_023", "d_024"])

    def test_validation_error_marks_display_field(self):
        evidence = {
            "scenes": [
                {
                    "scene_number": 1,
                    "speech_full_text": "",
                    "speech_candidates": [],
                    "spoken_unit_candidates": [],
                    "subtitle_full_text": "",
                    "subtitle_candidates": [],
                    "display_unit_candidates": [],
                    "speech_presence_signal": {"present": False},
                }
            ]
        }
        response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "",
                    "spoken_unit_ids": [],
                    "display_script": "근거 없는 자막",
                    "display_unit_ids": [],
                    "reason": "",
                    "confidence": "PARTIAL",
                }
            ],
        }

        errors = collect_scene_script_resolution_validation_errors(response_payload=response, evidence=evidence)

        self.assertEqual(errors[0].field, "display")
        self.assertEqual(errors[0].snapshot["field"], "display")

    def test_rejects_spoken_unit_ids_with_empty_spoken_transcript(self):
        evidence = {
            "speech_units": [{"unit_id": "s_012", "text": "쉽게 피곤하고 활력이 감소하고"}],
            "scenes": [
                {
                    "scene_number": 8,
                    "speech_full_text": "쉽게 피곤하고 활력이 감소하고",
                    "speech_candidates": [{"text": "쉽게 피곤하고 활력이 감소하고"}],
                    "spoken_unit_candidates": [{"unit_id": "s_012", "text": "쉽게 피곤하고 활력이 감소하고"}],
                    "subtitle_full_text": "",
                    "subtitle_candidates": [],
                    "display_unit_candidates": [],
                    "speech_presence_signal": {"present": False},
                }
            ],
        }
        response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 8,
                    "spoken_transcript": "",
                    "spoken_unit_ids": ["s_012"],
                    "display_script": "",
                    "display_unit_ids": [],
                    "reason": "",
                    "confidence": "PARTIAL",
                }
            ],
        }

        with self.assertRaises(SceneScriptResolutionValidationError) as raised:
            validate_scene_script_resolution(response_payload=response, evidence=evidence)

        self.assertEqual(raised.exception.field, "spoken")

    def test_display_scoped_correction_does_not_overwrite_valid_spoken(self):
        normalized_payload = _normalized_payload([_scene(6, 42.0, 48.0, "복면 담당")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 42.0, 45.0, "특히 선수 출신이 착용하면 위화감은 배가 됩니다."),
                _segment(2, "SPEECH", 45.0, 48.0, "필수 연출로는 몸풀 때 말하지 않기 가볍게 패스만 주고받기"),
                _segment(3, "ON_SCREEN_TEXT", 42.0, 48.0, "특히 선수 출신이 착용하면 위화감은 배가 됩니다."),
            ]
        )
        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )
        original_spoken = (
            "특히 선수 출신이 착용하면 위화감은 배가 됩니다. "
            "필수 연출로는 몸풀 때 말하지 않기 가볍게 패스만 주고받기"
        )
        resolutions = {
            6: {
                "spoken_transcript": original_spoken,
                "spoken_unit_ids": ["s_001", "s_002"],
                "display_script": "근거 없는 표시 자막",
                "display_unit_ids": [],
                "confidence": "OBSERVED",
            }
        }

        _apply_field_scoped_corrections(
            resolutions=resolutions,
            evidence=evidence,
            spoken_scene_numbers=set(),
            display_scene_numbers={6},
        )

        self.assertEqual(resolutions[6]["spoken_transcript"], original_spoken)
        self.assertEqual(resolutions[6]["spoken_unit_ids"], ["s_001", "s_002"])

    def test_display_coverage_retry_does_not_overwrite_valid_spoken_assignment(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 10.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 10.0, "정확한 나레이션 문장입니다."),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 5.0, "첫 자막"),
                _segment(3, "ON_SCREEN_TEXT", 5.0, 10.0, "둘째 자막"),
            ]
        )
        transcript_payload["pipeline_route"] = "mixed_narration_subtitle"

        def generate_resolution(evidence):
            if evidence.get("display_unit_assignment_retry"):
                return {
                    "version": "scene_script_resolution.v1",
                    "scenes": [
                        {
                            "scene_number": 1,
                            "spoken_transcript": "덮으면 안 되는 나레이션",
                            "spoken_unit_ids": [],
                            "display_unit_ids": ["d_001", "d_002"],
                            "display_script": "",
                            "reason": "display coverage retry",
                            "confidence": "OBSERVED",
                        }
                    ],
                }
            return {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "정확한 나레이션 문장입니다.",
                        "spoken_unit_ids": ["s_001"],
                        "display_script": "첫 자막",
                        "display_unit_ids": ["d_001"],
                        "reason": "initial mixed assignment",
                        "confidence": "OBSERVED",
                    }
                ],
            }

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=generate_resolution,
        )

        api_scene = resolved["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(api_scene["spoken_transcript"], "정확한 나레이션 문장입니다.")
        self.assertEqual(api_scene["spoken_unit_ids"], ["s_001"])
        self.assertEqual(api_scene["display_script"], "첫 자막 둘째 자막")
        self.assertEqual(api_scene["display_unit_ids"], ["d_001", "d_002"])
        self.assertNotIn("덮으면 안 되는", api_scene["spoken_transcript"])

        trace = resolved["benchmark_transcript_unit_trace"]
        self.assertEqual(trace["display_retry_inputs"][0]["missing_units"][0]["unit_id"], "d_002")

    def test_subtitle_dominant_uses_subtitle_timeline_without_spoken_inference(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 6.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [_segment(1, "ON_SCREEN_TEXT", 0.0, 6.0, "화면 자막만 있는 장면")]
        )

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "없는 나레이션",
                        "display_script": "화면 자막만 있는 장면",
                        "reason": "speech evidence 없이 나레이션 생성",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertEqual(scene_transcript["display_script"], "화면 자막만 있는 장면")

    def test_subtitle_dominant_does_not_promote_subtitle_to_spoken_even_with_speech_presence(self):
        normalized_payload = _normalized_payload([_scene(1, 20.0, 28.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [_segment(1, "ON_SCREEN_TEXT", 20.0, 28.0, "제가 입은 실물 핏은 다음 릴스에서 확인하세요")]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(
                1,
                "SPEECH",
                0.0,
                28.0,
                "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다 제가 입은 실물 핏은 다음",
            )
        ]

        def _resolve(evidence):
            scene = evidence["scenes"][0]
            signal = scene["speech_presence_signal"]
            self.assertTrue(signal["present"])
            self.assertEqual(signal["source"], "faster_whisper")
            self.assertFalse(signal["wording_trusted"])
            self.assertEqual(signal["scope"], "video_wide")
            return {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "제가 입은 실물 핏은 다음 릴스에서 확인하세요",
                        "display_script": "제가 입은 실물 핏은 다음 릴스에서 확인하세요",
                        "reason": "FW는 발화 존재만 확인하고 문구는 화면 자막에서 사용",
                        "confidence": "OBSERVED",
                    }
                ],
            }

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=_resolve,
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertEqual(scene_transcript["display_script"], "제가 입은 실물 핏은 다음 릴스에서 확인하세요")

    def test_subtitle_dominant_keeps_decorative_subtitle_out_of_spoken(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 2.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [_segment(1, "ON_SCREEN_TEXT", 0.0, 2.0, "두구두구두구두구")]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(
                1,
                "SPEECH",
                0.0,
                28.0,
                "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다",
            )
        ]

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "두구두구두구두구",
                        "display_script": "두구두구두구두구",
                        "reason": "FW 발화 존재만 보고 화면 자막을 spoken으로 승격",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertEqual(scene_transcript["display_script"], "두구두구두구두구")

    def test_faster_whisper_word_evidence_uses_midpoint_for_scene_assignment(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 2.0, "첫 화면"),
                _scene(2, 2.0, 5.0, "둘째 화면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "ON_SCREEN_TEXT", 0.0, 2.0, "두구두구두구두구"),
                _segment(2, "ON_SCREEN_TEXT", 2.0, 5.0, "2가지만 알면 손해 안 봄"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 1.81, 2.47, "유니클로"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(2, "SPEECH", 2.48, 2.9, "감사제"),
                "notes": "faster-whisper-word",
            },
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        first_signal = evidence["scenes"][0]["speech_presence_signal"]
        second_signal = evidence["scenes"][1]["speech_presence_signal"]
        self.assertTrue(evidence["scenes"][0]["speech_confirmation_has_word_timing"])
        self.assertTrue(evidence["scenes"][1]["speech_confirmation_has_word_timing"])
        self.assertFalse(first_signal["present"])
        self.assertEqual(first_signal["scope"], "none")
        self.assertTrue(second_signal["present"])
        self.assertEqual(second_signal["scope"], "scene_local")
        self.assertEqual([candidate["text"] for candidate in second_signal["candidates"]], ["유니클로", "감사제"])

    def test_faster_whisper_word_evidence_keeps_trailing_boundary_words_with_previous_scene(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 2.0, 4.0, "앞 장면"),
                _scene(2, 4.0, 7.0, "뒤 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "ON_SCREEN_TEXT", 2.0, 4.0, "앞 자막"),
                _segment(2, "ON_SCREEN_TEXT", 4.0, 7.0, "뒤 자막"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 3.75, 4.11, "손해"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(2, "SPEECH", 4.11, 4.19, "안"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(3, "SPEECH", 4.19, 4.47, "봅니다."),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(4, "SPEECH", 4.55, 5.07, "최종"),
                "notes": "faster-whisper-word",
            },
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        first_candidates = [
            candidate["text"]
            for candidate in evidence["scenes"][0]["speech_presence_signal"]["candidates"]
        ]
        second_candidates = [
            candidate["text"]
            for candidate in evidence["scenes"][1]["speech_presence_signal"]["candidates"]
        ]
        self.assertEqual(first_candidates, ["손해", "안", "봅니다."])
        self.assertEqual(second_candidates, ["안", "봅니다.", "최종"])

    def test_faster_whisper_word_evidence_keeps_crossing_product_name_with_previous_scene(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 2.0, 8.0, "앞 장면"),
                _scene(2, 8.0, 12.0, "뒤 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "ON_SCREEN_TEXT", 2.0, 8.0, "첫번째 바로 해링턴 재킷"),
                _segment(2, "ON_SCREEN_TEXT", 8.0, 12.0, "다음 자막"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 7.03, 7.29, "첫"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(2, "SPEECH", 7.29, 7.49, "번째,"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(3, "SPEECH", 7.57, 7.95, "바로"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(4, "SPEECH", 7.95, 8.31, "헤링터"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(5, "SPEECH", 8.31, 8.59, "자켓."),
                "notes": "faster-whisper-word",
            },
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        first_candidates = [
            candidate["text"]
            for candidate in evidence["scenes"][0]["speech_presence_signal"]["candidates"]
        ]
        self.assertEqual(first_candidates, ["첫", "번째,", "바로", "헤링터", "자켓."])

    def test_rejects_spoken_transcript_without_scene_local_word_timing_confirmation(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 2.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 2.0, "두구두구두구두구"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 2.0, "두구두구두구두구"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 1.81, 2.47, "유니클로"),
                "notes": "faster-whisper-word",
            }
        ]

        with self.assertRaises(SceneScriptResolutionValidationError) as raised:
            validate_scene_script_resolution(
                response_payload={
                    "version": "scene_script_resolution.v1",
                    "scenes": [
                        {
                            "scene_number": 1,
                            "spoken_transcript": "두구두구두구두구",
                            "display_script": "두구두구두구두구",
                            "reason": "FW local 근거 없는 나레이션",
                            "confidence": "PARTIAL",
                        }
                    ],
                },
                evidence=build_scene_script_resolution_evidence(
                    normalized_payload=normalized_payload,
                    transcript_payload=transcript_payload,
                ),
            )

        self.assertIn("scene-local speech confirmation", str(raised.exception))

    def test_scene_local_faster_whisper_evidence_keeps_forty_candidates(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 20.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload([_segment(1, "ON_SCREEN_TEXT", 0.0, 20.0, "화면 자막")])
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(index, "SPEECH", index * 0.4, index * 0.4 + 0.2, f"단어{index}"),
                "notes": "faster-whisper-word",
            }
            for index in range(45)
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        candidates = evidence["scenes"][0]["speech_presence_signal"]["candidates"]
        self.assertEqual(len(candidates), 40)
        self.assertEqual(candidates[0]["text"], "단어0")
        self.assertEqual(candidates[-1]["text"], "단어39")

    def test_falls_back_when_gemini_speech_contains_tail_not_supported_by_recognition_flow(self):
        normalized_payload = _normalized_payload([_scene(1, 16.0, 24.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(
                    1,
                    "SPEECH",
                    16.0,
                    24.0,
                    "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                ),
                _segment(2, "ON_SCREEN_TEXT", 16.0, 24.0, "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(
                1,
                "SPEECH",
                0.0,
                28.0,
                "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요 아 그리고 제가 입은 실물 핏은 다음",
            )
        ]

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                        "display_script": "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)",
                        "reason": "Gemini speech에 들어온 화면 자막 꼬리를 그대로 사용",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "기존 문장")
        self.assertEqual(scene_transcript["display_script"], "기존 문장")

    def test_validation_error_contains_debug_snapshot(self):
        normalized_payload = _normalized_payload([_scene(1, 16.0, 24.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(
                    1,
                    "SPEECH",
                    16.0,
                    24.0,
                    "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                ),
                _segment(2, "ON_SCREEN_TEXT", 16.0, 24.0, "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(
                1,
                "SPEECH",
                0.0,
                28.0,
                "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요",
            )
        ]
        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        with self.assertRaises(SceneScriptResolutionValidationError) as context:
            validate_scene_script_resolution(
                response_payload={
                    "version": "scene_script_resolution.v1",
                    "scenes": [
                        {
                            "scene_number": 1,
                            "spoken_transcript": "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                            "display_script": "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)",
                            "reason": "화면 자막 꼬리를 spoken에 포함",
                            "confidence": "PARTIAL",
                        }
                    ],
                },
                evidence=evidence,
            )

        snapshot = context.exception.snapshot
        self.assertEqual(snapshot["scene_number"], 1)
        self.assertIn("spoken_transcript", str(context.exception))
        self.assertIn("딱 7일안에", snapshot["candidate_spoken_transcript"])
        self.assertIn("쇼핑하러 가세요", snapshot["speech_presence"]["text"])

    def test_retries_resolution_when_validation_fails_against_speech_presence_flow(self):
        normalized_payload = _normalized_payload([_scene(1, 16.0, 24.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(
                    1,
                    "SPEECH",
                    16.0,
                    24.0,
                    "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                ),
                _segment(2, "ON_SCREEN_TEXT", 16.0, 24.0, "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(
                1,
                "SPEECH",
                0.0,
                28.0,
                "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요 아 그리고 제가 입은 실물 핏은 다음",
            )
        ]
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "그럼 본문에 적힌 총 정리본 저장하고 지금부터 딱 7일안에 ㅋㅋㅋ",
                    "display_script": "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)",
                    "reason": "화면 자막 꼬리를 spoken에 포함",
                    "confidence": "PARTIAL",
                }
            ],
        }
        valid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "그럼 본문에 적힌 총 정리본 저장하고",
                    "display_script": "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)",
                    "reason": "FW 흐름과 충돌하는 화면 자막 꼬리 제거",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, valid_response],
        ) as generate:
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        self.assertEqual(generate.call_count, 2)
        self.assertIn("spoken_transcript", generate.call_args_list[1].kwargs["validation_error"])
        self.assertTrue(generate.call_args_list[1].kwargs["inference_mode"])
        self.assertEqual(generate.call_args_list[1].kwargs["validation_snapshot"]["scene_number"], 1)
        self.assertEqual(
            generate.call_args_list[1].kwargs["validation_snapshot"]["speech_presence"]["candidates"][0]["start_time_sec"],
            0.0,
        )
        self.assertEqual(
            generate.call_args_list[1].kwargs["validation_snapshot"]["speech_presence"]["candidates"][0]["end_time_sec"],
            28.0,
        )
        self.assertEqual(
            generate.call_args_list[1].kwargs["validation_snapshot"]["speech_presence"]["candidates"][0]["scope"],
            "video_wide",
        )
        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "그럼 본문에 적힌 총 정리본 저장하고")
        self.assertTrue(scene_transcript["spoken_transcript_inference"])
        self.assertIn("음성 인식 흐름", scene_transcript["spoken_transcript_inference_reason"])
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])
        self.assertEqual(scene_transcript["display_script"], "지금부터 딱 7일안에 ㅋㅋㅋ (예고편:)")

    def test_retries_all_failed_scenes_in_one_inference_context(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 4.0, "첫 장면"),
                _scene(2, 4.0, 8.0, "둘째 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 4.0, "첫 나레이션"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 4.0, "첫 자막"),
                _segment(3, "SPEECH", 4.0, 8.0, "둘째 나레이션"),
                _segment(4, "ON_SCREEN_TEXT", 4.0, 8.0, "둘째 자막"),
            ]
        )
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "첫 나레이션",
                    "display_script": "첫 나레이션",
                    "reason": "나레이션을 자막으로 오인",
                    "confidence": "PARTIAL",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "둘째 나레이션",
                    "display_script": "둘째 나레이션",
                    "reason": "나레이션을 자막으로 오인",
                    "confidence": "PARTIAL",
                },
            ],
        }
        valid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "첫 나레이션",
                    "display_script": "첫 자막",
                    "reason": "AI추론모드에서 자막 복구",
                    "confidence": "OBSERVED",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "둘째 나레이션",
                    "display_script": "둘째 자막",
                    "reason": "AI추론모드에서 자막 복구",
                    "confidence": "OBSERVED",
                },
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, valid_response],
        ) as generate:
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        self.assertEqual(generate.call_count, 2)
        retry_snapshot = generate.call_args_list[1].kwargs["validation_snapshot"]
        self.assertEqual(retry_snapshot["target_scene_numbers"], [1, 2])
        self.assertEqual(len(retry_snapshot["validation_failures"]), 2)
        first_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        second_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_transcript"]
        self.assertTrue(first_transcript["spoken_transcript_inference"])
        self.assertTrue(second_transcript["spoken_transcript_inference"])

    def test_final_inference_validation_mismatch_is_corrected_not_marked_inaccurate(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 4.0, "첫 장면"),
                _scene(2, 4.0, 8.0, "둘째 장면"),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 4.0, "첫 나레이션"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 4.0, "첫 자막"),
                _segment(3, "SPEECH", 4.0, 8.0, "둘째 나레이션"),
                _segment(4, "ON_SCREEN_TEXT", 4.0, 8.0, "둘째 자막"),
            ]
        )
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "첫 나레이션",
                    "display_script": "첫 나레이션",
                    "reason": "나레이션을 자막으로 오인",
                    "confidence": "PARTIAL",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "둘째 나레이션",
                    "display_script": "둘째 나레이션",
                    "reason": "나레이션을 자막으로 오인",
                    "confidence": "PARTIAL",
                },
            ],
        }
        partially_invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "첫 나레이션",
                    "display_script": "첫 자막",
                    "reason": "첫 scene은 복구",
                    "confidence": "OBSERVED",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "둘째 나레이션",
                    "display_script": "둘째 나레이션",
                    "reason": "둘째 scene은 여전히 자막 오인",
                    "confidence": "PARTIAL",
                },
            ],
        }
        display_retry_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "첫 나레이션",
                    "display_script": "첫 자막",
                    "display_unit_ids": ["d_001"],
                    "reason": "자막 유닛 유지",
                    "confidence": "OBSERVED",
                },
                {
                    "scene_number": 2,
                    "spoken_transcript": "둘째 나레이션",
                    "display_script": "둘째 자막",
                    "display_unit_ids": ["d_002"],
                    "reason": "자막 유닛 복구",
                    "confidence": "OBSERVED",
                },
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, partially_invalid_response, display_retry_response],
        ):
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        first_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        second_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][1]["scene_transcript"]
        self.assertTrue(first_transcript["spoken_transcript_inference"])
        self.assertFalse(first_transcript["spoken_transcript_inaccurate"])
        self.assertTrue(second_transcript["spoken_transcript_inference"])
        self.assertFalse(second_transcript["spoken_transcript_inaccurate"])
        self.assertEqual(second_transcript["spoken_transcript"], "둘째 나레이션")

    def test_subtitle_dominant_does_not_mark_inference_when_spoken_is_empty(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 6.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [_segment(1, "ON_SCREEN_TEXT", 0.0, 6.0, "화면 자막만 있는 장면")]
        )
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "화면 자막만 있는 장면",
                    "display_script": "화면 자막만 있는 장면",
                    "reason": "화면 자막을 나레이션으로 오인",
                    "confidence": "PARTIAL",
                }
            ],
        }
        valid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "",
                    "display_script": "화면 자막만 있는 장면",
                    "reason": "AI추론모드에서 나레이션 없음으로 판단",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, valid_response],
        ):
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertFalse(scene_transcript["spoken_transcript_inference"])
        self.assertEqual(scene_transcript["spoken_transcript_inference_reason"], "")
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])
        self.assertEqual(scene_transcript["display_script"], "화면 자막만 있는 장면")

    def test_inference_prompt_preserves_scene_local_faster_whisper_units(self):
        prompt = build_scene_script_resolution_prompt(
            {
                "scenes": [
                    {
                        "scene_number": 1,
                        "time_range": "00:20 - 00:28",
                        "speech_full_text": "제가 입은 실물 핏은 다음 릴스에서 확인하세요",
                        "subtitle_full_text": "제가 입은 실물 핏은 다음 릴스에서 확인하세요 곧 업로드할 예정!",
                        "speech_presence_signal": {
                            "present": True,
                            "scope": "scene_local",
                            "candidates": [
                                {
                                    "start_time_sec": 20.0,
                                    "end_time_sec": 23.0,
                                    "scope": "scene_local",
                                    "text": "본문에 적힌 총정리본 저장하고 쇼핑하러 가세요",
                                }
                            ],
                        },
                    }
                ]
            },
            validation_error="scene 1 spoken_transcript is not supported by speech evidence",
            validation_snapshot={
                "scene_number": 1,
                "target_scene_numbers": [1],
                "speech_presence": {
                    "scope": "scene_local",
                    "text": "본문에 적힌 총정리본 저장하고 쇼핑하러 가세요",
                },
            },
            inference_mode=True,
        )

        self.assertIn("coverage checklist", prompt)
        self.assertIn('spoken_transcript에는 "쇼핑하러 가세요" 의미 단위를 보존', prompt)
        self.assertIn("scene_local FW에만 있는 평범한 발화 표현", prompt)
        self.assertIn("FW scene-local 후보 흐름에 없는 별도 문장을 subtitle_full_text에서 spoken_transcript로 추가하지 마라", prompt)
        self.assertIn("subtitle_full_text는 FW scene-local 후보 흐름에 이미 있는 의미 단위의 단어 보정에만 사용한다", prompt)
        self.assertIn("AI추론 씬별 제약", prompt)
        self.assertIn('"fw_scene_local_text":"본문에 적힌 총정리본 저장하고 쇼핑하러 가세요"', prompt)
        self.assertIn("곧 업로드할 예정!", prompt)
        self.assertIn("fw_scene_local_text 흐름에 있는 의미 단위만 포함", prompt)

    def test_inference_prompt_constraints_include_only_target_scenes(self):
        prompt = build_scene_script_resolution_prompt(
            {
                "scenes": [
                    {
                        "scene_number": 1,
                        "time_range": "00:00 - 00:04",
                        "speech_full_text": "",
                        "subtitle_full_text": "첫 자막",
                        "speech_presence_signal": {
                            "present": True,
                            "scope": "scene_local",
                            "candidates": [{"scope": "scene_local", "text": "첫 FW"}],
                        },
                    },
                    {
                        "scene_number": 2,
                        "time_range": "00:04 - 00:08",
                        "speech_full_text": "",
                        "subtitle_full_text": "둘째 자막",
                        "speech_presence_signal": {
                            "present": True,
                            "scope": "scene_local",
                            "candidates": [{"scope": "scene_local", "text": "둘째 FW"}],
                        },
                    },
                ]
            },
            validation_error="scene 2 spoken_transcript is not supported by speech evidence",
            validation_snapshot={"target_scene_numbers": [2]},
            inference_mode=True,
        )

        self.assertIn('"scene_number":2', prompt)
        self.assertIn('"fw_scene_local_text":"둘째 FW"', prompt)
        self.assertNotIn('"fw_scene_local_text":"첫 FW"', prompt)

    def test_corrects_final_inference_validation_mismatch_from_fw_scene_local_text(self):
        normalized_payload = _normalized_payload([_scene(1, 2.0, 10.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(
                    1,
                    "SPEECH",
                    2.0,
                    10.0,
                    "감사제 오늘부터 시작!! 이 두 가지만 알면 손해 안 봅니다.",
                ),
                _segment(2, "ON_SCREEN_TEXT", 2.0, 10.0, "2가지만 알면 손해 안 봄."),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 2.0, 2.5, "유니클로"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(2, "SPEECH", 2.5, 3.0, "감사제"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(3, "SPEECH", 3.0, 3.5, "이"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(4, "SPEECH", 3.5, 4.0, "두"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(5, "SPEECH", 4.0, 4.5, "가지만"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(6, "SPEECH", 4.5, 5.0, "알면"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(7, "SPEECH", 5.0, 5.5, "손해"),
                "notes": "faster-whisper-word",
            },
        ]
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "감사제 오늘부터 시작!! 이 두 가지만 알면 손해 안 봅니다.",
                    "display_script": "2가지만 알면 손해 안 봄.",
                    "reason": "초기 응답",
                    "confidence": "PARTIAL",
                }
            ],
        }
        retry_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "감사제 오늘부터 시작!! 이 두 가지만 알면 손해 안 봅니다.",
                    "display_script": "retry 자막",
                    "reason": "AI추론 응답",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, retry_response],
        ) as generate:
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        self.assertEqual(generate.call_count, 2)
        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(
            scene_transcript["spoken_transcript"],
            "유니클로 감사제 이 두 가지만 알면 손해 안 봅니다.",
        )
        self.assertTrue(scene_transcript["spoken_transcript_inference"])
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])
        self.assertEqual(scene_transcript["spoken_transcript_inaccurate_reason"], "")
        self.assertEqual(scene_transcript["display_script"], "retry 자막")
        history = resolved["scene_script_resolution_debug"]["llm_response_history"]
        self.assertEqual([item["attempt"] for item in history], [1, 2])
        self.assertEqual([item["inference_mode"] for item in history], [False, True])
        self.assertEqual(history[0]["scenes"][0]["display_script"], "2가지만 알면 손해 안 봄.")
        self.assertEqual(history[1]["scenes"][0]["display_script"], "retry 자막")

    def test_corrects_final_inference_validation_mismatch_to_empty_without_fw_scene_local_text(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 2.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 2.0, "두구두구두구두구"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 2.0, "두구두구두구두구"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 1.81, 2.47, "유니클로"),
                "notes": "faster-whisper-word",
            }
        ]
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "두구두구두구두구",
                    "display_script": "두구두구두구두구",
                    "reason": "초기 응답",
                    "confidence": "PARTIAL",
                }
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, invalid_response],
        ):
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertTrue(scene_transcript["spoken_transcript_inference"])
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])

    def test_final_inference_correction_keeps_llm_wording_and_removes_fw_unsupported_tail(self):
        normalized_payload = _normalized_payload([_scene(1, 24.0, 28.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 24.0, 28.0, "아, 그리고 제가 입은 실물 핏은 다음 뉴스에 확인하러 오세요."),
                _segment(2, "ON_SCREEN_TEXT", 24.0, 28.0, "제가 입은 실물 핏은 다음 릴스에서 확인하세요! 곧 업로드할 예정!"),
            ]
        )
        transcript_payload["speech_confirmation_segments"] = [
            {
                **_segment(1, "SPEECH", 24.19, 24.57, "아,"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(2, "SPEECH", 24.59, 24.79, "그리고"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(3, "SPEECH", 24.79, 25.01, "제가"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(4, "SPEECH", 25.01, 25.87, "입은"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(5, "SPEECH", 25.87, 26.29, "실물"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(6, "SPEECH", 26.29, 26.59, "핏은"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(7, "SPEECH", 26.59, 27.01, "다음"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(8, "SPEECH", 27.01, 27.41, "뉴스에"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(9, "SPEECH", 27.41, 27.85, "확인하러"),
                "notes": "faster-whisper-word",
            },
            {
                **_segment(10, "SPEECH", 27.85, 28.05, "오세요."),
                "notes": "faster-whisper-word",
            },
        ]
        invalid_response = {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 1,
                    "spoken_transcript": "제가 입은 실물 핏은 다음 릴스에서 확인하세요!! 곧 업로드할 예정!!",
                    "display_script": "제가 입은 실물 핏은 다음 릴스에서 확인하세요!! 곧 업로드할 예정!!",
                    "reason": "초기 응답",
                    "confidence": "OBSERVED",
                }
            ],
        }

        with patch(
            "src.platform.benchmark.scene_script_resolution.resolver._generate_resolution_payload",
            side_effect=[invalid_response, invalid_response],
        ):
            resolved = resolve_scene_display_scripts_from_transcript_evidence(
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name="gemini-test",
                create_client=lambda: object(),
            )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "아, 그리고 제가 입은 실물 핏은 다음 릴스에서 확인하세요!!")
        self.assertTrue(scene_transcript["spoken_transcript_inference"])
        self.assertFalse(scene_transcript["spoken_transcript_inaccurate"])

    def test_final_inference_correction_removes_scene_end_partial_sentence(self):
        scene_evidence = {
            "end_time_sec": 25.0,
            "speech_presence_signal": {
                "candidates": [
                    {"text": "그럼", "scope": "scene_local", "start_time_sec": 20.83, "end_time_sec": 21.09},
                    {"text": "본문에", "scope": "scene_local", "start_time_sec": 21.09, "end_time_sec": 21.55},
                    {"text": "적힌", "scope": "scene_local", "start_time_sec": 21.55, "end_time_sec": 21.91},
                    {"text": "총정리본", "scope": "scene_local", "start_time_sec": 21.91, "end_time_sec": 22.47},
                    {"text": "저장하고", "scope": "scene_local", "start_time_sec": 22.47, "end_time_sec": 23.05},
                    {"text": "쇼핑하러", "scope": "scene_local", "start_time_sec": 23.05, "end_time_sec": 23.51},
                    {"text": "가세요.", "scope": "scene_local", "start_time_sec": 23.51, "end_time_sec": 23.71},
                    {"text": "아,", "scope": "scene_local", "start_time_sec": 24.19, "end_time_sec": 24.57},
                    {"text": "그리고", "scope": "scene_local", "start_time_sec": 24.59, "end_time_sec": 24.79},
                    {"text": "제가", "scope": "scene_local", "start_time_sec": 24.79, "end_time_sec": 25.01},
                    {"text": "입은", "scope": "scene_local", "start_time_sec": 25.01, "end_time_sec": 25.87},
                ],
            },
        }

        corrected = _correct_spoken_transcript_with_fw_flow(
            "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요. 아, 그리고 제가 입은",
            scene_evidence,
        )

        self.assertEqual(corrected, "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요.")

    def test_full_timeline_keeps_llm_wording_when_fw_wording_differs(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 2.0},
                {"scene_number": 2, "start_time_sec": 2.0, "end_time_sec": 10.0},
                {"scene_number": 3, "start_time_sec": 10.0, "end_time_sec": 20.0},
                {"scene_number": 7, "start_time_sec": 50.0, "end_time_sec": 58.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "사업", 1.9, 2.14),
                _fw_word(2, "유형별로", 2.14, 2.64),
                _fw_word(3, "바로", 2.64, 2.84),
                _fw_word(4, "알려드릴게요", 2.84, 3.36),
                _fw_word(5, "먼저", 3.36, 3.6),
                _fw_word(6, "서비스", 3.6, 4.04),
                _fw_word(7, "기반의", 4.04, 4.32),
                _fw_word(8, "전문직이나", 4.32, 4.86),
                _fw_word(9, "컨설팅", 4.86, 5.38),
                _fw_word(10, "기반의", 5.38, 5.68),
                _fw_word(11, "강사실", 5.68, 6.02),
                _fw_word(12, "하면", 6.02, 6.18),
                _fw_word(13, "이", 6.18, 6.38),
                _fw_word(14, "세", 6.38, 6.5),
                _fw_word(15, "가지를", 6.5, 6.92),
                _fw_word(16, "고정하세요", 6.92, 7.32),
                _fw_word(17, "신뢰와", 51.25, 51.67),
                _fw_word(18, "증명,", 51.67, 52.19),
                _fw_word(19, "그리고", 52.19, 52.45),
                _fw_word(20, "혜택.", 52.45, 52.91),
            ],
        }
        resolutions = {
            2: {
                "spoken_transcript": "사업 유형별로 바로 알려 드릴게요. 먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면 이 3가지를 고정하세요.",
            },
            7: {"spoken_transcript": "신뢰 증명 혜택."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertIn("먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면", timeline[2]["spoken_transcript"])
        self.assertIn("신뢰 증명 혜택.", timeline[7]["spoken_transcript"])

    def test_full_timeline_prefers_full_transcript_over_split_fw_wording(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0},
                {"scene_number": 2, "start_time_sec": 6.0, "end_time_sec": 15.0},
            ],
            "full_spoken_transcript": (
                "서비스? 제품? 계정 유형별 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요. "
                "먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면 이 3가지를 고정하세요."
            ),
            "speech_confirmation_segments": [
                _fw_word(1, "매출", 0.0, 0.22),
                _fw_word(2, "10배는", 0.22, 0.62),
                _fw_word(3, "올려줄", 0.62, 1.02),
                _fw_word(4, "고정", 1.02, 1.32),
                _fw_word(5, "게시물", 1.32, 1.64),
                _fw_word(6, "전략", 1.64, 1.9),
                _fw_word(7, "사업", 1.9, 2.14),
                _fw_word(8, "유형별로", 2.14, 2.64),
                _fw_word(9, "바로", 2.64, 2.84),
                _fw_word(10, "알려드릴게요", 2.84, 3.36),
                _fw_word(11, "먼저", 3.36, 3.6),
                _fw_word(12, "서비스", 3.6, 4.04),
                _fw_word(13, "기반의", 4.04, 4.32),
                _fw_word(14, "전문직이나", 4.32, 4.86),
                _fw_word(15, "컨설팅", 4.86, 5.38),
                _fw_word(16, "기반의", 5.38, 5.68),
                _fw_word(17, "강사실", 5.68, 6.02),
                _fw_word(18, "하면", 6.02, 6.18),
                _fw_word(19, "이", 6.18, 6.38),
                _fw_word(20, "세", 6.38, 6.5),
                _fw_word(21, "가지를", 6.5, 6.92),
                _fw_word(22, "고정하세요", 6.92, 7.32),
            ],
        }
        resolutions = {
            1: {
                "spoken_transcript": "매출 10배는 올려줄 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요. 먼저 서비스 기반의 전문직이나 컨설팅 기반의 강사실",
            },
            2: {"spoken_transcript": "하면 이 세 가지를 고정하세요."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[1]["spoken_transcript"],
            "매출 10배는 올려줄 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요.",
        )
        self.assertEqual(
            timeline[2]["spoken_transcript"],
            "먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면 이 3가지를 고정하세요.",
        )

    def test_full_timeline_uses_full_transcript_to_complete_truncated_tail(self):
        evidence = {
            "scenes": [
                {"scene_number": 4, "start_time_sec": 23.0, "end_time_sec": 29.0},
            ],
            "full_spoken_transcript": (
                "간결하면서도 실질적인 가치가 포함된 수준 높은 교육 영상이어야 해요. "
                "꿀팁인데 이 영상 마지막에는 무료 자료 등을 배포해보세요."
            ),
            "speech_confirmation_segments": [
                _fw_word(1, "단결하면서도", 22.68, 23.4),
                _fw_word(2, "실질적인", 23.4, 23.98),
                _fw_word(3, "가치가", 23.98, 24.36),
                _fw_word(4, "포함된", 24.36, 24.9),
                _fw_word(5, "수준", 24.9, 25.24),
                _fw_word(6, "높은", 25.24, 25.6),
                _fw_word(7, "교육", 25.6, 25.82),
                _fw_word(8, "영상이어야", 25.82, 26.38),
                _fw_word(9, "해요", 26.38, 26.52),
                _fw_word(10, "꿀팁인데", 26.52, 27.04),
                _fw_word(11, "이", 27.04, 27.26),
                _fw_word(12, "영상", 27.26, 27.54),
                _fw_word(13, "마지막에는", 27.54, 28.14),
                _fw_word(14, "무료", 28.14, 28.54),
                _fw_word(15, "자료", 28.54, 28.76),
                _fw_word(16, "등을", 28.76, 28.96),
                _fw_word(17, "배포해", 28.96, 29.24),
            ],
        }
        resolutions = {
            4: {
                "spoken_transcript": "간결하면서도 실질적인 가치가 포함된 수준 높은 교육 영상이어야 해요. 꿀팁인데 이 영상 마지막에는 무료 자료 등을 배포해.",
            },
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[4]["spoken_transcript"],
            "간결하면서도 실질적인 가치가 포함된 수준 높은 교육 영상이어야 해요. 꿀팁인데 이 영상 마지막에는 무료 자료 등을 배포해보세요.",
        )

    def test_full_timeline_keeps_real_fw_only_missing_segments_while_preferring_full_wording(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0},
                {"scene_number": 2, "start_time_sec": 6.0, "end_time_sec": 15.0},
                {"scene_number": 3, "start_time_sec": 16.0, "end_time_sec": 22.0},
                {"scene_number": 4, "start_time_sec": 23.0, "end_time_sec": 29.0},
                {"scene_number": 6, "start_time_sec": 38.0, "end_time_sec": 43.0},
            ],
            "full_spoken_transcript": (
                "서비스? 제품? 계정 유형별 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요. "
                "먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면 이 3가지를 고정하세요. "
                "첫 번째, 스토리텔링 콘텐츠. 이 일을 어떻게 시작하게 되었는지 보여주는 거죠. "
                "두 번째, 권위 입증 콘텐츠. 내가 어떻게 일하는지 보여주는 영상이에요. "
                "업무 과정이나 서비스를 보여주거나 고객 사례를 보여주는 영상이 있습니다. "
                "세 번째, 정보성 릴스. 간결하면서도 실질적인 가치가 포함된 수준 높은 교육 영상이어야 해요. "
                "꿀팁인데 이 영상 마지막에는 무료 자료 등을 배포해보세요. "
                "두 번째, 제품 제작 과정을 보여주는 콘텐츠. 제품 제작 과정을 보여주는 콘텐츠죠."
            ),
            "speech_confirmation_segments": [
                _fw_word(1, "매출", 0.0, 0.22),
                _fw_word(2, "10배는", 0.22, 0.62),
                _fw_word(3, "올려줄", 0.62, 1.02),
                _fw_word(4, "고정", 1.02, 1.32),
                _fw_word(5, "게시물", 1.32, 1.64),
                _fw_word(6, "전략", 1.64, 1.9),
                _fw_word(7, "사업", 1.9, 2.14),
                _fw_word(8, "유형별로", 2.14, 2.64),
                _fw_word(9, "바로", 2.64, 2.84),
                _fw_word(10, "알려드릴게요", 2.84, 3.36),
                _fw_word(11, "먼저", 3.36, 3.6),
                _fw_word(12, "서비스", 3.6, 4.04),
                _fw_word(13, "기반의", 4.04, 4.32),
                _fw_word(14, "전문직이나", 4.32, 4.86),
                _fw_word(15, "컨설팅", 4.86, 5.38),
                _fw_word(16, "기반의", 5.38, 5.68),
                _fw_word(17, "강사실", 5.68, 6.02),
                _fw_word(18, "하면", 6.02, 6.18),
                _fw_word(19, "이", 6.18, 6.38),
                _fw_word(20, "세", 6.38, 6.5),
                _fw_word(21, "가지를", 6.5, 6.92),
                _fw_word(22, "고정하세요", 6.92, 7.32),
                _fw_word(23, "이", 9.12, 9.32),
                _fw_word(24, "일을", 9.32, 9.66),
                _fw_word(25, "어떻게", 9.66, 9.88),
                _fw_word(26, "시작하게", 9.88, 10.42),
                _fw_word(27, "되었는지", 10.42, 10.74),
                _fw_word(28, "보여주는", 10.74, 11.1),
                _fw_word(29, "거죠", 11.1, 11.3),
                _fw_word(30, "여기", 11.3, 11.62),
                _fw_word(31, "보이는", 11.62, 11.92),
                _fw_word(32, "이런", 11.92, 12.24),
                _fw_word(33, "구조들을", 12.24, 12.72),
                _fw_word(34, "추천드려요", 12.72, 13.26),
                _fw_word(35, "두", 13.26, 13.38),
                _fw_word(36, "번째,", 13.38, 13.68),
                _fw_word(37, "권위", 13.92, 14.36),
                _fw_word(38, "입증", 14.36, 14.6),
                _fw_word(39, "콘텐츠", 14.6, 15.06),
                _fw_word(40, "단결하면서도", 22.68, 23.4),
                _fw_word(41, "실질적인", 23.4, 23.98),
                _fw_word(42, "가치가", 23.98, 24.36),
                _fw_word(43, "포함된", 24.36, 24.9),
                _fw_word(44, "수준", 24.9, 25.24),
                _fw_word(45, "높은", 25.24, 25.6),
                _fw_word(46, "교육", 25.6, 25.82),
                _fw_word(47, "영상이어야", 25.82, 26.38),
                _fw_word(48, "해요", 26.38, 26.52),
                _fw_word(49, "꿀팁인데", 26.52, 27.04),
                _fw_word(50, "이", 27.04, 27.26),
                _fw_word(51, "영상", 27.26, 27.54),
                _fw_word(52, "마지막에는", 27.54, 28.14),
                _fw_word(53, "무료", 28.14, 28.54),
                _fw_word(54, "자료", 28.54, 28.76),
                _fw_word(55, "등을", 28.76, 28.96),
                _fw_word(56, "배포해", 28.96, 29.24),
                _fw_word(57, "제품", 38.25, 38.79),
                _fw_word(58, "제작", 38.79, 39.15),
                _fw_word(59, "과정을", 39.15, 39.49),
                _fw_word(60, "보여주는", 39.49, 39.93),
                _fw_word(61, "콘텐츠.", 39.93, 40.23),
                _fw_word(62, "제품", 40.23, 40.59),
                _fw_word(63, "제작", 40.59, 40.95),
                _fw_word(64, "과정에서", 40.95, 41.37),
                _fw_word(65, "벌어진", 41.37, 41.67),
                _fw_word(66, "사건,", 41.71, 42.01),
                _fw_word(67, "사고,", 42.09, 42.43),
                _fw_word(68, "극복", 42.43, 42.83),
                _fw_word(69, "과정", 42.83, 43.05),
                _fw_word(70, "등을", 43.05, 43.33),
                _fw_word(71, "보여주는", 43.33, 43.85),
                _fw_word(72, "콘텐츠죠.", 43.85, 44.15),
            ],
        }
        resolutions = {
            1: {
                "spoken_transcript": "매출 10배는 올려줄 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요. 먼저 서비스 기반의 전문직이나 컨설팅 기반의 강사실",
            },
            2: {
                "spoken_transcript": "하면 이 세 가지를 고정하세요. 첫 번째, 스토리텔링 콘텐츠. 이 일을 어떻게 시작하게 되었는지 보여주는 거죠. 두 번째, 권위 입증 콘텐츠.",
            },
            3: {
                "spoken_transcript": "두 번째, 권위 입증 콘텐츠. 내가 어떻게 일하는지 보여주는 영상이에요. 업무 과정이나 서비스를 보여주거나 고객 사례를 보여주는 영상이 있습니다. 세 번째, 정보성 릴스.",
            },
            4: {
                "spoken_transcript": "간결하면서도 실질적인 가치가 포함된 수준 높은 교육 영상이어야 해요. 꿀팁인데 이 영상 마지막에는 무료 자료 등을 배포해.",
            },
            6: {
                "spoken_transcript": "두 번째, 제품 제작 과정을 보여주는 콘텐츠. 제품 제작 과정을 보여주는 콘텐츠죠.",
            },
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        all_spoken = " ".join(scene.get("spoken_transcript") or "" for scene in timeline.values())
        self.assertIn("먼저 서비스 기반 전문직이나 컨설팅 위주의 강사라면 이 3가지를 고정하세요.", timeline[2]["spoken_transcript"])
        self.assertIn("여기 보이는 이런 구조들을 추천드려요", all_spoken)
        self.assertIn("무료 자료 등을 배포해보세요.", timeline[4]["spoken_transcript"])
        self.assertIn("제품 제작 과정에서 벌어진 사건, 사고, 극복 과정 등을 보여주는 콘텐츠죠.", timeline[6]["spoken_transcript"])
        self.assertNotIn("강사실", all_spoken)

    def test_full_timeline_assigns_boundary_sentence_to_one_scene(self):
        evidence = {
            "scenes": [
                {"scene_number": 4, "start_time_sec": 15.0, "end_time_sec": 25.0},
                {"scene_number": 5, "start_time_sec": 25.0, "end_time_sec": 28.5},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "그럼", 20.83, 21.09),
                _fw_word(2, "본문에", 21.09, 21.55),
                _fw_word(3, "적힌", 21.55, 21.91),
                _fw_word(4, "총정리본", 21.91, 22.47),
                _fw_word(5, "저장하고", 22.47, 23.05),
                _fw_word(6, "쇼핑하러", 23.05, 23.51),
                _fw_word(7, "가세요.", 23.51, 23.71),
                _fw_word(8, "아,", 24.19, 24.57),
                _fw_word(9, "그리고", 24.59, 24.79),
                _fw_word(10, "제가", 24.79, 25.01),
                _fw_word(11, "입은", 25.01, 25.87),
                _fw_word(12, "실물", 25.87, 26.29),
                _fw_word(13, "핏은", 26.29, 26.59),
                _fw_word(14, "다음", 26.59, 27.01),
                _fw_word(15, "뉴스에", 27.01, 27.41),
                _fw_word(16, "확인하러", 27.41, 27.85),
                _fw_word(17, "오세요.", 27.85, 28.05),
            ],
            "subtitle_segments": [
                _segment(1, "ON_SCREEN_TEXT", 24.2, 28.0, "제가 입은 실물 핏은 다음 릴스에서 확인하세요!"),
                _segment(2, "ON_SCREEN_TEXT", 27.8, 28.4, "곧 업로드할 예정!"),
            ],
        }
        resolutions = {
            4: {"spoken_transcript": "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요. 아, 그리고 제가 입은 실물 핏은 다음 릴스에서 확인하러 오세요."},
            5: {"spoken_transcript": "아, 그리고 제가 입은 실물 핏은 다음 릴스에서 확인하러 오세요."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(timeline[4]["spoken_transcript"], "그럼 본문에 적힌 총정리본 저장하고 쇼핑하러 가세요.")
        self.assertEqual(timeline[5]["spoken_transcript"], "아, 그리고 제가 입은 실물 핏은 다음 릴스에서 확인하러 오세요.")
        self.assertNotIn("아, 그리고", timeline[4]["spoken_transcript"])
        self.assertEqual(
            timeline[5]["on_screen_text"],
            ["제가 입은 실물 핏은 다음 릴스에서 확인하세요!", "곧 업로드할 예정!"],
        )

    def test_full_timeline_removes_adjacent_similar_spoken_sentence_duplicate(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 10.0},
                {"scene_number": 2, "start_time_sec": 10.0, "end_time_sec": 20.0},
            ],
            "full_spoken_transcript": (
                "첫 장면 설명입니다. 세상에 단 하나뿐인 최강 핑크 민달팽이 스튜입니다. "
                "하하 대박 우오옷! 최강 민달팽이의 맛이!"
            ),
            "speech_confirmation_segments": [
                _fw_word(1, "첫", 1.0, 1.2),
                _fw_word(2, "장면", 1.2, 1.5),
                _fw_word(3, "설명입니다", 1.5, 1.9),
                _fw_word(4, "세상에", 7.5, 7.9),
                _fw_word(5, "단", 7.9, 8.1),
                _fw_word(6, "하나뿐인", 8.1, 8.5),
                _fw_word(7, "최강", 8.5, 8.8),
                _fw_word(8, "핑크", 8.8, 9.1),
                _fw_word(9, "민달팽이", 9.1, 9.6),
                _fw_word(10, "스튜입니다", 9.6, 10.2),
                _fw_word(11, "하하", 12.0, 12.2),
                _fw_word(12, "대박", 12.2, 12.5),
            ],
        }
        resolutions = {
            1: {"spoken_transcript": "첫 장면 설명입니다. 세상에 단 하나뿐인 최강 핑크 민달팽이 스튜입니다."},
            2: {"spoken_transcript": "세상에 단 하나뿐인 최강 핑크 민달팽이의 스튜입니다. 하하 대박 우오옷!"},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        all_spoken = " ".join(scene.get("spoken_transcript") or "" for scene in timeline.values())
        self.assertIn("세상에 단 하나뿐인 최강 핑크 민달팽이 스튜입니다.", timeline[1]["spoken_transcript"])
        self.assertEqual(timeline[2]["spoken_transcript"], "하하 대박 우오옷!")
        self.assertEqual(all_spoken.count("세상에"), 1)

    def test_full_timeline_distributes_full_screen_text_for_subtitle_dominant_video(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 4.0},
                {"scene_number": 2, "start_time_sec": 4.0, "end_time_sec": 8.0},
                {"scene_number": 3, "start_time_sec": 8.0, "end_time_sec": 12.0},
            ],
            "full_on_screen_text": [
                "POV: 꼰대 교수 참교육",
                "으.. 어제 밤샜더니 너무 졸리다..",
                "갑자기 잠이..",
                "홀홀.. 강의를 시작하겠습니다..",
                "자고로 아내는 항상 남편을 섬기고~",
                "아.. 또 시작이네..",
            ],
            "subtitle_segments": [],
            "speech_confirmation_segments": [],
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions={})

        self.assertEqual(
            timeline[1]["on_screen_text"],
            ["POV: 꼰대 교수 참교육", "으.. 어제 밤샜더니 너무 졸리다.."],
        )
        self.assertEqual(
            timeline[2]["display_script"],
            "갑자기 잠이.. 홀홀.. 강의를 시작하겠습니다..",
        )
        self.assertEqual(
            timeline[3]["on_screen_text"],
            ["자고로 아내는 항상 남편을 섬기고~", "아.. 또 시작이네.."],
        )
        self.assertNotIn("spoken_transcript", timeline[1])

    def test_resolver_applies_subtitle_dominant_full_screen_text_without_narration(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 4.0, ""),
                _scene(2, 4.0, 8.0, ""),
                _scene(3, 8.0, 12.0, ""),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload([])
        transcript_payload["full_on_screen_text"] = [
            "POV: 꼰대 교수 참교육",
            "으.. 어제 밤샜더니 너무 졸리다..",
            "갑자기 잠이..",
            "홀홀.. 강의를 시작하겠습니다..",
            "자고로 아내는 항상 남편을 섬기고~",
            "아.. 또 시작이네..",
        ]

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: self.fail("subtitle-dominant evidence must not call resolver LLM"),
        )

        first_scene = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        second_api_scene = resolved["benchmark_scene_transcripts"]["scenes"][1]
        self.assertEqual(first_scene["spoken_transcript"], "")
        self.assertEqual(
            first_scene["display_script"],
            "POV: 꼰대 교수 참교육 으.. 어제 밤샜더니 너무 졸리다..",
        )
        self.assertEqual(second_api_scene["spoken_transcript"], "")
        self.assertEqual(
            second_api_scene["on_screen_text"],
            ["갑자기 잠이..", "홀홀.. 강의를 시작하겠습니다.."],
        )

    def test_sparse_fw_confirmation_keeps_rich_screen_text_video_subtitle_dominant(self):
        normalized_payload = _normalized_payload(
            [
                _scene(1, 0.0, 5.0, ""),
                _scene(2, 5.0, 10.0, ""),
                _scene(3, 10.0, 15.0, ""),
            ],
            include_api=True,
        )
        transcript_payload = _transcript_payload([])
        transcript_payload["full_on_screen_text"] = [
            "POV: 꼰대 교수 참교육",
            "으.. 어제 밤샜더니 너무 졸리다..",
            "갑자기 잠이..",
            "홀홀.. 강의를 시작하겠습니다..",
            "자고로 아내는 항상 남편을 섬기고~",
            "아.. 또 시작이네..",
            "꼰대 변태 영감..",
            "*졸다가 잠꼬대가 나옴*",
            "아.. 뭔 ㅈ같은 소리야..",
        ]
        transcript_payload["full_spoken_transcript"] = (
            "으.. 어제 밤샜더니 너무 졸리다.. 갑자기 잠이.. 홀홀.. 강의를 시작하겠습니다.."
        )
        transcript_payload["speech_confirmation_segments"] = [
            _fw_word(1, "i", 0.24, 0.48),
            _fw_word(2, "know", 0.48, 1.44),
            _fw_word(3, "you", 1.79, 4.85),
        ]
        transcript_payload["segments"] = [
            _segment(1, "SPEECH", 0.0, 5.0, "으.. 어제 밤샜더니 너무 졸리다.. 갑자기 잠이.."),
            _segment(2, "ON_SCREEN_TEXT", 0.0, 2.0, "POV: 꼰대 교수 참교육"),
            _segment(3, "ON_SCREEN_TEXT", 2.0, 5.0, "으.. 어제 밤샜더니 너무 졸리다.."),
            _segment(4, "SPEECH", 5.0, 10.0, "홀홀.. 강의를 시작하겠습니다.."),
            _segment(5, "ON_SCREEN_TEXT", 5.0, 7.5, "갑자기 잠이.."),
            _segment(6, "ON_SCREEN_TEXT", 7.5, 10.0, "홀홀.. 강의를 시작하겠습니다.."),
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        self.assertEqual(evidence["script_evidence_mode"], "SUBTITLE_DOMINANT")
        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {"version": "scene_script_resolution.v1", "scenes": []},
        )
        first_scene = resolved["benchmark_scene_transcripts"]["scenes"][0]
        self.assertEqual(first_scene["spoken_transcript"], "")
        self.assertIn("POV: 꼰대 교수 참교육", first_scene["display_script"])

    def test_mixed_pipeline_route_does_not_fall_back_to_subtitle_dominant(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 8.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.14, 7.7, "형님 저 요새 무기력증인데 어떻게 해야 할까요? 힘내"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 1.0, "형님"),
                _segment(3, "ON_SCREEN_TEXT", 1.0, 2.0, "저 요새"),
                _segment(4, "ON_SCREEN_TEXT", 2.0, 3.0, "무기력증인데"),
                _segment(5, "ON_SCREEN_TEXT", 3.0, 4.0, "어떻게 해야 할까요?"),
                _segment(6, "ON_SCREEN_TEXT", 4.0, 5.0, "힘내"),
                _segment(7, "ON_SCREEN_TEXT", 5.0, 6.0, "고민 상담"),
            ]
        )
        transcript_payload["pipeline_route"] = "mixed_narration_subtitle"
        transcript_payload["speech_confirmation_segments"] = [
            _segment(1, "SPEECH", 0.14, 7.7, "형님 저 요새 무기력증인데 어떻게 해야 할까요? 힘내")
        ]

        evidence = build_scene_script_resolution_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
        )

        self.assertEqual(evidence["pipeline_route"], "mixed_narration_subtitle")
        self.assertEqual(evidence["script_evidence_mode"], "MIXED")

    def test_full_timeline_removes_boundary_overlap_even_when_spacing_differs(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 3.0},
                {"scene_number": 2, "start_time_sec": 3.0, "end_time_sec": 11.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "사업", 1.9, 2.14),
                _fw_word(2, "유형별로", 2.14, 2.64),
                _fw_word(3, "바로", 2.64, 2.84),
                _fw_word(4, "알려드릴게요", 2.84, 3.36),
                _fw_word(5, "먼저", 3.36, 3.6),
                _fw_word(6, "서비스", 3.6, 4.04),
            ],
        }
        resolutions = {
            1: {"spoken_transcript": "사업 유형별로 바로 알려 드릴게요."},
            2: {"spoken_transcript": "알려드릴게요 먼저 서비스."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(timeline[1]["spoken_transcript"], "사업 유형별로 바로 알려 드릴게요.")
        self.assertEqual(timeline[2]["spoken_transcript"], "먼저 서비스.")

    def test_full_timeline_does_not_merge_adjacent_scene_response_fragments(self):
        evidence = {
            "scenes": [
                {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0},
                {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 12.0},
                {"scene_number": 8, "start_time_sec": 48.0, "end_time_sec": 57.8},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "매출", 0.0, 0.22),
                _fw_word(2, "10배는", 0.22, 0.62),
                _fw_word(3, "올려줄", 0.62, 1.02),
                _fw_word(4, "고정", 1.02, 1.32),
                _fw_word(5, "게시물", 1.32, 1.64),
                _fw_word(6, "전략", 1.64, 1.9),
                _fw_word(7, "사업", 1.9, 2.14),
                _fw_word(8, "유형별로", 2.14, 2.64),
                _fw_word(9, "바로", 2.64, 2.84),
                _fw_word(10, "알려드릴게요", 2.84, 3.36),
                _fw_word(11, "먼저", 3.36, 3.6),
                _fw_word(12, "서비스", 3.6, 4.04),
                _fw_word(13, "기반의", 4.04, 4.32),
                _fw_word(14, "전문직이나", 4.32, 4.86),
                _fw_word(15, "컨설팅", 4.86, 5.38),
                _fw_word(16, "기반의", 5.38, 5.68),
                _fw_word(17, "강사실", 5.68, 6.02),
                _fw_word(18, "하면", 6.02, 6.18),
                _fw_word(19, "이", 6.18, 6.38),
                _fw_word(20, "세", 6.38, 6.5),
                _fw_word(21, "가지를", 6.5, 6.92),
                _fw_word(22, "고정하세요", 6.92, 7.32),
                _fw_word(23, "만약", 48.83, 48.99),
                _fw_word(24, "두", 48.99, 49.15),
                _fw_word(25, "유형이", 49.15, 49.49),
                _fw_word(26, "아니더라도", 49.49, 49.97),
                _fw_word(27, "결국", 49.97, 50.21),
                _fw_word(28, "핵심은", 50.21, 50.75),
                _fw_word(29, "이겁니다.", 50.75, 51.11),
                _fw_word(30, "신뢰와", 51.25, 51.67),
                _fw_word(31, "증명,", 51.67, 52.19),
                _fw_word(32, "그리고", 52.19, 52.45),
                _fw_word(33, "혜택.", 52.45, 52.91),
                _fw_word(34, "저는", 52.97, 53.11),
                _fw_word(35, "서비스", 53.11, 53.69),
                _fw_word(36, "기반", 53.69, 53.87),
                _fw_word(37, "사업자이거든요.", 53.87, 54.35),
                _fw_word(38, "만약", 54.63, 54.83),
                _fw_word(39, "잘", 54.83, 54.97),
                _fw_word(40, "모르시겠다면", 54.97, 55.65),
                _fw_word(41, "제", 55.65, 55.97),
                _fw_word(42, "고정", 55.97, 56.35),
                _fw_word(43, "게시물을", 56.35, 56.79),
                _fw_word(44, "한번", 56.79, 56.89),
                _fw_word(45, "확인해봐주세요.", 56.89, 57.39),
            ],
        }
        resolutions = {
            1: {
                "spoken_transcript": "매출 10배는 올려줄 고정 게시물 전략. 사업 유형별로 바로 알려 드릴게요. 먼저 서비스 기반의 전문직이나",
            },
            2: {
                "spoken_transcript": "전문직이나 컨설팅 기반의 강사라면 이 3가지를 고정하세요. 첫 번째, 스토리텔링 콘텐츠.",
            },
            8: {
                "spoken_transcript": "만약 두 유형이 아니더라도 결국 핵심은 이겁니다. 신뢰와 증명, 그리고 혜택. 저는 서비스 기반 사업자이거든요. 만약 잘 모르시겠다면 제 고정 게시물을 한번 확인해봐주세요.",
            },
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertNotIn("컨설팅 기반의 강사라면", timeline[1]["spoken_transcript"])
        self.assertNotIn("전문직이나 전문직이나", " ".join([timeline[1]["spoken_transcript"], timeline[2]["spoken_transcript"]]))
        self.assertTrue(timeline[2]["spoken_transcript"].startswith("전문직이나 컨설팅 기반의 강사라면"))
        self.assertIn("만약 두 유형이 아니더라도 결국 핵심은 이겁니다.", timeline[8]["spoken_transcript"])
        self.assertIn("저는 서비스 기반 사업자이거든요.", timeline[8]["spoken_transcript"])

    def test_full_timeline_moves_long_incomplete_boundary_tail_to_next_scene(self):
        evidence = {
            "scenes": [
                {"scene_number": 6, "start_time_sec": 40.0, "end_time_sec": 50.0},
                {"scene_number": 7, "start_time_sec": 50.0, "end_time_sec": 58.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "제품", 40.07, 40.23),
                _fw_word(2, "제작", 40.23, 40.59),
                _fw_word(3, "과정에서", 40.59, 40.95),
                _fw_word(4, "벌어진", 40.95, 41.37),
                _fw_word(5, "사건,", 41.37, 41.67),
                _fw_word(6, "사고,", 41.71, 42.01),
                _fw_word(7, "극복", 42.09, 42.43),
                _fw_word(8, "과정", 42.43, 42.83),
                _fw_word(9, "등을", 42.83, 43.05),
                _fw_word(10, "보여주는", 43.05, 43.33),
                _fw_word(11, "콘텐츠죠.", 43.33, 43.85),
                _fw_word(12, "세", 43.95, 44.07),
                _fw_word(13, "번째,", 44.07, 44.37),
                _fw_word(14, "비포", 44.63, 44.93),
                _fw_word(15, "앤", 44.93, 45.17),
                _fw_word(16, "애프터.", 45.17, 45.47),
                _fw_word(17, "제품을", 45.57, 45.97),
                _fw_word(18, "사용한", 45.97, 46.35),
                _fw_word(19, "본인", 46.35, 46.81),
                _fw_word(20, "혹은", 46.81, 47.11),
                _fw_word(21, "고객의", 47.11, 47.59),
                _fw_word(22, "변화를", 47.59, 48.09),
                _fw_word(23, "보여주세요.", 48.09, 48.49),
                _fw_word(24, "만약", 48.67, 48.83),
                _fw_word(25, "두", 48.83, 48.99),
                _fw_word(26, "유형이", 48.99, 49.49),
                _fw_word(27, "아니더라도", 49.49, 49.97),
                _fw_word(28, "결국", 49.97, 50.21),
                _fw_word(29, "핵심은", 50.21, 50.75),
                _fw_word(30, "이겁니다.", 50.75, 51.11),
                _fw_word(31, "신뢰와", 51.25, 51.67),
                _fw_word(32, "증명,", 51.67, 52.19),
                _fw_word(33, "그리고", 52.19, 52.45),
                _fw_word(34, "혜택.", 52.45, 52.91),
            ],
        }
        resolutions = {
            6: {
                "spoken_transcript": "제품 제작 과정을 보여주는 콘텐츠죠. 세 번째, 비포앤애프터. 제품을 사용한 본인 혹은 고객의 변화를 보여주세요. 만약 두 유형이 아니더라도 결국 핵심은",
            },
            7: {
                "spoken_transcript": "만약 두 유형이 아니더라도 결국 핵심은 이겁니다. 신뢰 증명 혜택.",
            },
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[6]["spoken_transcript"],
            "제품 제작 과정에서 벌어진 사건, 사고, 극복 과정 등을 보여주는 콘텐츠죠. 세 번째, 비포앤애프터. 제품을 사용한 본인 혹은 고객의 변화를 보여주세요.",
        )
        self.assertEqual(
            timeline[7]["spoken_transcript"],
            "만약 두 유형이 아니더라도 결국 핵심은 이겁니다. 신뢰 증명 혜택.",
        )

    def test_full_timeline_removes_completed_boundary_prefix_from_next_scene(self):
        evidence = {
            "scenes": [
                {"scene_number": 3, "start_time_sec": 10.0, "end_time_sec": 20.0},
                {"scene_number": 4, "start_time_sec": 20.0, "end_time_sec": 30.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "업무", 17.22, 17.6),
                _fw_word(2, "과정이나", 17.6, 18.02),
                _fw_word(3, "서비스를", 18.02, 18.52),
                _fw_word(4, "보여주거나", 18.52, 19.02),
                _fw_word(5, "고객", 19.02, 19.5),
                _fw_word(6, "사례를", 19.5, 19.86),
                _fw_word(7, "보여주는", 19.86, 20.26),
                _fw_word(8, "영상이", 20.26, 20.68),
                _fw_word(9, "있습니다", 20.68, 20.88),
                _fw_word(10, "세", 20.88, 21.24),
                _fw_word(11, "번째,", 21.24, 21.52),
                _fw_word(12, "정보성", 21.74, 22.26),
                _fw_word(13, "릴스", 22.26, 22.68),
            ],
        }
        resolutions = {
            3: {"spoken_transcript": "업무 과정이나 서비스를 보여주거나 고객 사례를 보여주는 영상이 있습니다."},
            4: {"spoken_transcript": "고객 사례를 보여주는 영상이 있습니다. 세 번째, 정보성 릴스."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[3]["spoken_transcript"],
            "업무 과정이나 서비스를 보여주거나 고객 사례를 보여주는 영상이 있습니다.",
        )
        self.assertEqual(timeline[4]["spoken_transcript"], "세 번째, 정보성 릴스.")

    def test_full_timeline_restores_fw_only_hole_between_llm_sentences(self):
        evidence = {
            "scenes": [
                {"scene_number": 2, "start_time_sec": 3.0, "end_time_sec": 11.0},
                {"scene_number": 3, "start_time_sec": 11.0, "end_time_sec": 20.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "이", 9.12, 9.32),
                _fw_word(2, "일을", 9.32, 9.66),
                _fw_word(3, "어떻게", 9.66, 9.88),
                _fw_word(4, "시작하게", 9.88, 10.42),
                _fw_word(5, "되었는지", 10.42, 10.74),
                _fw_word(6, "보여주는", 10.74, 11.1),
                _fw_word(7, "거죠", 11.1, 11.3),
                _fw_word(8, "여기", 11.3, 11.62),
                _fw_word(9, "보이는", 11.62, 11.92),
                _fw_word(10, "이런", 11.92, 12.24),
                _fw_word(11, "구조들을", 12.24, 12.72),
                _fw_word(12, "추천드려요", 12.72, 13.26),
                _fw_word(13, "두", 13.26, 13.38),
                _fw_word(14, "번째,", 13.38, 13.68),
                _fw_word(15, "권위", 13.92, 14.36),
                _fw_word(16, "입증", 14.36, 14.6),
                _fw_word(17, "콘텐츠", 14.6, 15.06),
            ],
        }
        resolutions = {
            2: {"spoken_transcript": "이 일을 어떻게 시작하게 되었는지 보여주는 거죠."},
            3: {"spoken_transcript": "두 번째, 권위 입증 콘텐츠."},
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[3]["spoken_transcript"],
            "여기 보이는 이런 구조들을 추천드려요 두 번째, 권위 입증 콘텐츠.",
        )

    def test_full_timeline_restores_fw_internal_compression_hole(self):
        evidence = {
            "scenes": [
                {"scene_number": 6, "start_time_sec": 37.0, "end_time_sec": 44.0},
            ],
            "speech_confirmation_segments": [
                _fw_word(1, "두", 37.21, 37.33),
                _fw_word(2, "번째,", 37.33, 37.69),
                _fw_word(3, "제품", 37.95, 38.25),
                _fw_word(4, "제작", 38.25, 38.79),
                _fw_word(5, "과정을", 38.79, 39.15),
                _fw_word(6, "보여주는", 39.15, 39.49),
                _fw_word(7, "콘텐츠.", 39.49, 39.93),
                _fw_word(8, "제품", 40.07, 40.23),
                _fw_word(9, "제작", 40.23, 40.59),
                _fw_word(10, "과정에서", 40.59, 40.95),
                _fw_word(11, "벌어진", 40.95, 41.37),
                _fw_word(12, "사건,", 41.37, 41.67),
                _fw_word(13, "사고,", 41.71, 42.01),
                _fw_word(14, "극복", 42.09, 42.43),
                _fw_word(15, "과정", 42.43, 42.83),
                _fw_word(16, "등을", 42.83, 43.05),
                _fw_word(17, "보여주는", 43.05, 43.33),
                _fw_word(18, "콘텐츠죠.", 43.33, 43.85),
            ],
        }
        resolutions = {
            6: {
                "spoken_transcript": "두 번째, 제품 제작 과정을 보여주는 콘텐츠. 제품 제작 과정을 보여주는 콘텐츠죠.",
            },
        }

        timeline = build_full_timeline_resolutions(evidence=evidence, resolutions=resolutions)

        self.assertEqual(
            timeline[6]["spoken_transcript"],
            "두 번째, 제품 제작 과정을 보여주는 콘텐츠. 제품 제작 과정에서 벌어진 사건, 사고, 극복 과정 등을 보여주는 콘텐츠죠.",
        )

    def test_subtitle_dominant_ignores_faster_whisper_words_for_spoken_transcript(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 6.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [_segment(1, "ON_SCREEN_TEXT", 0.0, 6.0, "화면에 보인 자막")]
        )
        transcript_payload["speech_confirmation_segments"] = [
            _segment(1, "SPEECH", 0.0, 6.0, "위스퍼가 잘못 들은 문장")
        ]

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "위스퍼가 잘못 들은 문장",
                        "display_script": "화면에 보인 자막",
                        "reason": "FW 단어를 그대로 사용",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["spoken_transcript"], "")
        self.assertEqual(scene_transcript["display_script"], "화면에 보인 자막")

    def test_falls_back_when_display_script_uses_speech_text_not_subtitle_text(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 6.0, "기존 문장")], include_api=True)
        transcript_payload = _transcript_payload(
            [
                _segment(1, "SPEECH", 0.0, 6.0, "실제로 들린 나레이션"),
                _segment(2, "ON_SCREEN_TEXT", 0.0, 6.0, "화면에 보인 자막"),
            ]
        )

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "실제로 들린 나레이션",
                        "display_script": "실제로 들린 나레이션",
                        "reason": "나레이션 문장을 자막으로 잘못 사용",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["display_script"], "기존 문장")

    def test_falls_back_when_resolution_uses_persistent_overlay(self):
        persistent = "항상 보이는 고정 영상 제목"
        scenes = [
            _scene(index, float(index * 10), float(index * 10 + 5), f"{index}번 기존 문장")
            for index in range(1, 11)
        ]
        normalized_payload = _normalized_payload(scenes, include_api=True)
        segments = [
            _segment(index, "ON_SCREEN_TEXT", float(index * 10), float(index * 10 + 5), persistent)
            for index in range(1, 8)
        ]
        transcript_payload = _transcript_payload(segments)

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=lambda evidence: {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": "",
                        "display_script": persistent,
                        "reason": "고정 오버레이를 잘못 사용",
                        "confidence": "PARTIAL",
                    }
                ],
            },
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertEqual(scene_transcript["display_script"], "1번 기존 문장")

    def test_uses_full_speech_text_beyond_candidate_limit(self):
        normalized_payload = _normalized_payload([_scene(1, 0.0, 18.0, "기존 문장")], include_api=True)
        segments = [
            _segment(index, "SPEECH", float(index), float(index + 0.5), f"{index}번째 나레이션")
            for index in range(1, 11)
        ]
        transcript_payload = _transcript_payload(segments)

        def _resolve(evidence):
            scene = evidence["scenes"][0]
            self.assertEqual(len(scene["speech_candidates"]), 8)
            self.assertIn("9번째 나레이션", scene["speech_full_text"])
            self.assertIn("10번째 나레이션", scene["speech_full_text"])
            return {
                "version": "scene_script_resolution.v1",
                "scenes": [
                    {
                        "scene_number": 1,
                        "spoken_transcript": scene["speech_full_text"],
                        "display_script": "",
                        "reason": "전체 speech_full_text 기반",
                        "confidence": "OBSERVED",
                    }
                ],
            }

        resolved = resolve_scene_display_scripts_from_transcript_evidence(
            normalized_payload=normalized_payload,
            transcript_payload=transcript_payload,
            model_name="gemini-test",
            generate_resolution=_resolve,
        )

        scene_transcript = resolved["normalized_analysis_tabs"]["structure"]["scenes"][0]["scene_transcript"]
        self.assertIn("10번째 나레이션", scene_transcript["spoken_transcript"])
        self.assertEqual(scene_transcript["display_script"], "")


def _normalized_payload(scenes: list[dict], *, include_api: bool = False) -> dict:
    payload = {"normalized_analysis_tabs": {"structure": {"scenes": scenes}}}
    if include_api:
        payload["benchmark_scene_transcripts"] = {
            "version": "benchmark_scene_transcripts.v2",
            "language": "ko",
            "scene_count": len(scenes),
            "scenes": [_api_scene(scene) for scene in scenes],
        }
    return payload


def _scene(scene_number: int, start: float, end: float, display_script: str) -> dict:
    return {
        "scene_number": scene_number,
        "scene_role": "hook" if scene_number == 1 else "proof_or_demo",
        "time_range": f"{start:.0f}-{end:.0f}",
        "start_time_sec": start,
        "end_time_sec": end,
        "duration_sec": end - start,
        "visual_summary": f"{scene_number}번 합성 장면",
        "narration_excerpt": display_script,
        "scene_transcript": {
            "spoken_transcript": display_script,
            "on_screen_text": [],
            "display_script": display_script,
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
        "time_range": scene["time_range"],
        "start_time_sec": scene["start_time_sec"],
        "end_time_sec": scene["end_time_sec"],
        "duration_sec": scene["duration_sec"],
        "visual_summary": scene["visual_summary"],
        **transcript,
    }


def _transcript_payload(segments: list[dict]) -> dict:
    return {
        "version": "benchmark_transcript.v2",
        "language": "ko",
        "segments": segments,
    }


def _segment(index: int, segment_type: str, start: float, end: float, text: str) -> dict:
    return {
        "index": index,
        "type": segment_type,
        "start_time_sec": start,
        "end_time_sec": end,
        "text": text,
        "confidence": "OBSERVED",
    }


def _fw_word(index: int, text: str, start: float, end: float) -> dict:
    return {
        "index": index,
        "type": "SPEECH",
        "start_time_sec": start,
        "end_time_sec": end,
        "text": text,
        "confidence": "OBSERVED",
        "notes": "faster-whisper-word",
    }


if __name__ == "__main__":
    unittest.main()
