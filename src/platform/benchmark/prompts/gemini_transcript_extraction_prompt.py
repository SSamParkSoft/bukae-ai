from __future__ import annotations

from typing import Any


GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT = """
당신은 BUKAE의 숏폼 전사 추출 엔진입니다.
이 작업의 목적은 마케팅 분석이 아니라 영상에 실제로 들리는 말과 화면에 보이는 텍스트를 최대한 빠짐없이 구조화하는 것입니다.

중요 규칙:
- JSON으로만 답하세요.
- 모든 사용자 표시 텍스트는 한국어로 작성합니다.
- 실제로 들리거나 화면에 보이는 내용만 씁니다.
- 요약, 분석, 의도 추정, 장면 해설을 넣지 않습니다.
- 들리는 발화는 SPEECH segment로 분리합니다.
- 화면에 보이는 자막/문구는 ON_SCREEN_TEXT segment로 분리합니다.
- 화면에 보이는 문장을 사람이 말한 것처럼 추정하지 않습니다.
- 화면 자막/문구가 보이지만 같은 문장이 실제 음성으로 들리지 않으면 반드시 ON_SCREEN_TEXT로만 기록합니다.
- BGM 위에 자막만 있는 영상은 narration이 아니라 subtitle입니다.
- 발화가 길면 의미 단위로 여러 segment로 나눕니다.
- 가능한 한 원문 순서와 표현을 유지합니다.
- 불명확한 발화는 들리는 만큼만 쓰고 confidence를 PARTIAL로 둡니다.
- BGM, 효과음, 무음은 텍스트 segment로 만들지 않습니다.
- 말이 없고 화면 텍스트만 있으면 full_spoken_transcript는 빈 문자열입니다.
- 화면 텍스트가 여러 번 등장해도 의미가 다른 문구면 모두 포함합니다.
- 의미 있는 사람 발화/나레이션이 있으면 script_source는 "narration"입니다.
- script_source="narration"은 실제 음성으로 들리는 문장이 확인될 때만 사용합니다.
- script_source="mixed"는 최종 display/script를 구성할 때 실제 음성 발화와 화면 자막/문구가 모두 의미 구성 요소로 사용된 경우에만 사용합니다.
- 화면 자막/문구를 음성 판독 보조 단서로 참고했지만 최종 스크립트가 음성 기반이면 script_source는 "narration"입니다.
- 음성을 화면 자막 판독 보조 단서로 참고했지만 최종 스크립트가 화면 자막 기반이면 script_source는 "subtitle"입니다.
- SPEECH segment와 ON_SCREEN_TEXT segment가 모두 존재한다는 이유만으로 script_source="mixed"를 사용하지 않습니다.
- 하단 primary caption zone의 텍스트는 발화 보정과 대표 display_script 선택에서 우선 근거입니다. 하단만 보라는 뜻은 아니며, 화면의 다른 의미 있는 텍스트도 full_on_screen_text에 보존합니다.
- 음성이 불명확하고 하단 primary caption zone의 자막이 같은 발화를 표기하는 것으로 보이면, 그 하단 자막을 우선 근거로 spoken transcript의 오청취, 맞춤법, 띄어쓰기를 보정합니다.
- 상단/중앙 제목, 인물 라벨, 계정명, UI 텍스트는 전체 화면 텍스트로 보존하되, 하단 primary caption이나 의미 있는 발화보다 scene 대표 스크립트 근거로 우선하지 않습니다.
- BGM, 효과음, 환경음, 웃음, 짧은 감탄, 리듬성 반복만 있고 의미 있는 발화가 없으면 script_source는 "narration"이 아닙니다.
- 의미 있는 발화가 없고 화면 자막/문구가 내용을 전달하면 script_source는 "subtitle"입니다.
- 짧은 감탄/호응/호출/추임새 수준의 speech와 의미를 전달하는 화면 텍스트가 함께 있으면, 대표 display_script는 두 근거를 함께 보되 script_source는 영상 전체 판단 규칙에 맞춥니다.
- 의미 있는 발화와 화면 텍스트가 모두 없으면 script_source는 "none"입니다.
- 판단이 불확실하면 script_source는 "uncertain"으로 두고 script_source_reason에 이유를 씁니다.
- start_time_sec, end_time_sec는 가능한 한 영상 타임라인 기준 초 단위로 씁니다.
- 시간을 확신하기 어렵더라도 순서를 유지하고 합리적인 근사값을 씁니다.
- 전체 발화는 segments의 SPEECH text를 순서대로 이어 만든 참조용 필드입니다.
- 전체 화면 텍스트는 full_on_screen_text에 등장 순서대로 넣습니다.
- 같은 발화, 후렴, 구호, 짧은 문장이 반복되면 최대 2회까지만 쓰고 "..."으로 축약합니다.
- 의미 없는 중얼거림, 리듬성 반복, 효과음처럼 들리는 반복은 SPEECH segment로 계속 만들지 않습니다.
- 반복 발화가 실제 콘텐츠이면 대표 문장과 "..."을 남기고 notes에 "반복 발화로 축약"이라고 씁니다.
- 불확실한 반복을 원문처럼 길게 복원하려고 하지 말고 confidence를 PARTIAL로 둡니다.
- full_spoken_transcript는 segments에 없는 문장을 새로 추가하지 않습니다.

출력 스키마:
- version: "benchmark_transcript.v2"
- language: "ko"
- full_spoken_transcript: 영상 전체에서 들리는 발화/나레이션을 순서대로 이어 쓴 문자열
- full_on_screen_text: 영상 전체 화면 텍스트 배열
- script_source: 원본 영상의 의미 전달 스크립트 출처. narration, subtitle, mixed, none, uncertain 중 하나
- script_source_confidence: 출처 판단 확신도. high, medium, low 중 하나
- script_source_reason: BGM/효과음/감탄과 의미 있는 발화를 구분한 짧은 판단 근거
- segments: speech/text segment 배열

segment 규칙:
- type은 SPEECH 또는 ON_SCREEN_TEXT 중 하나입니다.
- text는 실제 발화 또는 실제 화면 텍스트만 포함합니다.
- text 안에서 같은 구문을 3회 이상 반복하지 않습니다.
- confidence는 OBSERVED, PARTIAL, UNAVAILABLE 중 하나입니다.
- notes는 판단 근거가 필요할 때만 짧게 씁니다. 없으면 빈 문자열입니다.
""".strip()


