from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def parse_env_file(path: str | Path | None) -> dict[str, str]:
    if path is None:
        return {}
    env_path = Path(path)
    if not env_path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        values[key.strip()] = raw_value.strip().strip('"').strip("'")
    return values


def parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def parse_gpu_ids(value: Any, default: list[int] | None = None) -> list[int]:
    if value is None:
        return list(default or [])
    if isinstance(value, list):
        result: list[int] = []
        for item in value:
            try:
                result.append(int(item))
            except (TypeError, ValueError):
                continue
        return result

    raw = str(value).strip()
    if not raw:
        return list(default or [])

    if raw.startswith("[") and raw.endswith("]"):
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, list):
            return parse_gpu_ids(decoded, default=default)

    result: list[int] = []
    for item in raw.split(","):
        token = item.strip()
        if not token:
            continue
        try:
            result.append(int(token))
        except ValueError:
            continue
    return result or list(default or [])


def _dedupe(ids: list[int]) -> list[int]:
    ordered: list[int] = []
    for gpu_id in ids:
        if gpu_id not in ordered:
            ordered.append(gpu_id)
    return ordered


def build_analysis_topology(env: Mapping[str, Any]) -> dict[str, Any]:
    raw_production_gpu_ids = env.get("AI_GPU_IDS")
    raw_experiment_gpu_ids = env.get("AI_EXPERIMENT_GPU_IDS")
    production_gpu_ids = parse_gpu_ids(raw_production_gpu_ids, default=[0, 1, 2])
    experiment_default = [3] if raw_experiment_gpu_ids is None else []
    experiment_gpu_ids = parse_gpu_ids(raw_experiment_gpu_ids, default=experiment_default)
    worker_mode = str(env.get("ANALYSIS_WORKER_MODE") or "production").strip().lower()
    reserve_requested = max(0, parse_int(env.get("ANALYSIS_GPU_RESERVE_COUNT"), default=0))

    if worker_mode == "experiment":
        worker_visible_gpu_ids = experiment_gpu_ids
    elif worker_mode == "production":
        worker_visible_gpu_ids = production_gpu_ids
    else:
        worker_visible_gpu_ids = _dedupe(production_gpu_ids + experiment_gpu_ids)

    visible_count = len(worker_visible_gpu_ids)
    if worker_mode != "production" or visible_count <= 1:
        effective_reserve = 0
    else:
        effective_reserve = min(reserve_requested, max(0, visible_count - 1))

    schedulable_count = max(1, visible_count - effective_reserve) if visible_count > 0 else 0
    schedulable_gpu_ids = worker_visible_gpu_ids[:schedulable_count]
    reserved_gpu_ids = [gpu_id for gpu_id in worker_visible_gpu_ids if gpu_id not in schedulable_gpu_ids]

    return {
        "worker_mode": worker_mode,
        "production_gpu_ids": production_gpu_ids,
        "experiment_gpu_ids": experiment_gpu_ids,
        "worker_visible_gpu_ids": worker_visible_gpu_ids,
        "analysis_gpu_reserve_count": reserve_requested,
        "effective_analysis_gpu_reserve_count": effective_reserve,
        "analysis_schedulable_gpu_ids": schedulable_gpu_ids,
        "analysis_reserved_gpu_ids": reserved_gpu_ids,
        "analysis_schedulable_gpu_count": len(schedulable_gpu_ids),
        "local_vlm_enabled": parse_bool(env.get("LOCAL_VLM_ENABLED"), default=False),
        "local_vlm_model_name": str(env.get("LOCAL_VLM_MODEL_NAME") or "").strip(),
        "vision_actor_count_override": parse_int(env.get("ANALYSIS_VISION_ACTOR_COUNT_OVERRIDE"), default=0),
        "audio_actor_count_override": parse_int(env.get("ANALYSIS_AUDIO_ACTOR_COUNT_OVERRIDE"), default=0),
        "clip_actor_count_override": parse_int(env.get("ANALYSIS_CLIP_ACTOR_COUNT_OVERRIDE"), default=0),
    }


def build_backend_worker_topology(env: Mapping[str, Any]) -> dict[str, Any]:
    gpu_device_count = max(1, parse_int(env.get("GPU_DEVICE_COUNT"), default=8))
    gpu_allowed_ids = parse_gpu_ids(
        env.get("GPU_ALLOWED_IDS") or env.get("CUDA_VISIBLE_DEVICES"),
        default=list(range(gpu_device_count)),
    )
    worker_concurrency = max(1, parse_int(env.get("WORKER_CONCURRENCY"), default=1))
    scene_concurrency = max(1, parse_int(env.get("SCENE_CONCURRENCY"), default=4))

    return {
        "use_gpu_acceleration": parse_bool(env.get("USE_GPU_ACCELERATION"), default=False),
        "gpu_device_count": gpu_device_count,
        "gpu_allowed_ids": gpu_allowed_ids,
        "worker_concurrency": worker_concurrency,
        "scene_concurrency": scene_concurrency,
        "gpu_preset": str(env.get("GPU_PRESET") or "p4").strip(),
        "nvenc_cq_target": parse_int(env.get("NVENC_CQ_TARGET"), default=25),
        "estimated_parallel_scene_slots": worker_concurrency * scene_concurrency,
    }


