# ruff: noqa: E501
from __future__ import annotations

import json
from typing import Any


def build_scene_script_resolution_prompt(
    evidence: dict[str, Any],
    *,
    validation_error: str = "",
    validation_snapshot: dict[str, Any] | None = None,
    inference_mode: bool = False,
) -> str:
    evidence_json = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
    validation_guidance = ""
    sentence_assignment_guidance = ""
    display_unit_assignment_guidance = ""
    if isinstance(evidence.get("sentence_assignment_retry"), dict):
        retry_json = json.dumps(
            evidence.get("sentence_assignment_retry") or {},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        sentence_assignment_guidance = f"""

문장 유닛 재배정 모드:
- 아래 sentence_assignment_retry는 원문에서 추출됐지만 최종 scene에 배정되지 않은 문장/구절을 포함한다.
- route가 mixed_narration_subtitle이면 primary_field=spoken 문장을 먼저 후보 scene에 다시 배정한다.
- route가 subtitle_dominant이면 primary_field=display 문장을 후보 scene에 다시 배정한다. 이 경우 나레이션을 기다리거나 spoken을 기준으로 삼지 않는다.
- candidate_scenes의 current_sentences와 unassigned_sentences를 함께 보고 후보 scene 안에서 다시 나눈다.
- 한 scene에는 여러 sentence_id가 들어갈 수 있다.
- 각 sentence_id는 중복 없이 최대 한 번만 사용한다.
- 제공된 문장/구절은 명시적으로 ignored가 아닌 한 빠짐없이 사용한다.
- 가능한 문장 경계에서 scene을 나누고, scene 길이는 원래 time_range 흐름을 유지한다.
- 응답 scene에는 spoken_sentence_ids/display_sentence_ids를 포함한다.

sentence_assignment_retry:
{retry_json}
""".rstrip()
    if isinstance(evidence.get("display_unit_assignment_retry"), dict):
        retry_json = json.dumps(
            evidence.get("display_unit_assignment_retry") or {},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        display_unit_assignment_guidance = f"""

자막 유닛 재배정 모드:
- 아래 display_unit_assignment_retry는 원문 OCR에서 추출됐지만 최종 scene display_unit_ids에 빠졌거나 중복 배정된 d_### 유닛을 포함한다.
- 이 모드에서 scene 배정 판단은 LLM이 한다. 서버는 결과의 id 누락/중복만 검증한다.
- candidate_scenes의 spoken_transcript/current_display_units와 display_units의 시간 흐름을 함께 보고 어느 scene에 들어갈지 다시 정한다.
- 한 scene에는 여러 display_unit_id가 들어갈 수 있고, 한 문장/구절이 여러 unit으로 구성될 수 있다.
- 각 non-overlay display_unit_id는 정확히 한 scene에만 들어가야 한다.
- 입력에 없는 d_### id를 만들지 말고, 입력 unit의 의미 범위 밖 문장을 추가하지 않는다.
- 짧은 앞 scene에 긴 자막 흐름을 몰아넣지 말고, scene 시간대와 문장 흐름이 맞는 곳에 배정한다.
- 응답 scene에는 display_unit_ids를 포함한다. 가능하면 display_sentence_ids도 함께 포함한다.
- spoken_transcript/spoken_unit_ids는 이 retry의 수정 대상이 아니면 기존 흐름을 유지한다.

display_unit_assignment_retry:
{retry_json}
""".rstrip()
    if inference_mode:
        snapshot_json = json.dumps(validation_snapshot or {}, ensure_ascii=False, separators=(",", ":"))
        constraints_json = json.dumps(
            _build_inference_scene_constraints(evidence, validation_snapshot or {}),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        validation_guidance = f"""

이전 응답은 validator를 통과하지 못했다.
실패 이유: {validation_error}
검증 snapshot: {snapshot_json}
AI추론 씬별 제약: {constraints_json}

AI추론 모드 수정 지시:
- 지금 호출은 validator 1차 실패 이후 실행되는 AI추론 모드다.
- 검증 snapshot에 target_scene_numbers 또는 validation_failures가 있으면 그 scene들을 모두 AI추론 대상 scene으로 보고 함께 수정한다.
- AI추론 씬별 제약의 target_scene=true scene은 각 scene의 fw_scene_local_text를 최우선 구조로 사용한다.
- fw_scene_local_text가 비어 있지 않으면 spoken_transcript의 모든 의미 단위는 fw_scene_local_text 흐름에 있어야 한다.
- fw_scene_local_text가 비어 있지 않은 scene에서는 subtitle_full_text에만 있는 별도 문장을 spoken_transcript에 추가하지 않는다.
- subtitle_full_text는 fw_scene_local_text에 이미 있는 의미 단위의 단어 보정에만 사용한다.
- 실패한 scene은 speech_presence_signal.candidates 중 scope=scene_local이고 scene 시간대와 겹치는 FW 후보의 발화 순서/문장 구조를 강하게 기준으로 삼아 spoken_transcript를 다시 추론한다.
- scene_local FW 후보가 있으면 그 시간대의 발화 구조가 확인된 것이다. 후보에 있는 의미 단위가 spoken_transcript에서 빠지지 않았는지 coverage checklist처럼 확인한다.
- scene_local FW 후보의 일반 발화 표현은 단어 정확도만 낮게 보고, 발화 존재와 위치는 강하게 신뢰한다. 고유명사/숫자/상품명/조사/어미만 speech_full_text/subtitle_full_text에서 보정한다.
- scene_local FW 후보가 있으면 보통 빈 문자열이나 부정확 응답으로 끝내면 안 된다. FW 구조에 맞는 실제 발화 문장을 speech_full_text/subtitle_full_text에서 보정해 복구한다.
- scene_local 후보가 없고 scope=video_wide 후보만 있으면 발화 존재/전체 흐름 참고로만 사용하고, 해당 scene 시간대 발화라고 단정하지 않는다.
- 검증 snapshot의 spoken_validation_units 중 speech_presence_signal 흐름에서 지지되지 않는 unit은 spoken_transcript에서 제거하거나 정확히 재구성한다.
- FW 단어를 맹목적으로 복사하지 말고, 정확한 단어는 해당 scene의 speech_full_text/subtitle_full_text와 화면 문맥에서 보정한다. 단, scene_local FW에만 있는 평범한 발화 표현이 다른 근거와 충돌하지 않으면 누락하지 말고 spoken_transcript에 보존한다.
- FW 발화 흐름과 충돌하는 화면 자막 꼬리를 spoken_transcript에 넣지 마라.
- FW scene-local 후보 흐름에 없는 별도 문장을 subtitle_full_text에서 spoken_transcript로 추가하지 마라.
- subtitle_full_text는 FW scene-local 후보 흐름에 이미 있는 의미 단위의 단어 보정에만 사용한다.
- 추론 가능한 발화가 있으면 비우지 말고 scene evidence 단어로 재구성한다.
- display_script는 화면 자막 기준으로 유지할 수 있다.
""".rstrip()
    return f"""
너는 숏폼 레퍼런스 분석 결과의 자막 탭 문장을 정리하는 편집자다.
아래 scene별 evidence에는 분리 추출된 전체 나레이션(speech_full_text), 전체 화면 자막(subtitle_full_text),
시간 확인용 일부 후보(speech_candidates/subtitle_candidates), 그리고 음성 인식 확인 신호(speech_presence_signal)가 있다.
각 scene에는 서버가 만든 spoken_unit_candidates/display_unit_candidates가 있고, unit_id는 각각 s_###/d_### 형식이다.

목표:
- 각 scene의 spoken_transcript와 display_script를 독립적으로 정리한다.
- spoken_transcript는 speech_full_text/speech_candidates 기반 나레이션 문장만 사용한다.
- display_script는 subtitle_full_text/subtitle_candidates 기반 화면 자막 문장만 사용한다.
- spoken_transcript를 만들 때 사용한 spoken_unit_candidates의 unit_id를 spoken_unit_ids에 넣는다.
- display_script를 만들 때 사용한 display_unit_candidates의 unit_id를 display_unit_ids에 넣는다.
- unit_id는 입력에 제공된 값만 사용하고 새로 만들지 않는다.
- 문장 끝맺음, 띄어쓰기, 조사 보정은 허용하지만 선택한 unit_id들의 의미 범위 밖 문장을 추가하지 않는다.
- candidates만 보지 말고 speech_full_text/subtitle_full_text 전체를 기준으로 판단한다.
- speech_presence_signal.present가 true면 해당 scene 또는 영상 구간에 실제 발화가 있었고 발화 흐름이 이어진다는 강한 신호로 본다.
- speech_presence_signal.scope가 scene_local이면 후보의 start_time_sec/end_time_sec가 현재 scene과 겹친다는 뜻이다. 이 경우 후보 text의 단어 정확도는 낮게 보되, 해당 시간대에 어떤 순서의 발화가 있었는지는 강하게 신뢰한다.
- speech_presence_signal.scope가 video_wide이면 후보가 긴 전체 영상 문맥이라는 뜻이다. 이 경우 후보 text를 해당 scene의 대사로 그대로 배정하지 말고, scene의 speech_full_text/subtitle_full_text와 맞는 부분만 제한적으로 사용한다.
- 단, speech_presence_signal.candidates의 text는 faster-whisper 확인용 결과라 고유명사/숫자/조사/어미/문장 끝이 틀릴 수 있다. 이 text를 그대로 복사하거나 최종 문구의 단독 근거로 쓰지 않는다.
- speech_full_text가 비었거나 짧아도 speech_presence_signal.present가 true이면, subtitle_full_text 중 speech_presence_signal의 발화 흐름과 의미상 겹치는 문구를 실제 발화 후보로 적극 재검토한다.
- subtitle_full_text에만 있고 speech_presence_signal의 발화 흐름과 겹치지 않는 제목, 드럼롤, 화면 장식, 프로모션 기간, 예고, 업로드 일정, 괄호 설명, 웃음/감탄 표시는 spoken_transcript에서 제외한다.
- 예: scene_local FW 흐름에 "쇼핑하러 가세요"가 있고 화면 자막에 "지금부터 딱 7일안에 ㅋㅋㅋ"가 있으면, spoken_transcript에는 "쇼핑하러 가세요" 의미 단위를 보존하고 해당 화면 자막 꼬리 문구는 제외한다.
- 예: FW 흐름에 "제가 입은 실물 핏은 다음..."이 있고 화면 자막에 "제가 입은 실물 핏은 / 다음 릴스에서 확인하세요"가 있으면, 문구는 화면 자막에서 보정해 spoken_transcript에 사용할 수 있다.
- 예: FW scene-local 흐름이 "제가 입은 실물 핏은 다음 ... 확인하러 오세요" 수준에서 끝나면, subtitle_full_text의 추가 문장을 새로 붙이지 않는다.
- 나레이션과 자막이 같은 의미여도 서로 합치거나 우선순위를 정하지 않는다.
- speech_full_text에만 있는 문장을 display_script에 넣지 않는다.
- subtitle_full_text에만 있는 문장은 원칙적으로 spoken_transcript에 넣지 않는다. 예외는 speech_presence_signal.present가 true라 실제 발화 가능성이 확인되는 경우뿐이다.
- 해당 source가 없으면 해당 필드는 빈 문자열로 둔다.
- 해당 source가 없으면 해당 unit id 배열은 빈 배열로 둔다.
- persistent_overlay_candidates는 고정 오버레이이므로 display_script에 넣지 않는다.
- 문장 순서와 원래 말맛을 최대한 보존한다. 과하게 요약하거나 새 문장을 만들지 않는다.

반드시 JSON만 반환한다.

입력 evidence:
{evidence_json}
{validation_guidance}
{sentence_assignment_guidance}
{display_unit_assignment_guidance}
""".strip()


def _build_inference_scene_constraints(
    evidence: dict[str, Any],
    validation_snapshot: dict[str, Any],
) -> list[dict[str, Any]]:
    target_scene_numbers = _target_scene_numbers(validation_snapshot)
    constraints = []
    for scene in evidence.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_number = _int(scene.get("scene_number"))
        if not scene_number:
            continue
        target_scene = scene_number in target_scene_numbers
        if target_scene_numbers and not target_scene:
            continue
        signal = scene.get("speech_presence_signal") if isinstance(scene.get("speech_presence_signal"), dict) else {}
        scene_local_candidates = [
            candidate
            for candidate in signal.get("candidates") or []
            if isinstance(candidate, dict) and str(candidate.get("scope") or "") == "scene_local"
        ]
        constraints.append(
            {
                "scene_number": scene_number,
                "time_range": str(scene.get("time_range") or ""),
                "target_scene": target_scene or not target_scene_numbers,
                "fw_scene_local_text": " ".join(str(candidate.get("text") or "").strip() for candidate in scene_local_candidates if str(candidate.get("text") or "").strip()),
                "fw_scene_local_candidates": [
                    {
                        "start_time_sec": candidate.get("start_time_sec"),
                        "end_time_sec": candidate.get("end_time_sec"),
                        "text": str(candidate.get("text") or "").strip(),
                    }
                    for candidate in scene_local_candidates
                ],
                "speech_full_text": str(scene.get("speech_full_text") or ""),
                "subtitle_full_text": str(scene.get("subtitle_full_text") or ""),
                "spoken_transcript_rule": "fw_scene_local_text 흐름에 있는 의미 단위만 포함하고, subtitle_full_text는 그 의미 단위의 단어 보정에만 사용한다.",
            }
        )
    return constraints


def _target_scene_numbers(validation_snapshot: dict[str, Any]) -> set[int]:
    scene_numbers = set()
    for scene_number in validation_snapshot.get("target_scene_numbers") or []:
        parsed = _int(scene_number)
        if parsed:
            scene_numbers.add(parsed)
    for failure in validation_snapshot.get("validation_failures") or []:
        if isinstance(failure, dict):
            parsed = _int(failure.get("scene_number"))
            if parsed:
                scene_numbers.add(parsed)
    parsed = _int(validation_snapshot.get("scene_number"))
    if parsed:
        scene_numbers.add(parsed)
    return scene_numbers


def _int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0
