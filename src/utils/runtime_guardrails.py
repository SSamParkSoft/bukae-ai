from __future__ import annotations

from pathlib import Path
from shutil import disk_usage
from typing import Any


def inspect_runtime_guardrails(
    *,
    temp_dir: str,
    local_vlm_enabled: bool,
    local_vlm_model_name: str,
    min_free_gb: float = 20.0,
    max_cache_gb: float = 10.0,
) -> dict[str, Any]:
    temp_path = Path(temp_dir)
    usage = disk_usage(temp_path)
    free_gb = round(usage.free / (1024 ** 3), 3)
    total_gb = round(usage.total / (1024 ** 3), 3)

    cache_targets = {
        "framebank": temp_path / "framebank",
        "deep_dive_cache": temp_path / "deep_dive_cache",
    }
    cache_sizes = {
        name: _directory_size_gb(path)
        for name, path in cache_targets.items()
    }
    total_cache_gb = round(sum(cache_sizes.values()), 3)

    warnings: list[str] = []
    recommendations: list[str] = []

    if free_gb < float(min_free_gb):
        warnings.append(
            f"temp_dir free space {free_gb}GB is below threshold {round(float(min_free_gb), 3)}GB"
        )
        recommendations.append("framebank/deep_dive_cache 정리 또는 temp 볼륨 확장이 필요합니다.")

    if total_cache_gb > float(max_cache_gb):
        warnings.append(
            f"tracked cache usage {total_cache_gb}GB exceeds threshold {round(float(max_cache_gb), 3)}GB"
        )
        recommendations.append("오래된 framebank/deep_dive_cache를 우선 정리하세요.")

    if local_vlm_enabled and (free_gb < float(min_free_gb) or total_cache_gb > float(max_cache_gb)):
        recommendations.append("운영 중에는 LOCAL_VLM_ENABLED=false 로 내려서 GPU/디스크 압박을 줄이세요.")

    if local_vlm_enabled and not str(local_vlm_model_name or "").strip():
        warnings.append("LOCAL_VLM_ENABLED=true but LOCAL_VLM_MODEL_NAME is empty")
        recommendations.append("모델명을 지정하거나 LOCAL_VLM_ENABLED=false 로 비활성화하세요.")

    return {
        "status": "warn" if warnings else "ok",
        "temp_dir": str(temp_path),
        "disk": {
            "total_gb": total_gb,
            "free_gb": free_gb,
            "min_free_gb_threshold": round(float(min_free_gb), 3),
        },
        "cache": {
            "tracked_dirs": {key: str(value) for key, value in cache_targets.items()},
            "sizes_gb": cache_sizes,
            "total_cache_gb": total_cache_gb,
            "max_cache_gb_threshold": round(float(max_cache_gb), 3),
        },
        "local_vlm": {
            "enabled": bool(local_vlm_enabled),
            "model_name": str(local_vlm_model_name or "").strip(),
        },
        "warnings": warnings,
        "recommendations": recommendations,
    }


def _directory_size_gb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total_bytes = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total_bytes += child.stat().st_size
            except OSError:
                continue
    return round(total_bytes / (1024 ** 3), 3)
