from __future__ import annotations

import json
import re
from collections.abc import Callable
from copy import deepcopy
from typing import Any

from src.platform.benchmark.scene_script_resolution.evidence import (
    build_scene_script_resolution_evidence,
    normalized_compare_text,
)
from src.platform.benchmark.scene_script_resolution.prompt import build_scene_script_resolution_prompt
from src.platform.benchmark.scene_script_resolution.scene_evidence_validator import (
    SceneScriptResolutionValidationError,
    collect_scene_script_resolution_validation_errors,
    validate_scene_script_resolution,
)
from src.platform.benchmark.scene_script_resolution.schema import SCENE_SCRIPT_RESOLUTION_RESPONSE_SCHEMA
from src.platform.benchmark.scene_script_resolution.sentence_units import build_sentence_units
from src.platform.benchmark.scene_script_resolution.spoken_layout_repair import repair_spoken_scene_layout
from src.platform.benchmark.scene_script_resolution.timeline import build_full_timeline_resolutions
from src.platform.benchmark.scene_script_resolution.unit_coverage_validator import (
    build_display_unit_assignment_retry_input,
    build_sentence_assignment_retry_input,
    validate_display_unit_coverage,
    validate_unit_coverage,
)
from src.platform.benchmark.workflow_logging import log_benchmark_workflow

SceneScriptResolutionGenerator = Callable[[dict[str, Any]], dict[str, Any]]
_SCENE_SCRIPT_RESOLUTION_MAX_ATTEMPTS = 2
_SPOKEN_CHUNK_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")
_SPOKEN_SENTENCE_END_RE = re.compile(r"[.!?。！？…]+$")
_SPOKEN_FW_MIN_OVERLAP_CHARS = 4
_SPOKEN_FW_MIN_OVERLAP_RATIO = 0.35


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
    if _is_subtitle_dominant_evidence(evidence):
        _log_scene_workflow(
            message="자막 중심 영상으로 씬 타임라인 배정 실행",
            step="subtitle_dominant_timeline_start",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=evidence.get("pipeline_route"),
            scene_count=len(evidence.get("scenes") or []),
        )
        timeline_resolutions = build_full_timeline_resolutions(
            evidence=evidence,
            resolutions={},
        )
        if timeline_resolutions:
            timeline_resolutions = _retry_display_coverage_if_needed(
                resolutions=timeline_resolutions,
                evidence=evidence,
                model_name=model_name,
                create_client=create_client,
                close_client=close_client,
                generate_resolution=generate_resolution,
                response_history=[],
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
            )
            resolved_payload = _apply_resolutions(normalized_payload, timeline_resolutions)
            _attach_transcript_unit_trace(resolved_payload, evidence, timeline_resolutions)
            _log_scene_workflow(
                message="자막 중심 영상 씬 타임라인 배정 완료",
                step="subtitle_dominant_timeline_complete",
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
                pipeline_route=evidence.get("pipeline_route"),
                scene_count=len(timeline_resolutions),
            )
            return resolved_payload
        return normalized_payload

    try:
        _log_scene_workflow(
            message="나레이션 영상 씬별 문장 배정 LLM 실행",
            step="mixed_scene_resolution_start",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=evidence.get("pipeline_route"),
            scene_count=len(evidence.get("scenes") or []),
        )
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

    resolved_payload = _apply_resolutions(normalized_payload, resolutions)
    _attach_transcript_unit_trace(resolved_payload, evidence, resolutions)
    _attach_scene_script_resolution_debug(resolved_payload, evidence)
    _log_scene_workflow(
        message="나레이션 영상 씬별 문장 배정 완료",
        step="mixed_scene_resolution_complete",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=evidence.get("pipeline_route"),
        scene_count=len(resolutions),
        unassigned_count=len((evidence.get("_unit_coverage_validation") or {}).get("unassigned_sentences") or []),
    )
    return resolved_payload