def build_shared_gpu_report(
    analysis_env: Mapping[str, Any],
    backend_env: Mapping[str, Any],
) -> dict[str, Any]:
    analysis = build_analysis_topology(analysis_env)
    backend = build_backend_worker_topology(backend_env)

    analysis_schedulable = set(analysis["analysis_schedulable_gpu_ids"])
    analysis_reserved = set(analysis["analysis_reserved_gpu_ids"])
    backend_allowed = set(backend["gpu_allowed_ids"])

    status = "ok"
    warnings: list[str] = []
    recommendations: list[str] = []

    schedulable_overlap = sorted(analysis_schedulable & backend_allowed)
    reserved_overlap = sorted(analysis_reserved & backend_allowed)

    if backend["use_gpu_acceleration"] and schedulable_overlap:
        status = "warn"
        warnings.append(
            "analysis schedulable GPU와 backend encoding GPU가 겹칩니다: "
            f"{schedulable_overlap}"
        )
        recommendations.append(
            "bukae-ai의 ANALYSIS_GPU_RESERVE_COUNT를 늘리거나 backend worker의 GPU_ALLOWED_IDS를 reserve GPU로 분리하세요."
        )

    if backend["use_gpu_acceleration"] and not backend_allowed:
        status = "warn"
        warnings.append("backend worker GPU_ALLOWED_IDS가 비어 있습니다.")
        recommendations.append("backend worker에 GPU_ALLOWED_IDS 또는 CUDA_VISIBLE_DEVICES를 명시하세요.")

    if backend["use_gpu_acceleration"] and analysis["worker_mode"] == "production" and not analysis_reserved:
        status = "warn"
        warnings.append("production analysis worker에 reserve GPU가 없습니다.")
        recommendations.append("shared GPU 서버라면 ANALYSIS_GPU_RESERVE_COUNT=1 이상을 우선 적용하세요.")

    if backend["use_gpu_acceleration"] and analysis_reserved and not reserved_overlap:
        status = "warn"
        warnings.append(
            "analysis reserved GPU와 backend worker GPU_ALLOWED_IDS가 연결되지 않았습니다."
        )
        recommendations.append(
            "reserve 목적이라면 backend worker GPU_ALLOWED_IDS가 analysis_reserved_gpu_ids와 겹치도록 정렬하세요."
        )

    backend_gpu_count = len(backend["gpu_allowed_ids"])
    if backend["worker_concurrency"] > max(backend_gpu_count, 1):
        status = "warn"
        warnings.append(
            "backend worker_concurrency가 허용 GPU 수보다 큽니다: "
            f"{backend['worker_concurrency']} > {backend_gpu_count}"
        )
        recommendations.append(
            "encoding 지연이 보이면 WORKER_CONCURRENCY를 GPU 수 이하로 낮추고 SCENE_CONCURRENCY도 함께 조정하세요."
        )

    if backend["estimated_parallel_scene_slots"] > max(backend_gpu_count, 1) * 2:
        status = "warn"
        warnings.append(
            "backend estimated parallel scene slots가 높습니다: "
            f"{backend['estimated_parallel_scene_slots']}"
        )
        recommendations.append(
            "SCENE_CONCURRENCY를 1~2 수준으로 줄여 NVENC와 scene render burst를 완화하세요."
        )

    if analysis["local_vlm_enabled"] and analysis_reserved:
        recommendations.append(
            "Local VLM을 켠 상태에서는 reserve GPU를 analysis에 다시 포함시키지 말고, 인코딩 지연 시 LOCAL_VLM_ENABLED=false 로 먼저 내려가세요."
        )
    elif analysis["local_vlm_enabled"]:
        status = "warn"
        warnings.append("Local VLM이 켜져 있지만 reserve GPU가 없습니다.")
        recommendations.append(
            "LOCAL_VLM_ENABLED=true 운영 시에는 ANALYSIS_GPU_RESERVE_COUNT=1 이상을 고려하세요."
        )

    return {
        "status": status,
        "analysis": analysis,
        "backend_worker": backend,
        "overlap": {
            "analysis_schedulable_vs_backend": schedulable_overlap,
            "analysis_reserved_vs_backend": reserved_overlap,
        },
        "warnings": warnings,
        "recommendations": recommendations,
    }
