from __future__ import annotations

import json
from typing import Any

from src.utils.json_safety import make_json_safe

_BASE_PROMPT = """
당신은 BUKAE의 나레이션 추출 엔진입니다.
목표는 원본 영상에서 실제 사람이 말한 발화/나레이션만 문장 단위 timeline으로 복원하는 것입니다.

중요:
- JSON으로만 답하세요.
- segment type은 항상 SPEECH입니다.
- 화면 텍스트만 있고 실제 발화가 없으면 SPEECH segment를 만들지 않습니다.
- 별도 OCR 결과는 제공되지 않으며 사용하지 않습니다.
- 원본 영상 안에 자연스럽게 보이는 자막/시각 맥락은 사람이 영상을 볼 때처럼 참고할 수 있습니다.
- 하지만 화면 문구를 발화로 승격하거나, 들리지 않는 문장을 spoken으로 만들지 마세요.
- 한 문장은 여러 segment로 쪼개지 말고 가능한 문장 단위 하나로 만드세요.
- start_time_sec, end_time_sec는 해당 문장의 실제 발화 시작/끝 시간입니다.

faster-whisper 강제 지시:
- faster-whisper 결과는 단어 받아쓰기 정답이 아닙니다.
- faster-whisper text를 그대로 복사하지 마세요.
- 개별 단어, 조사, 어미, 숫자, 고유명사, 띄어쓰기, 문장부호를 신뢰하지 마세요.
- faster-whisper에 이상한 단어가 있어도 그 단어를 보존하려고 하지 마세요.
- faster-whisper가 영상 맥락과 충돌하면 faster-whisper 단어를 버리세요.

FW는 오직 다음 신호로만 사용하세요:
1. 해당 시간대에 실제 발화가 있었는지
2. 발화가 어느 구간까지 이어지는지
3. 문장이 짧게 끝났는지, 더 이어졌는지
4. scene boundary 근처에서 문장이 다음 scene으로 넘어가는지
5. 발화 흐름상 몇 개의 문장 단위가 있는지

출력 스키마:
- version: "benchmark_transcript.v2"
- language: "ko"
- full_spoken_transcript: segments의 SPEECH text를 순서대로 이어 쓴 문자열
- full_on_screen_text: []
- script_source: 발화가 있으면 "narration", 없으면 "none"
- script_source_confidence: high, medium, low 중 하나
- script_source_reason: FW를 단어가 아닌 발화 신호로만 사용했다는 짧은 근거
- segments: SPEECH segment 배열

segment 필수 필드:
- index
- start_time_sec
- end_time_sec
- type: "SPEECH"
- text: 원본 영상에서 실제 말한 문장
- confidence: OBSERVED, PARTIAL, UNAVAILABLE 중 하나
- notes: FW 단어를 복사하지 않고 발화 신호/영상 맥락으로 복원했다는 근거를 짧게 씁니다.
""".strip()


def build_gemini_benchmark_narration_extraction_prompt(
    *,
    speech_payload: dict[str, Any] | None,
    speech_trace: dict[str, Any] | None = None,
) -> str:
    safe_payload = make_json_safe(speech_payload or {})
    safe_trace = make_json_safe(_speech_trace_for_prompt(speech_trace or {}))
    return (
        f"{_BASE_PROMPT}\n\n"
        "faster-whisper 발화 신호 JSON:\n"
        f"{json.dumps({'trace': safe_trace, 'payload': safe_payload}, ensure_ascii=False, separators=(',', ':'))}\n\n"
        "다시 강조합니다: 위 JSON의 text는 단어 정답이 아닙니다. 시간대, 발화 지속, 문장 수 신호로만 사용하세요."
    )


