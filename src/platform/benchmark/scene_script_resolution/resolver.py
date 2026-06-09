from __future__ import annotations

from copy import deepcopy
import json
import re
from typing import Any, Callable

from src.platform.benchmark.scene_script_resolution.evidence import (
    build_scene_script_resolution_evidence,
)
from src.platform.benchmark.scene_script_resolution.prompt import build_scene_script_resolution_prompt
from src.platform.benchmark.scene_script_resolution.schema import SCENE_SCRIPT_RESOLUTION_RESPONSE_SCHEMA
from src.platform.benchmark.scene_script_resolution.validator import (
    SceneScriptResolutionValidationError,
    collect_scene_script_resolution_validation_errors,
    validate_scene_script_resolution,
)

SceneScriptResolutionGenerator = Callable[[dict[str, Any]], dict[str, Any]]
_SCENE_SCRIPT_RESOLUTION_MAX_ATTEMPTS = 2


def resolve_scene_display_scripts_from_transcript_evidence(
    *,
    normalized_payload: dict[str, Any],
    transcript_payload: dict[str, Any] | None,
    model_name: str,
    create_client: Callable[[], Any] | None = None,
    close_client: Callable[[Any], None] | None = None,
    generate_resolution: SceneScriptResolutionGenerator | None = None,
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict[str, Any]:
    evidence = build_scene_script_resolution_evidence(
        normalized_payload=normalized_payload,
        transcript_payload=transcript_payload,
    )
    if not evidence.get("scenes"):
        return normalized_payload

    try:
        resolutions = _generate_validated_resolutions(
            evidence=evidence,
            model_name=model_name,
            create_client=create_client,
            close_client=close_client,
            generate_resolution=generate_resolution,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
        )
    except (SceneScriptResolutionValidationError, RuntimeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        _log_resolution_skip(
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            exc=exc,
        )
        return normalized_payload

    return _apply_resolutions(normalized_payload, resolutions)


def _generate_validated_resolutions(
    *,
    evidence: dict[str, Any],
    model_name: str,
    create_client: Callable[[], Any] | None,
    close_client: Callable[[Any], None] | None,
    generate_resolution: SceneScriptResolutionGenerator | None,
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict[int, dict[str, Any]]:
    validation_error = ""
    validation_snapshot: dict[str, Any] = {}
    initial_validation_error = ""
    initial_validation_snapshot: dict[str, Any] = {}
    inference_scene_numbers: set[int] = set()
    initial_response_payload: dict[str, Any] = {}
    last_response_payload: dict[str, Any] = {}
    attempts = 1 if generate_resolution is not None else _SCENE_SCRIPT_RESOLUTION_MAX_ATTEMPTS
    for attempt in range(attempts):
        inference_mode = bool(validation_error)
        try:
            if inference_mode:
                _log_inference_generation_started(
                    project_id=project_id,
                    benchmark_submission_id=benchmark_submission_id,
                    validation_error=validation_error,
                    validation_snapshot=validation_snapshot,
                    inference_scene_numbers=inference_scene_numbers,
                )
            response_payload = _generate_resolution_payload(
                evidence=evidence,
                model_name=model_name,
                create_client=create_client,
                close_client=close_client,
                generate_resolution=generate_resolution,
                validation_error=validation_error,
                validation_snapshot=validation_snapshot,
                inference_mode=inference_mode,
            )
            if not inference_mode:
                initial_response_payload = response_payload
            last_response_payload = response_payload
            if inference_mode:
                _log_inference_response_received(
                    project_id=project_id,
                    benchmark_submission_id=benchmark_submission_id,
                    response_payload=response_payload,
                    inference_scene_numbers=inference_scene_numbers,
                )
            validation_errors = collect_scene_script_resolution_validation_errors(
                response_payload=response_payload,
                evidence=evidence,
            )
            if validation_errors:
                raise _combined_validation_error(validation_errors)
            resolutions = validate_scene_script_resolution(
                response_payload=response_payload,
                evidence=evidence,
            )
            if inference_scene_numbers:
                _mark_inference_resolutions(resolutions, inference_scene_numbers)
                _log_inference_result(
                    project_id=project_id,
                    benchmark_submission_id=benchmark_submission_id,
                    status="accepted",
                    scene_numbers=inference_scene_numbers,
                    resolutions=resolutions,
                    initial_validation_snapshot=initial_validation_snapshot or validation_snapshot,
                    final_validation_snapshot={},
                )
            return resolutions
        except SceneScriptResolutionValidationError as exc:
            validation_error = str(exc)
            validation_snapshot = _validation_snapshot_from_error(exc)
            scene_numbers = _scene_numbers_from_validation_error(exc)
            if scene_numbers:
                inference_scene_numbers.update(scene_numbers)
                if not inference_mode:
                    initial_validation_error = validation_error
                    initial_validation_snapshot = dict(validation_snapshot)
                    _log_inference_retry_requested(
                        project_id=project_id,
                        benchmark_submission_id=benchmark_submission_id,
                        validation_error=initial_validation_error,
                        validation_snapshot=initial_validation_snapshot,
                    )
                else:
                    _log_inference_validation_failed(
                        project_id=project_id,
                        benchmark_submission_id=benchmark_submission_id,
                        validation_error=validation_error,
                        validation_snapshot=validation_snapshot,
                    )
            if attempt >= attempts - 1:
                if inference_mode and inference_scene_numbers and last_response_payload:
                    resolutions = _coerce_unvalidated_resolutions(last_response_payload, evidence)
                    correction_scene_numbers = _scene_numbers_from_validation_error(exc)
                    if not correction_scene_numbers:
                        correction_scene_numbers = set(inference_scene_numbers)
                    _mark_inference_resolutions(resolutions, inference_scene_numbers)
                    _apply_fw_scene_local_spoken_corrections(
                        resolutions,
                        evidence,
                        correction_scene_numbers,
                    )
                    _log_inference_result(
                        project_id=project_id,
                        benchmark_submission_id=benchmark_submission_id,
                        status="corrected_from_validation",
                        scene_numbers=inference_scene_numbers,
                        resolutions=resolutions,
                        initial_validation_snapshot=initial_validation_snapshot or validation_snapshot,
                        final_validation_snapshot=validation_snapshot,
                    )
                    return resolutions
                raise
    raise SceneScriptResolutionValidationError(validation_error or "scene script resolution validation failed")


def _coerce_unvalidated_resolutions(response_payload: dict[str, Any], evidence: dict[str, Any]) -> dict[int, dict[str, Any]]:
    evidence_scene_numbers = {
        int(scene.get("scene_number") or 0)
        for scene in evidence.get("scenes") or []
        if isinstance(scene, dict)
    }
    resolutions: dict[int, dict[str, Any]] = {}
    for value in response_payload.get("scenes") or []:
        scene = dict(value or {}) if isinstance(value, dict) else {}
        try:
            scene_number = int(float(scene.get("scene_number") or 0))
        except (TypeError, ValueError):
            continue
        if scene_number not in evidence_scene_numbers:
            continue
        resolutions[scene_number] = {
            "spoken_transcript": str(scene.get("spoken_transcript") or "").strip(),
            "display_script": str(scene.get("display_script") or "").strip(),
            "reason": str(scene.get("reason") or "").strip(),
            "confidence": str(scene.get("confidence") or "PARTIAL").strip() or "PARTIAL",
        }
    return resolutions


def _mark_inference_resolutions(resolutions: dict[int, dict[str, Any]], scene_numbers: set[int]) -> None:
    reason = "음성 인식 흐름과 화면 자막 근거를 함께 사용해 나레이션을 추론함"
    for scene_number in scene_numbers:
        resolution = resolutions.get(scene_number)
        if resolution is None:
            continue
        resolution["spoken_transcript_inference"] = True
        resolution["spoken_transcript_inference_reason"] = reason


def _mark_inaccurate_resolutions(resolutions: dict[int, dict[str, Any]], scene_numbers: set[int]) -> None:
    reason = "AI가 부정확한 답변으로 응답했어요."
    for scene_number in scene_numbers:
        resolution = resolutions.get(scene_number)
        if resolution is None:
            continue
        resolution["spoken_transcript_inaccurate"] = True
        resolution["spoken_transcript_inaccurate_reason"] = reason


def _apply_fw_scene_local_spoken_corrections(
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    scene_numbers: set[int],
) -> None:
    scene_evidence_by_number = {
        int(scene.get("scene_number") or 0): scene
        for scene in evidence.get("scenes") or []
        if isinstance(scene, dict)
    }
    for scene_number in scene_numbers:
        resolution = resolutions.get(scene_number)
        if resolution is None:
            continue
        resolution["spoken_transcript"] = _fw_scene_local_text(scene_evidence_by_number.get(scene_number) or {})
        resolution["spoken_transcript_inaccurate"] = False
        resolution["spoken_transcript_inaccurate_reason"] = ""


def _fw_scene_local_text(scene_evidence: dict[str, Any]) -> str:
    signal = scene_evidence.get("speech_presence_signal")
    if not isinstance(signal, dict):
        return ""
    candidates = signal.get("candidates") if isinstance(signal.get("candidates"), list) else []
    texts = [
        str(candidate.get("text") or "").strip()
        for candidate in candidates
        if isinstance(candidate, dict) and candidate.get("scope") == "scene_local" and str(candidate.get("text") or "").strip()
    ]
    return " ".join(texts).strip()


def _combined_validation_error(errors: list[SceneScriptResolutionValidationError]) -> SceneScriptResolutionValidationError:
    if not errors:
        return SceneScriptResolutionValidationError("scene script resolution validation failed")
    first_snapshot = _validation_snapshot_from_error(errors[0])
    failure_snapshots = [_validation_snapshot_from_error(error) for error in errors]
    combined_snapshot = dict(first_snapshot)
    combined_snapshot["validation_failures"] = failure_snapshots
    combined_snapshot["target_scene_numbers"] = [
        scene_number
        for scene_number in (_scene_number_from_snapshot(snapshot) for snapshot in failure_snapshots)
        if scene_number
    ]
    detail = "; ".join(str(error) for error in errors)
    return SceneScriptResolutionValidationError(detail, snapshot=combined_snapshot)


def _scene_numbers_from_validation_error(exc: SceneScriptResolutionValidationError) -> set[int]:
    snapshot = _validation_snapshot_from_error(exc)
    scene_numbers = set()
    for scene_number in snapshot.get("target_scene_numbers") or []:
        try:
            parsed = int(scene_number or 0)
        except (TypeError, ValueError):
            parsed = 0
        if parsed:
            scene_numbers.add(parsed)
    for failure in snapshot.get("validation_failures") or []:
        if isinstance(failure, dict):
            parsed = _scene_number_from_snapshot(failure)
            if parsed:
                scene_numbers.add(parsed)
    fallback = _scene_number_from_snapshot(snapshot)
    if fallback:
        scene_numbers.add(fallback)
    return scene_numbers


def _scene_number_from_snapshot(snapshot: dict[str, Any]) -> int:
    try:
        return int(snapshot.get("scene_number") or 0)
    except (TypeError, ValueError):
        return 0


def _scene_number_from_validation_error(exc: SceneScriptResolutionValidationError) -> int:
    snapshot = _validation_snapshot_from_error(exc)
    return _scene_number_from_snapshot(snapshot)


def _validation_snapshot_from_error(exc: SceneScriptResolutionValidationError) -> dict[str, Any]:
    snapshot = getattr(exc, "snapshot", {}) or {}
    return dict(snapshot) if isinstance(snapshot, dict) else {}


def _generate_resolution_payload(
    *,
    evidence: dict[str, Any],
    model_name: str,
    create_client: Callable[[], Any] | None,
    close_client: Callable[[Any], None] | None,
    generate_resolution: SceneScriptResolutionGenerator | None,
    validation_error: str = "",
    validation_snapshot: dict[str, Any] | None = None,
    inference_mode: bool = False,
) -> dict[str, Any]:
    if generate_resolution is not None:
        return dict(generate_resolution(evidence))
    if create_client is None:
        raise RuntimeError("scene script resolution client is not configured")

    from google.genai import types

    client = create_client()
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=types.Content(
                parts=[types.Part(text=build_scene_script_resolution_prompt(
                    evidence,
                    validation_error=validation_error,
                    validation_snapshot=validation_snapshot,
                    inference_mode=inference_mode,
                ))]
            ),
            config=types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=4096,
                response_mime_type="application/json",
                response_schema=SCENE_SCRIPT_RESOLUTION_RESPONSE_SCHEMA,
            ),
        )
        return _parse_json_payload(str(getattr(response, "text", "") or ""))
    finally:
        if close_client is not None:
            close_client(client)


def _apply_resolutions(normalized_payload: dict[str, Any], resolutions: dict[int, dict[str, Any]]) -> dict[str, Any]:
    payload = deepcopy(normalized_payload or {})
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    if isinstance(structure.get("scenes"), list):
        structure["scenes"] = [_apply_resolution_to_scene(scene, resolutions) for scene in structure["scenes"]]
        tabs["structure"] = structure
    elif isinstance(tabs.get("scenes"), list):
        tabs["scenes"] = [_apply_resolution_to_scene(scene, resolutions) for scene in tabs["scenes"]]
    payload["normalized_analysis_tabs"] = tabs

    transcript = dict(payload.get("benchmark_scene_transcripts") or {})
    if isinstance(transcript.get("scenes"), list):
        transcript["scenes"] = [_apply_resolution_to_api_scene(scene, resolutions) for scene in transcript["scenes"]]
        payload["benchmark_scene_transcripts"] = transcript
    return payload


def _apply_resolution_to_scene(scene: Any, resolutions: dict[int, dict[str, Any]]) -> Any:
    if not isinstance(scene, dict):
        return scene
    scene_number = int(float(scene.get("scene_number") or 0))
    resolution = resolutions.get(scene_number)
    if resolution is None:
        return scene

    result = dict(scene)
    transcript = dict(result.get("scene_transcript") or {})
    _apply_resolution_fields(transcript, resolution)
    result["scene_transcript"] = transcript
    if transcript.get("spoken_transcript"):
        result["narration_excerpt"] = transcript["spoken_transcript"]
    return result


def _apply_resolution_to_api_scene(scene: Any, resolutions: dict[int, dict[str, Any]]) -> Any:
    if not isinstance(scene, dict):
        return scene
    scene_number = int(float(scene.get("scene_number") or 0))
    resolution = resolutions.get(scene_number)
    if resolution is None:
        return scene

    result = dict(scene)
    _apply_resolution_fields(result, resolution)
    return result


def _apply_resolution_fields(target: dict[str, Any], resolution: dict[str, Any]) -> None:
    display_script = str(resolution.get("display_script") or "").strip()
    spoken_transcript = str(resolution.get("spoken_transcript") or "").strip()
    inference = bool(resolution.get("spoken_transcript_inference"))
    inference_reason = str(resolution.get("spoken_transcript_inference_reason") or "").strip()
    inaccurate = bool(resolution.get("spoken_transcript_inaccurate"))
    inaccurate_reason = str(resolution.get("spoken_transcript_inaccurate_reason") or "").strip()
    target["spoken_transcript"] = spoken_transcript
    target["spoken_transcript_inference"] = inference
    target["spoken_transcript_inference_reason"] = inference_reason if inference else ""
    target["spoken_transcript_inaccurate"] = inaccurate
    target["spoken_transcript_inaccurate_reason"] = inaccurate_reason if inaccurate else ""
    target["display_script"] = display_script
    target["script"] = display_script
    target.pop("display_script_source", None)
    target.pop("script_source", None)
    target.pop("script_source_reason", None)
    target["confidence"] = str(resolution.get("confidence") or target.get("confidence") or "PARTIAL").strip()
    target["transcript_availability"] = (
        "PRESENT"
        if display_script or spoken_transcript or target.get("on_screen_text")
        else "NO_SPEECH_OR_TEXT"
    )
    note = "나레이션/자막 evidence 기반 문장 정리"
    existing_notes = str(target.get("notes") or "").strip()
    if note not in existing_notes:
        target["notes"] = f"{existing_notes}; {note}" if existing_notes else note


def _parse_json_payload(text: str) -> dict[str, Any]:
    normalized = _strip_json_markdown(text)
    return json.loads(normalized)


def _strip_json_markdown(text: str) -> str:
    stripped = str(text or "").strip()
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", stripped, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    return stripped


def _log_inference_retry_requested(
    *,
    project_id: str,
    benchmark_submission_id: str,
    validation_error: str,
    validation_snapshot: dict[str, Any],
) -> None:
    try:
        from src.utils.runtime_logger import logger

        speech_presence = dict(validation_snapshot.get("speech_presence") or {})
        candidates = speech_presence.get("candidates") if isinstance(speech_presence.get("candidates"), list) else []
        logger.warning(
            "[SceneScriptResolution] AI inference retry requested "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"scene_number={validation_snapshot.get('scene_number')} "
            f"target_scene_numbers={json.dumps(validation_snapshot.get('target_scene_numbers') or [], ensure_ascii=False, separators=(',', ':'))} "
            f"failure_count={len(validation_snapshot.get('validation_failures') or [])} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"reason={validation_snapshot.get('reason')} detail={validation_error} "
            f"fw_scope={speech_presence.get('scope')} fw_candidate_count={len(candidates)} "
            f"fw_candidates={json.dumps(candidates, ensure_ascii=False, separators=(',', ':'))} "
            f"spoken_validation_units={json.dumps(validation_snapshot.get('spoken_validation_units') or [], ensure_ascii=False, separators=(',', ':'))}"
        )
    except Exception:
        return


def _log_inference_generation_started(
    *,
    project_id: str,
    benchmark_submission_id: str,
    validation_error: str,
    validation_snapshot: dict[str, Any],
    inference_scene_numbers: set[int],
) -> None:
    try:
        from src.utils.runtime_logger import logger

        speech_presence = dict(validation_snapshot.get("speech_presence") or {})
        candidates = speech_presence.get("candidates") if isinstance(speech_presence.get("candidates"), list) else []
        logger.warning(
            "[SceneScriptResolution] AI inference generation started "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"target_scene_numbers={json.dumps(sorted(inference_scene_numbers), ensure_ascii=False, separators=(',', ':'))} "
            f"failed_scene_number={validation_snapshot.get('scene_number')} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"detail={validation_error} fw_scope={speech_presence.get('scope')} "
            f"fw_candidates={json.dumps(candidates, ensure_ascii=False, separators=(',', ':'))}"
        )
    except Exception:
        return


def _log_inference_response_received(
    *,
    project_id: str,
    benchmark_submission_id: str,
    response_payload: dict[str, Any],
    inference_scene_numbers: set[int],
) -> None:
    try:
        from src.utils.runtime_logger import logger

        logger.warning(
            "[SceneScriptResolution] AI inference response received "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"target_scene_numbers={json.dumps(sorted(inference_scene_numbers), ensure_ascii=False, separators=(',', ':'))} "
            f"response_scenes={json.dumps(_response_scene_summaries(response_payload), ensure_ascii=False, separators=(',', ':'))}"
        )
    except Exception:
        return


def _log_inference_validation_failed(
    *,
    project_id: str,
    benchmark_submission_id: str,
    validation_error: str,
    validation_snapshot: dict[str, Any],
) -> None:
    try:
        from src.utils.runtime_logger import logger

        speech_presence = dict(validation_snapshot.get("speech_presence") or {})
        candidates = speech_presence.get("candidates") if isinstance(speech_presence.get("candidates"), list) else []
        logger.warning(
            "[SceneScriptResolution] AI inference validation failed "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"scene_number={validation_snapshot.get('scene_number')} "
            f"target_scene_numbers={json.dumps(validation_snapshot.get('target_scene_numbers') or [], ensure_ascii=False, separators=(',', ':'))} "
            f"failure_count={len(validation_snapshot.get('validation_failures') or [])} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"reason={validation_snapshot.get('reason')} detail={validation_error} "
            f"fw_scope={speech_presence.get('scope')} fw_candidate_count={len(candidates)} "
            f"fw_candidates={json.dumps(candidates, ensure_ascii=False, separators=(',', ':'))} "
            f"spoken_validation_units={json.dumps(validation_snapshot.get('spoken_validation_units') or [], ensure_ascii=False, separators=(',', ':'))}"
        )
    except Exception:
        return


def _log_inference_result(
    *,
    project_id: str,
    benchmark_submission_id: str,
    status: str,
    scene_numbers: set[int],
    resolutions: dict[int, dict[str, Any]],
    initial_validation_snapshot: dict[str, Any],
    final_validation_snapshot: dict[str, Any],
    inaccurate_scene_numbers: set[int] | None = None,
) -> None:
    try:
        from src.utils.runtime_logger import logger

        result_summaries = [
            {
                "scene_number": scene_number,
                "spoken_transcript": _clip_for_log(str(resolutions.get(scene_number, {}).get("spoken_transcript") or ""), 180),
                "display_script": _clip_for_log(str(resolutions.get(scene_number, {}).get("display_script") or ""), 180),
                "ai_inference": bool(resolutions.get(scene_number, {}).get("spoken_transcript_inference")),
                "inaccurate": bool(resolutions.get(scene_number, {}).get("spoken_transcript_inaccurate")),
            }
            for scene_number in sorted(scene_numbers)
        ]
        logger.warning(
            "[SceneScriptResolution] AI inference result "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"status={status} initial_failed_scene={initial_validation_snapshot.get('scene_number')} "
            f"initial_time_range={initial_validation_snapshot.get('time_range')} "
            f"final_failed_scene={final_validation_snapshot.get('scene_number') or ''} "
            f"final_failed_scene_numbers={json.dumps(sorted(inaccurate_scene_numbers or set()), ensure_ascii=False, separators=(',', ':'))} "
            f"final_time_range={final_validation_snapshot.get('time_range') or ''} "
            f"final_failure_reason={final_validation_snapshot.get('reason') or ''} "
            f"final_failure_summaries={json.dumps(_validation_failure_summaries(final_validation_snapshot), ensure_ascii=False, separators=(',', ':'))} "
            f"final_failed_candidate_spoken={_clip_for_log(str(final_validation_snapshot.get('candidate_spoken_transcript') or ''), 180)} "
            f"final_spoken_validation_units={json.dumps(final_validation_snapshot.get('spoken_validation_units') or [], ensure_ascii=False, separators=(',', ':'))} "
            f"results={json.dumps(result_summaries, ensure_ascii=False, separators=(',', ':'))}"
        )
    except Exception:
        return


def _validation_failure_summaries(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    failures = snapshot.get("validation_failures") if isinstance(snapshot.get("validation_failures"), list) else []
    if not failures:
        failures = [snapshot] if snapshot else []
    summaries = []
    for failure in failures:
        if not isinstance(failure, dict):
            continue
        speech_presence = dict(failure.get("speech_presence") or {})
        summaries.append(
            {
                "scene_number": failure.get("scene_number"),
                "time_range": failure.get("time_range"),
                "reason": failure.get("reason"),
                "candidate_spoken": _clip_for_log(str(failure.get("candidate_spoken_transcript") or ""), 140),
                "fw_text": _clip_for_log(str(speech_presence.get("text") or ""), 140),
                "spoken_validation_units": failure.get("spoken_validation_units") or [],
            }
        )
    return summaries


def _response_scene_summaries(response_payload: dict[str, Any]) -> list[dict[str, Any]]:
    summaries = []
    for scene in response_payload.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        summaries.append(
            {
                "scene_number": scene.get("scene_number"),
                "spoken_transcript": _clip_for_log(str(scene.get("spoken_transcript") or ""), 180),
                "display_script": _clip_for_log(str(scene.get("display_script") or ""), 180),
                "confidence": str(scene.get("confidence") or "").strip(),
            }
        )
    return summaries


def _clip_for_log(value: str, limit: int) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _log_resolution_skip(*, project_id: str, benchmark_submission_id: str, exc: BaseException) -> None:
    try:
        from src.utils.runtime_logger import logger

        snapshot = getattr(exc, "snapshot", {}) or {}
        snapshot_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")) if snapshot else "{}"
        logger.warning(
            "[SceneScriptResolution] scene display script resolution skipped "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"type={type(exc).__name__} detail={exc} validation_snapshot={snapshot_json}"
        )
    except Exception:
        return
