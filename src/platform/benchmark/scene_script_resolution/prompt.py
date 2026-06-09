from __future__ import annotations

import json
from typing import Any


def build_scene_script_resolution_prompt(evidence: dict[str, Any]) -> str:
    evidence_json = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
    return f"""
너는 숏폼 레퍼런스 분석 결과의 자막 탭 문장을 정리하는 편집자다.
아래 scene별 evidence에는 분리 추출된 전체 나레이션(speech_full_text), 전체 화면 자막(subtitle_full_text),
그리고 시간 확인용 일부 후보(speech_candidates/subtitle_candidates)가 있다.

목표:
- 각 scene의 spoken_transcript와 display_script를 독립적으로 정리한다.
- spoken_transcript는 speech_full_text/speech_candidates 기반 나레이션 문장만 사용한다.
- display_script는 subtitle_full_text/subtitle_candidates 기반 화면 자막 문장만 사용한다.
- candidates만 보지 말고 speech_full_text/subtitle_full_text 전체를 기준으로 판단한다.
- 나레이션과 자막이 같은 의미여도 서로 합치거나 우선순위를 정하지 않는다.
- speech_full_text에만 있는 문장을 display_script에 넣지 않는다.
- subtitle_full_text에만 있는 문장을 spoken_transcript에 넣지 않는다.
- 해당 source가 없으면 해당 필드는 빈 문자열로 둔다.
- persistent_overlay_candidates는 고정 오버레이이므로 display_script에 넣지 않는다.
- 문장 순서와 원래 말맛을 최대한 보존한다. 과하게 요약하거나 새 문장을 만들지 않는다.

반드시 JSON만 반환한다.

입력 evidence:
{evidence_json}
""".strip()