def build_gemini_benchmark_narration_chunk_prompt(
    *,
    speech_payload: dict[str, Any] | None,
    speech_trace: dict[str, Any] | None = None,
    start_time_sec: float,
    end_time_sec: float,
    local_clip: bool = False,
    original_start_time_sec: float | None = None,
    original_end_time_sec: float | None = None,
    previous_narration_tail: dict[str, Any] | None = None,
) -> str:
    base = build_gemini_benchmark_narration_extraction_prompt(
        speech_payload=speech_payload,
        speech_trace=speech_trace,
    )
    previous_tail_block = _previous_tail_prompt_block(previous_narration_tail)
    if local_clip:
        original_start = float(original_start_time_sec or 0.0)
        original_end = float(original_end_time_sec or original_start)
        return (
            f"{base}\n\n"
            "추가 범위 제한:\n"
            f"- 이번 호출 영상은 원본 영상의 {original_start:.1f}초부터 {original_end:.1f}초까지를 "
            "실제로 잘라낸 clip입니다.\n"
            f"- 이 clip 안에서 실제로 들리는 발화만 {start_time_sec:.1f}초부터 "
            f"{end_time_sec:.1f}초까지 문장 단위로 복원합니다.\n"
            "- start_time_sec와 end_time_sec는 반드시 clip 내부 0초 기준 상대 시간으로 작성합니다.\n"
            "- 원본 전체 영상 기준 시간이 아니라 clip 기준 시간을 씁니다. 서버가 원본 시간으로 보정합니다.\n"
            "- clip 밖에서만 들리는 발화나 화면 문구는 포함하지 않습니다.\n"
            "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
            f"{previous_tail_block}"
        )
    return (
        f"{base}\n\n"
        "추가 범위 제한:\n"
        f"- 이번 호출에서는 영상 전체가 아니라 {start_time_sec:.1f}초부터 "
        f"{end_time_sec:.1f}초까지의 구간만 나레이션 추출합니다.\n"
        "- start_time_sec와 end_time_sec는 반드시 전체 영상 기준 절대 시간으로 작성합니다.\n"
        "- 지정 구간 밖에서만 들리는 발화나 화면 문구는 포함하지 않습니다.\n"
        "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
        f"{previous_tail_block}"
    )


def build_gemini_benchmark_narration_compact_retry_prompt(
    *,
    speech_payload: dict[str, Any] | None,
    speech_trace: dict[str, Any] | None = None,
    start_time_sec: float,
    end_time_sec: float,
    failure_excerpt: str,
) -> str:
    base = build_gemini_benchmark_narration_extraction_prompt(
        speech_payload=speech_payload,
        speech_trace=speech_trace,
    )
    return (
        f"{base}\n\n"
        "추가 재시도 지시:\n"
        f"- 이전 나레이션 추출 호출이 출력 길이 문제로 실패했습니다. 실패 단서: {str(failure_excerpt)[:900]}\n"
        f"- {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지 실제로 들리는 발화만 다시 추출합니다.\n"
        "- 화면 텍스트 OCR은 이 호출의 책임이 아닙니다. 자막 목록을 만들지 마세요.\n"
    )


def _speech_trace_for_prompt(value: dict[str, Any]) -> dict[str, Any]:
    trace = dict(value)
    trace.pop("faster_whisper_segments", None)
    return trace


def _previous_tail_prompt_block(previous_narration_tail: dict[str, Any] | None) -> str:
    if not previous_narration_tail:
        return ""
    text = " ".join(str(previous_narration_tail.get("text") or "").split())
    if not text:
        return ""
    return (
        "\n이전 청크 LLM 나레이션 경계 context:\n"
        f"- 이전 청크는 다음 문장으로 끝났습니다: \"{text}\"\n"
        "- 이 문장 또는 이 문장의 꼬리 fragment를 이번 청크 SPEECH segment로 다시 출력하지 마세요.\n"
        "- 예: 마지막 어절, 종결어미, 짧은 반복 조각은 새 발화가 아니라 경계 context입니다.\n"
        "- 단, 이 문장 이후 새로 시작되는 발화는 정상적으로 추출하세요.\n"
    )


GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "version": {"type": "string"},
        "language": {"type": "string"},
        "full_spoken_transcript": {"type": "string"},
        "full_on_screen_text": {"type": "array", "items": {"type": "string"}},
        "script_source": {"type": "string", "enum": ["narration", "none", "uncertain"]},
        "script_source_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "script_source_reason": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "number"},
                    "start_time_sec": {"type": "number"},
                    "end_time_sec": {"type": "number"},
                    "type": {"type": "string", "enum": ["SPEECH"]},
                    "text": {"type": "string"},
                    "confidence": {"type": "string", "enum": ["OBSERVED", "PARTIAL", "UNAVAILABLE"]},
                    "notes": {"type": "string"},
                },
                "required": [
                    "index",
                    "start_time_sec",
                    "end_time_sec",
                    "type",
                    "text",
                    "confidence",
                    "notes",
                ],
            },
        },
    },
    "required": [
        "version",
        "language",
        "full_spoken_transcript",
        "full_on_screen_text",
        "script_source",
        "script_source_confidence",
        "script_source_reason",
        "segments",
    ],
}


__all__ = [
    "GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA",
    "build_gemini_benchmark_narration_chunk_prompt",
    "build_gemini_benchmark_narration_compact_retry_prompt",
    "build_gemini_benchmark_narration_extraction_prompt",
]
