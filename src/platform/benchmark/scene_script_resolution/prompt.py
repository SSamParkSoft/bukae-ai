from __future__ import annotations

import json
from typing import Any


def build_scene_script_resolution_prompt(evidence: dict[str, Any]) -> str:
    evidence_json = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
    return f"""
너는 숏폼 레퍼런스 분석 결과의 자막 탭 문장을 정리하는 편집자다.
아래 scene별 evidence에는 분리 추출된 전체 나레이션(speech_full_text), 전체 화면 자막(subtitle_full_text),
시간 확인용 일부 후보(speech_candidates/subtitle_candidates), 그리고 음성 인식 확인 신호(speech_presence_signal)가 있다.

목표:
- 각 scene의 spoken_transcript와 display_script를 독립적으로 정리한다.
- spoken_transcript는 speech_full_text/speech_candidates 기반 나레이션 문장만 사용한다.
- display_script는 subtitle_full_text/subtitle_candidates 기반 화면 자막 문장만 사용한다.
- candidates만 보지 말고 speech_full_text/subtitle_full_text 전체를 기준으로 판단한다.
- speech_presence_signal.present가 true면 해당 scene 또는 영상 구간에 실제 발화가 있었을 가능성이 높다는 강한 신호로 본다.
- 단, speech_presence_signal.candidates의 text는 faster-whisper 확인용 결과라 단어/문장 표기가 부정확할 수 있다. 이 text를 그대로 복사하거나 최종 문구의 단독 근거로 쓰지 않는다.
- speech_full_text가 비었거나 짧아도 speech_presence_signal.present가 true이고 subtitle_full_text에 해당 문구가 있으면, 그 화면 자막 문구가 실제로 말해졌을 가능성을 재검토해 spoken_transcript에 넣을 수 있다.
- 반대로 subtitle_full_text에는 있지만 speech_presence_signal과 전체 발화 문맥상 실제 발화로 보기 어려운 꼬리 문구/예고/장식 문구는 spoken_transcript에서 제외한다.
- 나레이션과 자막이 같은 의미여도 서로 합치거나 우선순위를 정하지 않는다.
- speech_full_text에만 있는 문장을 display_script에 넣지 않는다.
- subtitle_full_text에만 있는 문장은 원칙적으로 spoken_transcript에 넣지 않는다. 예외는 speech_presence_signal.present가 true라 실제 발화 가능성이 확인되는 경우뿐이다.
- 해당 source가 없으면 해당 필드는 빈 문자열로 둔다.
- persistent_overlay_candidates는 고정 오버레이이므로 display_script에 넣지 않는다.
- 문장 순서와 원래 말맛을 최대한 보존한다. 과하게 요약하거나 새 문장을 만들지 않는다.

반드시 JSON만 반환한다.

입력 evidence:
{evidence_json}
""".strip()