def _is_subtitle_dominant_evidence(evidence: dict[str, Any]) -> bool:
    return str(evidence.get("script_evidence_mode") or "").strip().upper() == "SUBTITLE_DOMINANT"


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
    last_response_payload: dict[str, Any] = {}
    response_history: list[dict[str, Any]] = []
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
            last_response_payload = response_payload
            response_history.append(
                _compact_scene_response_attempt(
                    response_payload=response_payload,
                    attempt=attempt + 1,
                    inference_mode=inference_mode,
                )
            )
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
                _set_scene_script_resolution_debug(
                    evidence=evidence,
                    response_payload=response_payload,
                    validation_failures=[_validation_snapshot_from_error(error) for error in validation_errors],
                    response_history=response_history,
                )
                raise _combined_validation_error(validation_errors)
            resolutions = validate_scene_script_resolution(
                response_payload=response_payload,
                evidence=evidence,
            )
            _attach_sentence_assignments_to_resolutions(resolutions=resolutions, evidence=evidence)
            resolutions = _retry_sentence_coverage_if_needed(
                resolutions=resolutions,
                evidence=evidence,
                model_name=model_name,
                create_client=create_client,
                close_client=close_client,
                generate_resolution=generate_resolution,
                response_history=response_history,
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
            )
            resolutions = _repair_spoken_layout_if_needed(
                resolutions=resolutions,
                evidence=evidence,
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
            )
            resolutions = _retry_display_coverage_if_needed(
                resolutions=resolutions,
                evidence=evidence,
                model_name=model_name,
                create_client=create_client,
                close_client=close_client,
                generate_resolution=generate_resolution,
                response_history=response_history,
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
            )
            _set_scene_script_resolution_debug(
                evidence=evidence,
                response_payload=response_payload,
                validation_failures=[],
                response_history=response_history,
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
                    _attach_sentence_assignments_to_resolutions(resolutions=resolutions, evidence=evidence)
                    spoken_scene_numbers, display_scene_numbers = _field_scene_numbers_from_validation_error(exc)
                    if not spoken_scene_numbers and not display_scene_numbers:
                        spoken_scene_numbers = set(inference_scene_numbers)
                    _mark_inference_resolutions(resolutions, inference_scene_numbers)
                    _apply_field_scoped_corrections(
                        resolutions=resolutions,
                        evidence=evidence,
                        spoken_scene_numbers=spoken_scene_numbers,
                        display_scene_numbers=display_scene_numbers,
                    )
                    resolutions = _repair_spoken_layout_if_needed(
                        resolutions=resolutions,
                        evidence=evidence,
                        project_id=project_id,
                        benchmark_submission_id=benchmark_submission_id,
                    )
                    resolutions = _retry_display_coverage_if_needed(
                        resolutions=resolutions,
                        evidence=evidence,
                        model_name=model_name,
                        create_client=create_client,
                        close_client=close_client,
                        generate_resolution=generate_resolution,
                        response_history=response_history,
                        project_id=project_id,
                        benchmark_submission_id=benchmark_submission_id,
                    )
                    _set_scene_script_resolution_debug(
                        evidence=evidence,
                        response_payload=last_response_payload,
                        validation_failures=list((validation_snapshot or {}).get("validation_failures") or []),
                        response_history=response_history,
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


def _coerce_unvalidated_resolutions(
    response_payload: dict[str, Any],
    evidence: dict[str, Any],
) -> dict[int, dict[str, Any]]:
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
            "spoken_unit_ids": _unit_ids(scene.get("spoken_unit_ids")),
            "spoken_sentence_ids": _unit_ids(scene.get("spoken_sentence_ids")),
            "display_script": str(scene.get("display_script") or "").strip(),
            "display_unit_ids": _unit_ids(scene.get("display_unit_ids")),
            "display_sentence_ids": _unit_ids(scene.get("display_sentence_ids")),
            "reason": str(scene.get("reason") or "").strip(),
            "confidence": str(scene.get("confidence") or "PARTIAL").strip() or "PARTIAL",
        }
    return resolutions


def _retry_sentence_coverage_if_needed(
    *,
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    model_name: str,
    create_client: Callable[[], Any] | None,
    close_client: Callable[[Any], None] | None,
    generate_resolution: SceneScriptResolutionGenerator | None,
    response_history: list[dict[str, Any]],
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict[int, dict[str, Any]]:
    sentence_units = _sentence_units_for_evidence(evidence)
    coverage_scenes = _coverage_scenes(evidence=evidence, resolutions=resolutions)
    route = str(evidence.get("pipeline_route") or "")
    primary_field = "display" if route == "subtitle_dominant" else "spoken"
    coverage_label = "자막" if primary_field == "display" else "나레이션"
    _log_scene_workflow(
        message=f"{coverage_label} 문장 coverage 실행",
        step="unit_coverage_validation_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field=primary_field,
        scene_count=len(coverage_scenes),
        sentence_count=len(sentence_units),
    )
    if not _has_primary_assignment_basis(resolutions=resolutions, primary_field=primary_field):
        _log_scene_workflow(
            message=f"{coverage_label} 문장 ID 근거가 없어 coverage 스킵",
            step="unit_coverage_validation_skipped",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field=primary_field,
            reason="primary_assignment_basis_missing",
        )
        return resolutions
    coverage = validate_unit_coverage(
        route=route,
        scenes=coverage_scenes,
        sentence_units=sentence_units,
    )
    evidence["_unit_coverage_validation"] = coverage
    if not coverage.get("has_failures") or not coverage.get("unassigned_sentences"):
        _log_scene_workflow(
            message=f"{coverage_label} 문장 coverage 완료",
            step="unit_coverage_validation_passed",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field=primary_field,
            unassigned_count=0,
            duplicate_count=len(coverage.get("duplicate_sentences") or []),
        )
        return resolutions
    _log_scene_workflow(
        message=f"{coverage_label} 문장 누락 발견, 재배정 retry 실행",
        step="unit_coverage_retry_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field=primary_field,
        unassigned_count=len(coverage.get("unassigned_sentences") or []),
        duplicate_count=len(coverage.get("duplicate_sentences") or []),
    )
    retry_input = build_sentence_assignment_retry_input(
        route=str(coverage.get("route") or evidence.get("pipeline_route") or ""),
        primary_field=str(coverage.get("primary_field") or "spoken"),
        scenes=coverage_scenes,
        sentence_units=sentence_units,
        unassigned_sentences=list(coverage.get("unassigned_sentences") or []),
    )
    evidence.setdefault("_sentence_assignment_retry_inputs", []).append(retry_input)
    retry_evidence = dict(evidence)
    retry_evidence["sentence_assignment_retry"] = retry_input
    response_payload = _generate_resolution_payload(
        evidence=retry_evidence,
        model_name=model_name,
        create_client=create_client,
        close_client=close_client,
        generate_resolution=generate_resolution,
        validation_error="sentence unit coverage failed",
        validation_snapshot={"sentence_assignment_retry": retry_input},
        inference_mode=True,
    )
    response_history.append(
        _compact_scene_response_attempt(
            response_payload=response_payload,
            attempt=len(response_history) + 1,
            inference_mode=True,
        )
    )
    evidence.setdefault("_sentence_assignment_retry_outputs", []).append(_compact_scene_response(response_payload))
    updated = _apply_sentence_assignment_response(
        resolutions=resolutions,
        response_payload=response_payload,
        sentence_units=sentence_units,
        primary_field=str(coverage.get("primary_field") or "spoken"),
    )
    updated_coverage = validate_unit_coverage(
        route=str(evidence.get("pipeline_route") or ""),
        scenes=_coverage_scenes(evidence=evidence, resolutions=updated),
        sentence_units=sentence_units,
    )
    if updated_coverage.get("duplicate_sentences"):
        evidence["_unit_coverage_validation"] = updated_coverage
        _log_scene_workflow(
            message=f"{coverage_label} 문장 재배정 retry 결과 중복 발견, 이전 결과 유지",
            step="unit_coverage_retry_rejected",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field=primary_field,
            duplicate_count=len(updated_coverage.get("duplicate_sentences") or []),
            unassigned_count=len(updated_coverage.get("unassigned_sentences") or []),
        )
        return resolutions
    evidence["_unit_coverage_validation"] = updated_coverage
    _log_scene_workflow(
        message=f"{coverage_label} 문장 coverage 완료",
        step="unit_coverage_retry_complete",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field=primary_field,
        duplicate_count=len(updated_coverage.get("duplicate_sentences") or []),
        unassigned_count=len(updated_coverage.get("unassigned_sentences") or []),
    )
    return updated


def _retry_display_coverage_if_needed(
    *,
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    model_name: str,
    create_client: Callable[[], Any] | None,
    close_client: Callable[[Any], None] | None,
    generate_resolution: SceneScriptResolutionGenerator | None,
    response_history: list[dict[str, Any]],
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict[int, dict[str, Any]]:
    sentence_units = _sentence_units_for_evidence(evidence)
    route = str(evidence.get("pipeline_route") or "")
    scenes = _coverage_scenes(evidence=evidence, resolutions=resolutions)
    _log_scene_workflow(
        message="자막 유닛 coverage 실행",
        step="display_coverage_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="display",
        scene_count=len(scenes),
    )
    if not _has_primary_assignment_basis(resolutions=resolutions, primary_field="display"):
        _log_scene_workflow(
            message="자막 유닛 ID 근거가 없어 coverage 스킵",
            step="display_coverage_skipped",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field="display",
            reason="display_assignment_basis_missing",
        )
        return resolutions
    coverage = validate_display_unit_coverage(
        route=route,
        scenes=scenes,
        display_units=list(evidence.get("display_units") or []),
        display_sentence_units=sentence_units.get("display") or [],
    )
    evidence["_display_unit_coverage_validation"] = coverage
    if not coverage.get("has_failures"):
        _log_scene_workflow(
            message="자막 유닛 coverage 완료",
            step="display_coverage_complete",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field="display",
            missing_count=0,
            duplicate_count=0,
        )
        return resolutions

    _log_scene_workflow(
        message="자막 유닛 누락/중복 발견, LLM 재배정 retry 실행",
        step="display_coverage_retry_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="display",
        missing_count=len(coverage.get("missing_units") or []),
        duplicate_count=len(coverage.get("duplicate_units") or []),
        affected_scene_numbers=coverage.get("affected_scene_numbers") or [],
    )
    retry_input = build_display_unit_assignment_retry_input(
        route=route,
        scenes=scenes,
        display_units=list(evidence.get("display_units") or []),
        display_sentence_units=sentence_units.get("display") or [],
        coverage=coverage,
    )
    evidence.setdefault("_display_unit_assignment_retry_inputs", []).append(retry_input)
    retry_evidence = dict(evidence)
    retry_evidence["display_unit_assignment_retry"] = retry_input
    response_payload = _generate_resolution_payload(
        evidence=retry_evidence,
        model_name=model_name,
        create_client=create_client,
        close_client=close_client,
        generate_resolution=generate_resolution,
        validation_error="display unit coverage failed",
        validation_snapshot={"display_unit_assignment_retry": retry_input},
        inference_mode=True,
    )
    response_history.append(
        _compact_scene_response_attempt(
            response_payload=response_payload,
            attempt=len(response_history) + 1,
            inference_mode=True,
        )
    )
    evidence.setdefault("_display_unit_assignment_retry_outputs", []).append(_compact_scene_response(response_payload))
    updated_resolutions = _apply_display_assignment_response(
        resolutions=resolutions,
        response_payload=response_payload,
        display_units=list(evidence.get("display_units") or []),
        display_sentence_units=sentence_units.get("display") or [],
    )
    updated_coverage = validate_display_unit_coverage(
        route=route,
        scenes=_coverage_scenes(evidence=evidence, resolutions=updated_resolutions),
        display_units=list(evidence.get("display_units") or []),
        display_sentence_units=sentence_units.get("display") or [],
    )
    evidence["_display_unit_coverage_validation"] = updated_coverage
    if updated_coverage.get("has_failures"):
        _log_scene_workflow(
            message="자막 유닛 LLM 재배정 결과 검증 실패, 이전 결과 유지",
            step="display_coverage_retry_rejected",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field="display",
            missing_count=len(updated_coverage.get("missing_units") or []),
            duplicate_count=len(updated_coverage.get("duplicate_units") or []),
            affected_scene_numbers=updated_coverage.get("affected_scene_numbers") or [],
        )
        return resolutions
    _log_scene_workflow(
        message="자막 유닛 LLM 재배정 완료",
        step="display_coverage_retry_complete",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="display",
        missing_count=len(updated_coverage.get("missing_units") or []),
        duplicate_count=len(updated_coverage.get("duplicate_units") or []),
        affected_scene_numbers=updated_coverage.get("affected_scene_numbers") or [],
    )
    _log_scene_workflow(
        message="자막 유닛 coverage 완료",
        step="display_coverage_complete",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="display",
        missing_count=len(updated_coverage.get("missing_units") or []),
        duplicate_count=len(updated_coverage.get("duplicate_units") or []),
    )
    return updated_resolutions


def _repair_spoken_layout_if_needed(
    *,
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    project_id: str = "",
    benchmark_submission_id: str = "",
) -> dict[int, dict[str, Any]]:
    route = str(evidence.get("pipeline_route") or "")
    if _is_subtitle_dominant_evidence(evidence):
        return resolutions
    sentence_units = _sentence_units_for_evidence(evidence)
    scenes = _coverage_scenes(evidence=evidence, resolutions=resolutions)
    _log_scene_workflow(
        message="나레이션 문장 씬 배정 기준 검사 실행",
        step="spoken_layout_validation_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="spoken",
        scene_count=len(scenes),
    )
    repaired_scenes, repair_result = repair_spoken_scene_layout(
        route=route,
        scenes=scenes,
        sentence_units=sentence_units.get("spoken") or [],
    )
    evidence["_spoken_layout_repair"] = repair_result
    if not repair_result.get("changed"):
        _log_scene_workflow(
            message="나레이션 문장 씬 배정 기준 검사 완료",
            step="spoken_layout_validation_complete",
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            pipeline_route=route,
            primary_field="spoken",
            changed=False,
            reason=repair_result.get("reason"),
        )
        return resolutions

    _log_scene_workflow(
        message="나레이션 문장 씬 배정 기준 보정 실행",
        step="spoken_layout_repair_start",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="spoken",
        start_scene_number=repair_result.get("start_scene_number"),
        sentence_ids=repair_result.get("sentence_ids") or [],
    )
    result = deepcopy(resolutions)
    for scene in repaired_scenes:
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in result:
            continue
        resolution = dict(result[scene_number])
        resolution["spoken_transcript"] = str(scene.get("spoken_transcript") or "").strip()
        resolution["spoken_unit_ids"] = _unit_ids(scene.get("spoken_unit_ids"))
        resolution["spoken_sentence_ids"] = _unit_ids(scene.get("spoken_sentence_ids"))
        result[scene_number] = resolution
    _log_scene_workflow(
        message="나레이션 문장 씬 배정 기준 보정 완료",
        step="spoken_layout_repair_complete",
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        pipeline_route=route,
        primary_field="spoken",
        start_scene_number=repair_result.get("start_scene_number"),
        sentence_ids=repair_result.get("sentence_ids") or [],
    )
    return result


def _apply_display_assignment_response(
    *,
    resolutions: dict[int, dict[str, Any]],
    response_payload: dict[str, Any],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    result = deepcopy(resolutions)
    unit_by_id = _unit_by_id(display_units)
    sentence_by_id = _sentence_by_id(display_sentence_units)
    for scene in response_payload.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in result:
            continue
        has_display_unit_ids = isinstance(scene.get("display_unit_ids"), list)
        has_display_sentence_ids = isinstance(scene.get("display_sentence_ids"), list)
        if not has_display_unit_ids and not has_display_sentence_ids:
            continue
        display_unit_ids = _unit_ids(scene.get("display_unit_ids"))
        display_sentence_ids = _unit_ids(scene.get("display_sentence_ids"))
        if not display_unit_ids and display_sentence_ids:
            display_unit_ids = [
                unit_id
                for sentence_id in display_sentence_ids
                for unit_id in sentence_by_id.get(sentence_id, {}).get("unit_ids", [])
                if str(unit_id).strip()
            ]
        selected_units = [unit_by_id[unit_id] for unit_id in display_unit_ids if unit_id in unit_by_id]
        display_text = " ".join(
            str(unit.get("text") or "").strip()
            for unit in selected_units
            if str(unit.get("text") or "").strip()
        ).strip()
        resolution = dict(result[scene_number])
        resolution["display_script"] = display_text
        resolution["display_unit_ids"] = _dedupe_ids(display_unit_ids)
        resolution["display_sentence_ids"] = _sentence_ids_for_unit_ids(
            display_sentence_units,
            resolution["display_unit_ids"],
        )
        resolution["on_screen_text"] = [
            str(unit.get("text") or "").strip()
            for unit in selected_units
            if str(unit.get("text") or "").strip()
        ]
        result[scene_number] = resolution
    return result


def _has_primary_assignment_basis(
    *,
    resolutions: dict[int, dict[str, Any]],
    primary_field: str,
) -> bool:
    sentence_key = f"{primary_field}_sentence_ids"
    unit_key = "display_unit_ids" if primary_field == "display" else "spoken_unit_ids"
    return any(
        _unit_ids(resolution.get(sentence_key)) or _unit_ids(resolution.get(unit_key))
        for resolution in resolutions.values()
    )


def _attach_sentence_assignments_to_resolutions(
    *,
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
) -> None:
    sentence_units = _sentence_units_for_evidence(evidence)
    for resolution in resolutions.values():
        if not _unit_ids(resolution.get("spoken_sentence_ids")):
            resolution["spoken_sentence_ids"] = _sentence_ids_for_unit_ids(
                sentence_units.get("spoken") or [],
                _unit_ids(resolution.get("spoken_unit_ids")),
            )
        if not _unit_ids(resolution.get("display_sentence_ids")):
            resolution["display_sentence_ids"] = _sentence_ids_for_unit_ids(
                sentence_units.get("display") or [],
                _unit_ids(resolution.get("display_unit_ids")),
            )


def _apply_sentence_assignment_response(
    *,
    resolutions: dict[int, dict[str, Any]],
    response_payload: dict[str, Any],
    sentence_units: dict[str, list[dict[str, Any]]],
    primary_field: str,
) -> dict[int, dict[str, Any]]:
    result = deepcopy(resolutions)
    spoken_by_id = _sentence_by_id(sentence_units.get("spoken") or [])
    display_by_id = _sentence_by_id(sentence_units.get("display") or [])
    for value in response_payload.get("scenes") or []:
        if not isinstance(value, dict):
            continue
        scene_number = _int(value.get("scene_number"))
        if not scene_number or scene_number not in result:
            continue
        resolution = dict(result[scene_number])
        spoken_sentence_ids = _unit_ids(value.get("spoken_sentence_ids"))
        display_sentence_ids = _unit_ids(value.get("display_sentence_ids"))
        if primary_field == "spoken" and spoken_sentence_ids:
            _apply_sentence_ids_to_resolution(
                resolution=resolution,
                field="spoken",
                sentence_ids=spoken_sentence_ids,
                sentence_by_id=spoken_by_id,
            )
        if primary_field == "display" and display_sentence_ids:
            _apply_sentence_ids_to_resolution(
                resolution=resolution,
                field="display",
                sentence_ids=display_sentence_ids,
                sentence_by_id=display_by_id,
            )
        result[scene_number] = resolution
    return result


def _apply_sentence_ids_to_resolution(
    *,
    resolution: dict[str, Any],
    field: str,
    sentence_ids: list[str],
    sentence_by_id: dict[str, dict[str, Any]],
) -> None:
    selected = [sentence_by_id[sentence_id] for sentence_id in sentence_ids if sentence_id in sentence_by_id]
    text = " ".join(
        str(sentence.get("text") or "").strip()
        for sentence in selected
        if str(sentence.get("text") or "").strip()
    )
    unit_ids = [
        unit_id
        for sentence in selected
        for unit_id in sentence.get("unit_ids", [])
        if str(unit_id).strip()
    ]
    if field == "spoken":
        resolution["spoken_sentence_ids"] = sentence_ids
        resolution["spoken_unit_ids"] = _dedupe_ids(unit_ids)
        resolution["spoken_transcript"] = text
    else:
        resolution["display_sentence_ids"] = sentence_ids
        resolution["display_unit_ids"] = _dedupe_ids(unit_ids)
        resolution["display_script"] = text


def _coverage_scenes(
    *,
    evidence: dict[str, Any],
    resolutions: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    scenes = []
    for scene in evidence.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_number = _int(scene.get("scene_number"))
        if not scene_number:
            continue
        resolution = resolutions.get(scene_number) or {}
        scenes.append(
            {
                "scene_number": scene_number,
                "time_range": scene.get("time_range"),
                "start_time_sec": scene.get("start_time_sec"),
                "end_time_sec": scene.get("end_time_sec"),
                "spoken_transcript": str(
                    resolution.get("spoken_transcript") or scene.get("spoken_transcript") or ""
                ).strip(),
                "spoken_unit_ids": _unit_ids(resolution.get("spoken_unit_ids") or scene.get("spoken_unit_ids")),
                "spoken_sentence_ids": _unit_ids(resolution.get("spoken_sentence_ids")),
                "display_script": str(resolution.get("display_script") or scene.get("display_script") or "").strip(),
                "display_unit_ids": _unit_ids(resolution.get("display_unit_ids") or scene.get("display_unit_ids")),
                "display_sentence_ids": _unit_ids(resolution.get("display_sentence_ids")),
                "on_screen_text": list(resolution.get("on_screen_text") or scene.get("on_screen_text") or []),
            }
        )
    return scenes


def _sentence_units_for_evidence(evidence: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    existing = evidence.get("_sentence_units")
    if isinstance(existing, dict):
        return existing
    sentence_units = build_sentence_units(
        speech_units=list(evidence.get("speech_units") or []),
        display_units=list(evidence.get("display_units") or []),
    )
    evidence["_sentence_units"] = sentence_units
    return sentence_units


def _sentence_ids_for_unit_ids(sentences: list[dict[str, Any]], unit_ids: list[str]) -> list[str]:
    unit_set = set(unit_ids)
    selected: list[str] = []
    for sentence in sentences:
        sentence_unit_ids = {str(unit_id) for unit_id in sentence.get("unit_ids") or []}
        if sentence_unit_ids and sentence_unit_ids.issubset(unit_set):
            sentence_id = str(sentence.get("sentence_id") or "").strip()
            if sentence_id:
                selected.append(sentence_id)
    return selected


def _sentence_by_id(sentences: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(sentence.get("sentence_id")): sentence
        for sentence in sentences
        if str(sentence.get("sentence_id") or "").strip()
    }


def _unit_by_id(units: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(unit.get("unit_id")): unit
        for unit in units
        if str(unit.get("unit_id") or "").strip()
    }


def _dedupe_ids(values: list[Any]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        unit_id = str(value or "").strip()
        if not unit_id or unit_id in seen:
            continue
        result.append(unit_id)
        seen.add(unit_id)
    return result


def _attach_transcript_unit_trace(
    payload: dict[str, Any],
    evidence: dict[str, Any],
    resolutions: dict[int, dict[str, Any]],
) -> None:
    sentence_units = _sentence_units_for_evidence(evidence)
    coverage = (
        evidence.get("_unit_coverage_validation")
        if isinstance(evidence.get("_unit_coverage_validation"), dict)
        else {}
    )
    primary_field = coverage.get("primary_field") or (
        "display" if _is_subtitle_dominant_evidence(evidence) else "spoken"
    )
    payload["benchmark_transcript_unit_trace"] = {
        "version": "benchmark_transcript_unit_trace.v1",
        "route": str(evidence.get("pipeline_route") or "").strip(),
        "primary_field": str(primary_field),
        "raw_units": {
            "speech": _compact_unit_catalog(evidence.get("speech_units")),
            "display": _compact_unit_catalog(evidence.get("display_units")),
        },
        "sentence_units": sentence_units,
        "scene_assignments": _coverage_scenes(evidence=evidence, resolutions=resolutions),
        "unassigned_sentences": list(coverage.get("unassigned_sentences") or []),
        "retry_inputs": list(evidence.get("_sentence_assignment_retry_inputs") or []),
        "retry_outputs": list(evidence.get("_sentence_assignment_retry_outputs") or []),
        "display_unit_coverage": evidence.get("_display_unit_coverage_validation") or {},
        "display_retry_inputs": list(evidence.get("_display_unit_assignment_retry_inputs") or []),
        "display_retry_outputs": list(evidence.get("_display_unit_assignment_retry_outputs") or []),
    }


def _set_scene_script_resolution_debug(
    *,
    evidence: dict[str, Any],
    response_payload: dict[str, Any],
    validation_failures: list[dict[str, Any]],
    response_history: list[dict[str, Any]],
) -> None:
    evidence["_scene_script_resolution_debug"] = {
        "last_llm_response": _compact_scene_response(response_payload),
        "llm_response_history": list(response_history),
        "validation_failures": _compact_validation_failures(validation_failures),
        "unit_catalog_summary": {
            "speech_unit_count": len(evidence.get("speech_units") or []),
            "display_unit_count": len(evidence.get("display_units") or []),
            "fw_word_unit_count": len(evidence.get("fw_word_units") or []),
        },
        "unit_catalog": {
            "speech_units": _compact_unit_catalog(evidence.get("speech_units")),
            "display_units": _compact_unit_catalog(evidence.get("display_units")),
            "fw_word_units": _compact_unit_catalog(evidence.get("fw_word_units")),
        },
    }


def _compact_scene_response_attempt(
    *,
    response_payload: dict[str, Any],
    attempt: int,
    inference_mode: bool,
) -> dict[str, Any]:
    compacted = _compact_scene_response(response_payload)
    compacted["attempt"] = attempt
    compacted["inference_mode"] = inference_mode
    return compacted


def _compact_scene_response(response_payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": str(response_payload.get("version") or "").strip(),
        "scenes": [
            {
                "scene_number": scene.get("scene_number"),
                "spoken_transcript": str(scene.get("spoken_transcript") or "").strip(),
                "spoken_unit_ids": _unit_ids(scene.get("spoken_unit_ids")),
                "spoken_sentence_ids": _unit_ids(scene.get("spoken_sentence_ids")),
                "display_script": str(scene.get("display_script") or "").strip(),
                "display_unit_ids": _unit_ids(scene.get("display_unit_ids")),
                "display_sentence_ids": _unit_ids(scene.get("display_sentence_ids")),
                "confidence": str(scene.get("confidence") or "").strip(),
            }
            for scene in response_payload.get("scenes") or []
            if isinstance(scene, dict)
        ],
    }


def _compact_unit_catalog(units: Any) -> list[dict[str, Any]]:
    compacted = []
    for unit in units or []:
        if not isinstance(unit, dict):
            continue
        unit_id = str(unit.get("unit_id") or "").strip()
        text = str(unit.get("text") or "").strip()
        if not unit_id or not text:
            continue
        compacted.append(
            {
                "unit_id": unit_id,
                "text": text,
                "start_time_sec": unit.get("start_time_sec"),
                "end_time_sec": unit.get("end_time_sec"),
                "preferred_scene_number": unit.get("preferred_scene_number"),
                "type": unit.get("type"),
                "index": unit.get("index"),
                "is_overlay": unit.get("is_overlay"),
            }
        )
    return compacted


def _compact_validation_failures(failures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compacted = []
    for failure in failures:
        if not isinstance(failure, dict):
            continue
        compacted.append(
            {
                "scene_number": failure.get("scene_number"),
                "field": failure.get("field"),
                "reason": failure.get("reason"),
                "time_range": failure.get("time_range"),
                "candidate_spoken_transcript": failure.get("candidate_spoken_transcript"),
                "candidate_display_script": failure.get("candidate_display_script"),
            }
        )
    return compacted


def _attach_scene_script_resolution_debug(payload: dict[str, Any], evidence: dict[str, Any]) -> None:
    debug = evidence.get("_scene_script_resolution_debug")
    if isinstance(debug, dict):
        payload["scene_script_resolution_debug"] = debug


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


def _apply_field_scoped_corrections(
    *,
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    spoken_scene_numbers: set[int],
    display_scene_numbers: set[int],
) -> None:
    timeline_resolutions = build_full_timeline_resolutions(
        evidence=evidence,
        resolutions=resolutions,
    )
    if timeline_resolutions:
        for scene_number, timeline_resolution in timeline_resolutions.items():
            resolution = resolutions.get(scene_number)
            if resolution is None:
                continue
            if scene_number in spoken_scene_numbers:
                if "spoken_transcript" in timeline_resolution:
                    resolution["spoken_transcript"] = timeline_resolution["spoken_transcript"]
                if "spoken_unit_ids" in timeline_resolution:
                    resolution["spoken_unit_ids"] = timeline_resolution["spoken_unit_ids"]
                resolution["spoken_transcript_inaccurate"] = False
                resolution["spoken_transcript_inaccurate_reason"] = ""
            if scene_number in display_scene_numbers:
                if "display_script" in timeline_resolution:
                    resolution["display_script"] = timeline_resolution["display_script"]
                if "display_unit_ids" in timeline_resolution:
                    resolution["display_unit_ids"] = timeline_resolution["display_unit_ids"]
                if "on_screen_text" in timeline_resolution:
                    resolution["on_screen_text"] = timeline_resolution["on_screen_text"]
        spoken_scene_numbers = {
            scene_number
            for scene_number in spoken_scene_numbers
            if not str(timeline_resolutions.get(scene_number, {}).get("spoken_transcript") or "").strip()
        }

    scene_evidence_by_number = {
        int(scene.get("scene_number") or 0): scene
        for scene in evidence.get("scenes") or []
        if isinstance(scene, dict)
    }
    for scene_number in spoken_scene_numbers:
        resolution = resolutions.get(scene_number)
        if resolution is None:
            continue
        scene_evidence = scene_evidence_by_number.get(scene_number) or {}
        resolution["spoken_transcript"] = _correct_spoken_transcript_with_fw_flow(
            str(resolution.get("spoken_transcript") or ""),
            scene_evidence,
        )
        resolution["spoken_transcript_inaccurate"] = False
        resolution["spoken_transcript_inaccurate_reason"] = ""


def _apply_fw_scene_local_spoken_corrections(
    resolutions: dict[int, dict[str, Any]],
    evidence: dict[str, Any],
    scene_numbers: set[int],
) -> None:
    _apply_field_scoped_corrections(
        resolutions=resolutions,
        evidence=evidence,
        spoken_scene_numbers=scene_numbers,
        display_scene_numbers=set(),
    )


def _correct_spoken_transcript_with_fw_flow(candidate_spoken: str, scene_evidence: dict[str, Any]) -> str:
    fw_candidates = _fw_scene_local_candidates(scene_evidence)
    fw_text = " ".join(
        str(candidate.get("text") or "").strip()
        for candidate in fw_candidates
        if str(candidate.get("text") or "").strip()
    ).strip()
    if not fw_text:
        return ""

    candidate_spoken = str(candidate_spoken or "").strip()
    if not candidate_spoken:
        return fw_text

    chunks = _spoken_chunks(candidate_spoken)
    kept_chunks: list[str] = []
    first_kept_index: int | None = None
    for index, chunk in enumerate(chunks):
        if _is_trailing_boundary_fragment(
            chunk,
            index=index,
            chunks=chunks,
            fw_candidates=fw_candidates,
            scene_evidence=scene_evidence,
        ):
            continue
        if _spoken_chunk_matches_fw_flow(chunk, fw_text):
            if first_kept_index is None:
                first_kept_index = index
            kept_chunks.append(chunk)

    corrected = " ".join(kept_chunks).strip()
    if not corrected:
        return fw_text
    if first_kept_index and first_kept_index > 0:
        corrected = _prepend_missing_fw_prefix(corrected, fw_candidates)
    return corrected.strip()


def _spoken_chunks(value: str) -> list[str]:
    return [chunk.strip() for chunk in _SPOKEN_CHUNK_SPLIT_RE.split(str(value or "").strip()) if chunk.strip()]


def _spoken_chunk_matches_fw_flow(chunk: str, fw_text: str) -> bool:
    normalized_chunk = normalized_compare_text(chunk)
    normalized_fw = normalized_compare_text(fw_text)
    if not normalized_chunk:
        return False
    if normalized_chunk in normalized_fw or normalized_fw in normalized_chunk:
        return True
    match = _longest_common_substring_length(normalized_chunk, normalized_fw)
    if match < _SPOKEN_FW_MIN_OVERLAP_CHARS:
        return False
    return (match / max(1, len(normalized_chunk))) >= _SPOKEN_FW_MIN_OVERLAP_RATIO


def _is_trailing_boundary_fragment(
    chunk: str,
    *,
    index: int,
    chunks: list[str],
    fw_candidates: list[dict[str, Any]],
    scene_evidence: dict[str, Any],
) -> bool:
    if index != len(chunks) - 1:
        return False
    if _SPOKEN_SENTENCE_END_RE.search(str(chunk or "").strip()):
        return False
    scene_end = _number(scene_evidence.get("end_time_sec"))
    if scene_end is None:
        return False
    supporting = [
        candidate
        for candidate in fw_candidates
        if _spoken_chunk_matches_fw_flow(str(candidate.get("text") or ""), chunk)
    ]
    if not supporting:
        return False
    latest_end = max((_number(candidate.get("end_time_sec")) or 0.0) for candidate in supporting)
    return latest_end >= scene_end - 0.05


def _prepend_missing_fw_prefix(spoken: str, fw_candidates: list[dict[str, Any]]) -> str:
    normalized_spoken = normalized_compare_text(spoken)
    if not normalized_spoken:
        return spoken
    prefix: list[str] = []
    for candidate in fw_candidates:
        text = str(candidate.get("text") or "").strip()
        normalized_text = normalized_compare_text(text)
        if not normalized_text:
            continue
        prefix_window = normalized_spoken[: max(8, len(normalized_text) + 4)]
        if normalized_spoken.startswith(normalized_text) or normalized_text in prefix_window:
            break
        prefix.append(text)
    if not prefix:
        return spoken
    return f"{' '.join(prefix)} {spoken}".strip()


def _longest_common_substring_length(left: str, right: str) -> int:
    if not left or not right:
        return 0
    previous = [0] * (len(right) + 1)
    best = 0
    for left_char in left:
        current = [0] * (len(right) + 1)
        for index, right_char in enumerate(right, 1):
            if left_char == right_char:
                current[index] = previous[index - 1] + 1
                best = max(best, current[index])
        previous = current
    return best


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _fw_scene_local_candidates(scene_evidence: dict[str, Any]) -> list[dict[str, Any]]:
    signal = scene_evidence.get("speech_presence_signal")
    if not isinstance(signal, dict):
        return []
    candidates = signal.get("candidates") if isinstance(signal.get("candidates"), list) else []
    return [
        candidate
        for candidate in candidates
        if isinstance(candidate, dict) and candidate.get("scope") == "scene_local"
    ]


def _combined_validation_error(
    errors: list[SceneScriptResolutionValidationError],
) -> SceneScriptResolutionValidationError:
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


def _field_scene_numbers_from_validation_error(
    exc: SceneScriptResolutionValidationError,
) -> tuple[set[int], set[int]]:
    snapshot = _validation_snapshot_from_error(exc)
    spoken: set[int] = set()
    display: set[int] = set()
    failures = snapshot.get("validation_failures") if isinstance(snapshot.get("validation_failures"), list) else []
    for failure in failures:
        if not isinstance(failure, dict):
            continue
        scene_number = _scene_number_from_snapshot(failure)
        field = str(failure.get("field") or "").strip()
        if scene_number and field == "spoken":
            spoken.add(scene_number)
        elif scene_number and field == "display":
            display.add(scene_number)

    scene_number = _scene_number_from_snapshot(snapshot)
    field = str(getattr(exc, "field", "") or snapshot.get("field") or "").strip()
    if scene_number and field == "spoken":
        spoken.add(scene_number)
    elif scene_number and field == "display":
        display.add(scene_number)
    return spoken, display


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
    spoken_unit_ids = _unit_ids(resolution.get("spoken_unit_ids"))
    display_unit_ids = _unit_ids(resolution.get("display_unit_ids"))
    spoken_sentence_ids = _unit_ids(resolution.get("spoken_sentence_ids"))
    display_sentence_ids = _unit_ids(resolution.get("display_sentence_ids"))
    inference = bool(resolution.get("spoken_transcript_inference"))
    inference_reason = str(resolution.get("spoken_transcript_inference_reason") or "").strip()
    inaccurate = bool(resolution.get("spoken_transcript_inaccurate"))
    inaccurate_reason = str(resolution.get("spoken_transcript_inaccurate_reason") or "").strip()
    target["spoken_transcript"] = spoken_transcript
    target["spoken_unit_ids"] = spoken_unit_ids
    target["spoken_sentence_ids"] = spoken_sentence_ids
    target["spoken_transcript_inference"] = inference
    target["spoken_transcript_inference_reason"] = inference_reason if inference else ""
    target["spoken_transcript_inaccurate"] = inaccurate
    target["spoken_transcript_inaccurate_reason"] = inaccurate_reason if inaccurate else ""
    target["display_script"] = display_script
    target["display_unit_ids"] = display_unit_ids
    target["display_sentence_ids"] = display_sentence_ids
    target["script"] = display_script
    if isinstance(resolution.get("on_screen_text"), list):
        target["on_screen_text"] = [
            str(text).strip()
            for text in resolution.get("on_screen_text") or []
            if str(text).strip()
        ]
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


def _unit_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    ids = []
    seen = set()
    for item in value:
        unit_id = str(item or "").strip()
        if not unit_id or unit_id in seen:
            continue
        ids.append(unit_id)
        seen.add(unit_id)
    return ids


def _log_scene_workflow(
    *,
    message: str,
    step: str,
    project_id: str = "",
    benchmark_submission_id: str = "",
    **metadata: Any,
) -> None:
    try:
        from src.utils.runtime_logger import logger

        log_benchmark_workflow(
            logger,
            message=message,
            step=step,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            **metadata,
        )
    except Exception:
        return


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
        target_scene_numbers = json.dumps(
            validation_snapshot.get("target_scene_numbers") or [],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        fw_candidates = json.dumps(candidates, ensure_ascii=False, separators=(",", ":"))
        spoken_validation_units = json.dumps(
            validation_snapshot.get("spoken_validation_units") or [],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        logger.warning(
            "[SceneScriptResolution] AI inference retry requested "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"scene_number={validation_snapshot.get('scene_number')} "
            f"target_scene_numbers={target_scene_numbers} "
            f"failure_count={len(validation_snapshot.get('validation_failures') or [])} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"reason={validation_snapshot.get('reason')} detail={validation_error} "
            f"fw_scope={speech_presence.get('scope')} fw_candidate_count={len(candidates)} "
            f"fw_candidates={fw_candidates} "
            f"spoken_validation_units={spoken_validation_units}"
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
        target_scene_numbers = json.dumps(
            sorted(inference_scene_numbers),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        fw_candidates = json.dumps(candidates, ensure_ascii=False, separators=(",", ":"))
        logger.warning(
            "[SceneScriptResolution] AI inference generation started "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"target_scene_numbers={target_scene_numbers} "
            f"failed_scene_number={validation_snapshot.get('scene_number')} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"detail={validation_error} fw_scope={speech_presence.get('scope')} "
            f"fw_candidates={fw_candidates}"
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

        target_scene_numbers = json.dumps(
            sorted(inference_scene_numbers),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        response_scenes = json.dumps(
            _response_scene_summaries(response_payload),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        logger.warning(
            "[SceneScriptResolution] AI inference response received "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"target_scene_numbers={target_scene_numbers} "
            f"response_scenes={response_scenes}"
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
        target_scene_numbers = json.dumps(
            validation_snapshot.get("target_scene_numbers") or [],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        fw_candidates = json.dumps(candidates, ensure_ascii=False, separators=(",", ":"))
        spoken_validation_units = json.dumps(
            validation_snapshot.get("spoken_validation_units") or [],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        logger.warning(
            "[SceneScriptResolution] AI inference validation failed "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"scene_number={validation_snapshot.get('scene_number')} "
            f"target_scene_numbers={target_scene_numbers} "
            f"failure_count={len(validation_snapshot.get('validation_failures') or [])} "
            f"time_range={validation_snapshot.get('time_range')} "
            f"reason={validation_snapshot.get('reason')} detail={validation_error} "
            f"fw_scope={speech_presence.get('scope')} fw_candidate_count={len(candidates)} "
            f"fw_candidates={fw_candidates} "
            f"spoken_validation_units={spoken_validation_units}"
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
                "spoken_transcript": _clip_for_log(
                    str(resolutions.get(scene_number, {}).get("spoken_transcript") or ""),
                    180,
                ),
                "display_script": _clip_for_log(
                    str(resolutions.get(scene_number, {}).get("display_script") or ""),
                    180,
                ),
                "ai_inference": bool(resolutions.get(scene_number, {}).get("spoken_transcript_inference")),
                "inaccurate": bool(resolutions.get(scene_number, {}).get("spoken_transcript_inaccurate")),
            }
            for scene_number in sorted(scene_numbers)
        ]
        final_failed_scene_numbers = json.dumps(
            sorted(inaccurate_scene_numbers or set()),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        final_failure_summaries = json.dumps(
            _validation_failure_summaries(final_validation_snapshot),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        final_failed_candidate_spoken = _clip_for_log(
            str(final_validation_snapshot.get("candidate_spoken_transcript") or ""),
            180,
        )
        final_spoken_validation_units = json.dumps(
            final_validation_snapshot.get("spoken_validation_units") or [],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        results = json.dumps(result_summaries, ensure_ascii=False, separators=(",", ":"))
        logger.warning(
            "[SceneScriptResolution] AI inference result "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"status={status} initial_failed_scene={initial_validation_snapshot.get('scene_number')} "
            f"initial_time_range={initial_validation_snapshot.get('time_range')} "
            f"final_failed_scene={final_validation_snapshot.get('scene_number') or ''} "
            f"final_failed_scene_numbers={final_failed_scene_numbers} "
            f"final_time_range={final_validation_snapshot.get('time_range') or ''} "
            f"final_failure_reason={final_validation_snapshot.get('reason') or ''} "
            f"final_failure_summaries={final_failure_summaries} "
            f"final_failed_candidate_spoken={final_failed_candidate_spoken} "
            f"final_spoken_validation_units={final_spoken_validation_units} "
            f"results={results}"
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