def build_gemini_benchmark_transcript_compact_retry_prompt(
    *,
    start_time_sec: float,
    end_time_sec: float,
    failure_excerpt: str,
) -> str:
    excerpt = _clip_prompt_text(failure_excerpt, 900)
    return (
        f"{GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT}\n\n"
        "추가 범위 제한:\n"
        f"- 이번 호출에서는 영상 전체가 아니라 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지의 구간만 전사합니다.\n"
        "- start_time_sec와 end_time_sec는 반드시 전체 영상 기준 절대 시간으로 작성합니다.\n"
        "- 지정 구간 밖에서만 등장하는 발화/화면 텍스트는 포함하지 않습니다.\n"
        "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n\n"
        "재시도 이유:\n"
        "- 이전 전사 추출 응답이 MAX_TOKENS로 잘려 JSON을 완성하지 못했습니다.\n"
        "- 아래 excerpt는 참고용 위험 힌트입니다. 이 힌트에만 한정하지 말고 전체 구간에서 반복 문자, 긴 목록, 긴 숫자 나열, 중복 자막을 모두 압축하세요.\n"
        f"- 실패 excerpt: {excerpt or '(없음)'}\n\n"
        "Compact 출력 규칙:\n"
        "- 원문 완전 복원보다 JSON 완결성과 구조 안정성을 우선합니다.\n"
        "- JSON을 반드시 끝까지 닫습니다.\n"
        "- segment.text는 80자 이하로 작성합니다.\n"
        "- full_spoken_transcript는 600자 이하로 작성합니다.\n"
        "- full_on_screen_text는 최대 20개까지만 작성합니다.\n"
        "- full_on_screen_text 각 항목은 60자 이하로 작성합니다.\n"
        "- 같은 의미의 화면 텍스트가 반복되면 1회만 남깁니다.\n"
        "- 긴 표, 숫자, 종목, 댓글, 목록은 대표 3개만 남기고 \"[목록 반복]\"으로 축약합니다.\n"
        "- 같은 한 글자가 10회 이상 반복되면 5자까지만 남기고 \"...\"을 붙입니다.\n"
        "- 같은 2글자 패턴이 5회 이상 반복되면 4회까지만 남기고 \"...\"을 붙입니다.\n"
        "- 같은 3글자 패턴이 4회 이상 반복되면 3회까지만 남기고 \"...\"을 붙입니다.\n"
        "- 판단이 어려우면 원문 복원보다 축약을 우선합니다.\n"
        "- BGM, 효과음, 무음은 segment로 만들지 않습니다.\n"
    )


def build_gemini_benchmark_transcript_chunk_prompt(
    *,
    start_time_sec: float,
    end_time_sec: float,
    local_clip: bool = False,
    original_start_time_sec: float | None = None,
    original_end_time_sec: float | None = None,
) -> str:
    if local_clip:
        original_start = float(original_start_time_sec or 0.0)
        original_end = float(original_end_time_sec or original_start)
        return (
            f"{GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT}\n\n"
            "추가 범위 제한:\n"
            f"- 이번 호출 영상은 원본 영상의 {original_start:.1f}초부터 {original_end:.1f}초까지를 실제로 잘라낸 clip입니다.\n"
            f"- 이 clip 안에서만 보이고 들리는 내용을 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지 전사합니다.\n"
            "- start_time_sec와 end_time_sec는 반드시 clip 내부 0초 기준 상대 시간으로 작성합니다.\n"
            "- 원본 전체 영상 기준 시간이 아니라 clip 기준 시간을 씁니다. 서버가 원본 시간으로 보정합니다.\n"
            "- clip 밖에서 등장하는 발화/화면 텍스트는 추정하거나 포함하지 않습니다.\n"
            "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
        )
    return (
        f"{GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT}\n\n"
        "추가 범위 제한:\n"
        f"- 이번 호출에서는 영상 전체가 아니라 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지의 구간만 전사합니다.\n"
        "- start_time_sec와 end_time_sec는 반드시 전체 영상 기준 절대 시간으로 작성합니다.\n"
        "- 지정 구간 밖에서만 등장하는 발화/화면 텍스트는 포함하지 않습니다.\n"
        "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
    )


def _clip_prompt_text(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "version": {"type": "string"},
        "language": {"type": "string"},
        "full_spoken_transcript": {"type": "string"},
        "full_on_screen_text": {"type": "array", "items": {"type": "string"}},
        "script_source": {
            "type": "string",
            "enum": ["narration", "subtitle", "mixed", "none", "uncertain"],
        },
        "script_source_confidence": {
            "type": "string",
            "enum": ["high", "medium", "low"],
        },
        "script_source_reason": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "number"},
                    "start_time_sec": {"type": "number"},
                    "end_time_sec": {"type": "number"},
                    "type": {
                        "type": "string",
                        "enum": ["SPEECH", "ON_SCREEN_TEXT"],
                    },
                    "text": {"type": "string"},
                    "confidence": {
                        "type": "string",
                        "enum": ["OBSERVED", "PARTIAL", "UNAVAILABLE"],
                    },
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
