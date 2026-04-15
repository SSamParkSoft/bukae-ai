from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import ray

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.pipeline.analysis_lane_pool import get_analysis_lane_pool
from src.utils.settings import settings


def _assigned_gpu(meta: dict) -> int | None:
    assigned = list(meta.get("assigned_gpu_ids") or [])
    if not assigned:
        return None
    try:
        return int(assigned[0])
    except (TypeError, ValueError):
        return None


def _build_checks(snapshot: dict) -> dict[str, object]:
    actor_metadata = []
    for key in ("vision_actor_metadata", "audio_actor_metadata", "clip_actor_metadata"):
        actor_metadata.extend(list(snapshot.get(key) or []))

    assigned_counter = Counter()
    preferred_mismatch = []
    reserved_conflicts = []
    schedulable_ids = set(snapshot.get("schedulable_gpu_ids") or [])
    reserved_ids = set(snapshot.get("reserved_gpu_ids") or [])

    for item in actor_metadata:
        assigned_gpu = _assigned_gpu(item)
        preferred_gpu = item.get("preferred_gpu_id")
        lane_type = str(item.get("lane_type") or "")
        slot = item.get("actor_slot")

        if assigned_gpu is not None:
            assigned_counter[assigned_gpu] += 1
            if reserved_ids and assigned_gpu in reserved_ids:
                reserved_conflicts.append(
                    {
                        "lane_type": lane_type,
                        "actor_slot": slot,
                        "assigned_gpu": assigned_gpu,
                    }
                )
        if preferred_gpu is not None and assigned_gpu is not None and int(preferred_gpu) != assigned_gpu:
            preferred_mismatch.append(
                {
                    "lane_type": lane_type,
                    "actor_slot": slot,
                    "preferred_gpu": int(preferred_gpu),
                    "assigned_gpu": assigned_gpu,
                }
            )

    coverage = sorted(gpu_id for gpu_id in assigned_counter if gpu_id in schedulable_ids)
    expected_total = (
        int(snapshot.get("vision_actor_count", 0) or 0)
        + int(snapshot.get("audio_actor_count", 0) or 0)
        + int(snapshot.get("clip_actor_count", 0) or 0)
    )
    assigned_total = sum(assigned_counter.values())

    return {
        "expected_actor_total": expected_total,
        "assigned_actor_total": assigned_total,
        "all_warmed_actors_report_gpu": assigned_total == expected_total,
        "schedulable_gpu_coverage": coverage,
        "schedulable_gpu_coverage_complete": len(coverage) == len(schedulable_ids),
        "assigned_gpu_counts": dict(sorted(assigned_counter.items())),
        "preferred_gpu_mismatches": preferred_mismatch,
        "reserved_gpu_conflicts": reserved_conflicts,
        "degraded_mode": bool(snapshot.get("degraded_mode")),
    }


def main() -> int:
    if not ray.is_initialized():
        ray.init(ignore_reinit_error=True, num_gpus=settings.ray_num_gpus or None)

    pool = get_analysis_lane_pool()
    snapshot = pool.status_snapshot()
    output = {
        "status": snapshot,
        "checks": _build_checks(snapshot),
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
