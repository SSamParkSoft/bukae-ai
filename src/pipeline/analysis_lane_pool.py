from __future__ import annotations

import ray

from src.utils.settings import settings
from src.utils.runtime_logger import logger


class AnalysisLanePool:
    def __init__(self):
        self._vision_actors = []
        self._audio_actors = []
        self._clip_actors = []
        self._vision_actor_meta = []
        self._audio_actor_meta = []
        self._clip_actor_meta = []
        self._vision_index = 0
        self._audio_index = 0
        self._clip_index = 0
        self._degraded_mode = False
        self._degraded_reasons: list[str] = []
        self._lane_plan: dict[str, int] = {}
        self._lane_affinity: dict[str, list[int | None]] = {}

    def warmup(self) -> None:
        if self._vision_actors or self._audio_actors or self._clip_actors:
            return

        from src.pipeline.analysis_vision_task import VisionAnalysisActor
        from src.pipeline.analysis_audio_ocr_task import AudioOcrAnalysisActor
        from src.pipeline.clip_classification_task import ClipClassificationActor

        lane_plan = build_analysis_lane_plan(
            schedulable_gpu_count=settings.analysis_schedulable_gpu_count,
            topology_profile=settings.ai_gpu_topology_profile,
            vision_actor_count_override=settings.analysis_vision_actor_count_override,
            audio_actor_count_override=settings.analysis_audio_actor_count_override,
            clip_actor_count_override=settings.analysis_clip_actor_count_override,
        )
        lane_affinity = build_analysis_lane_affinity_plan(
            schedulable_gpu_ids=settings.analysis_schedulable_gpu_ids,
            lane_plan=lane_plan,
        )
        self._lane_plan = dict(lane_plan)
        self._lane_affinity = {
            key: list(value or [])
            for key, value in lane_affinity.items()
        }

        vision_actor_count = lane_plan["vision_actor_count"]
        audio_actor_count = lane_plan["audio_actor_count"]
        clip_actor_count = lane_plan["clip_actor_count"]

        self._vision_actors = self._build_lane_actors(
            VisionAnalysisActor,
            lane_type="vision",
            preferred_gpu_ids=lane_affinity["vision_preferred_gpu_ids"],
        )
        self._audio_actors = self._build_lane_actors(
            AudioOcrAnalysisActor,
            lane_type="audio",
            preferred_gpu_ids=lane_affinity["audio_preferred_gpu_ids"],
        )
        self._clip_actors = self._build_lane_actors(
            ClipClassificationActor,
            lane_type="clip",
            preferred_gpu_ids=lane_affinity["clip_preferred_gpu_ids"],
        )

        self._vision_actors, self._vision_actor_meta = self._warmup_lane_actors("vision", self._vision_actors)
        self._audio_actors, self._audio_actor_meta = self._warmup_lane_actors("audio", self._audio_actors)
        self._clip_actors, self._clip_actor_meta = self._warmup_lane_actors("clip", self._clip_actors)

        if not self._vision_actors:
            self._degraded_reasons.append("vision_lane_unavailable")
        if not self._audio_actors:
            self._degraded_reasons.append("audio_lane_unavailable")
        self._degraded_mode = bool(self._degraded_reasons)

        logger.info(
            "[AnalysisLanePool] warmup 완료 "
            f"(vision={len(self._vision_actors)}, audio={len(self._audio_actors)}, clip={len(self._clip_actors)}, "
            f"profile={settings.ai_gpu_topology_profile}, mode={settings.analysis_worker_mode}, "
            f"visible={settings.worker_visible_gpu_ids}, reserve={settings.effective_analysis_gpu_reserve_count}, "
            f"schedulable={settings.analysis_schedulable_gpu_count}, "
            f"schedulable_ids={settings.analysis_schedulable_gpu_ids}, reserved_ids={settings.analysis_reserved_gpu_ids}, "
            f"degraded={self._degraded_mode}, degraded_reasons={self._degraded_reasons})"
        )
        for lane_type, metadata in (
            ("vision", self._vision_actor_meta),
            ("audio", self._audio_actor_meta),
            ("clip", self._clip_actor_meta),
        ):
            for item in metadata:
                logger.info(
                    "[AnalysisLanePool] actor 라우팅 "
                    f"(lane={lane_type}, slot={item.get('actor_slot')}, preferred_gpu={item.get('preferred_gpu_id')}, "
                    f"assigned={item.get('assigned_gpu_ids')}, cuda_visible={item.get('cuda_visible_devices')}, "
                    f"host={item.get('hostname')}, pid={item.get('pid')})"
                )

    def run_parallel_analysis(self, job_id: str, video_path: str):
        if not self.can_run_analysis():
            raise RuntimeError(f"analysis lane pool is degraded: {self._degraded_reasons}")
        vision_actor = self._next_actor(self._vision_actors, "vision")
        audio_actor = self._next_actor(self._audio_actors, "audio")
        return ray.get(
            [
                vision_actor.analyze.remote(job_id, video_path),
                audio_actor.analyze.remote(job_id, video_path),
            ]
        )

    def run_sequential_analysis(self, job_id: str, video_path: str):
        if not self.can_run_analysis():
            raise RuntimeError(f"analysis lane pool is degraded: {self._degraded_reasons}")
        vision_actor = self._next_actor(self._vision_actors, "vision")
        audio_actor = self._next_actor(self._audio_actors, "audio")
        vision_result = ray.get(vision_actor.analyze.remote(job_id, video_path))
        audio_result = ray.get(audio_actor.analyze.remote(job_id, video_path))
        return vision_result, audio_result

    def run_clip_classification(self, job_id: str, video_path: str, max_frames: int):
        clip_actor = self._next_actor(self._clip_actors, "clip")
        return ray.get(clip_actor.classify.remote(job_id, video_path, max_frames))

    def run_clip_classification_from_frame_bank(self, job_id: str, frame_bank: dict, max_frames: int):
        return ray.get(self.submit_clip_classification_from_frame_bank(job_id, frame_bank, max_frames))

    def run_object_detection_from_frame_bank(self, job_id: str, frame_bank: dict):
        return ray.get(self.submit_object_detection_from_frame_bank(job_id, frame_bank))

    def run_ocr_from_frame_bank(self, job_id: str, frame_bank: dict):
        return ray.get(self.submit_ocr_from_frame_bank(job_id, frame_bank))

    def submit_clip_classification_from_frame_bank(self, job_id: str, frame_bank: dict, max_frames: int):
        clip_actor = self._next_actor(self._clip_actors, "clip")
        return clip_actor.classify_from_frame_bank.remote(job_id, frame_bank, max_frames)

    def submit_object_detection_from_frame_bank(self, job_id: str, frame_bank: dict):
        vision_actor = self._next_actor(self._vision_actors, "vision")
        return vision_actor.analyze_objects_from_frame_bank.remote(job_id, frame_bank)

    def submit_ocr_from_frame_bank(self, job_id: str, frame_bank: dict):
        audio_actor = self._next_actor(self._audio_actors, "audio")
        return audio_actor.analyze_ocr_from_frame_bank.remote(job_id, frame_bank)

    def collect_framebank_enhancements(self, refs: dict[str, object]) -> dict[str, object]:
        ordered_refs = [
            (key, ref)
            for key, ref in refs.items()
            if ref is not None
        ]
        if not ordered_refs:
            return {}
        results = ray.get([ref for _, ref in ordered_refs])
        return {
            key: result
            for (key, _), result in zip(ordered_refs, results)
        }

    def _next_actor(self, actors, actor_type: str):
        if not actors:
            raise RuntimeError(f"{actor_type} actor pool 이 초기화되지 않았습니다.")

        if actor_type == "vision":
            index = self._vision_index % len(actors)
            actor = actors[index]
            self._vision_index += 1
            self._log_lane_selection(actor_type, index)
            return actor
        if actor_type == "audio":
            index = self._audio_index % len(actors)
            actor = actors[index]
            self._audio_index += 1
            self._log_lane_selection(actor_type, index)
            return actor

        index = self._clip_index % len(actors)
        actor = actors[index]
        self._clip_index += 1
        self._log_lane_selection(actor_type, index)
        return actor

    def _log_lane_selection(self, actor_type: str, index: int) -> None:
        meta_list = {
            "vision": self._vision_actor_meta,
            "audio": self._audio_actor_meta,
            "clip": self._clip_actor_meta,
        }.get(actor_type, [])
        meta = meta_list[index] if index < len(meta_list) else {}
        logger.info(
            "[AnalysisLanePool] lane 선택 "
            f"(lane={actor_type}, slot={meta.get('actor_slot', index)}, preferred_gpu={meta.get('preferred_gpu_id')}, "
            f"assigned={meta.get('assigned_gpu_ids')}, host={meta.get('hostname')}, pid={meta.get('pid')})"
        )

    def can_run_analysis(self) -> bool:
        return bool(self._vision_actors) and bool(self._audio_actors)

    def status_snapshot(self) -> dict[str, object]:
        return {
            "vision_actor_count": len(self._vision_actors),
            "audio_actor_count": len(self._audio_actors),
            "clip_actor_count": len(self._clip_actors),
            "degraded_mode": self._degraded_mode,
            "degraded_reasons": list(self._degraded_reasons),
            "topology_profile": settings.ai_gpu_topology_profile,
            "worker_mode": settings.analysis_worker_mode,
            "visible_gpu_ids": list(settings.worker_visible_gpu_ids),
            "schedulable_gpu_count": settings.analysis_schedulable_gpu_count,
            "schedulable_gpu_ids": list(settings.analysis_schedulable_gpu_ids),
            "reserved_gpu_ids": list(settings.analysis_reserved_gpu_ids),
            "effective_analysis_gpu_reserve_count": settings.effective_analysis_gpu_reserve_count,
            "lane_plan": dict(self._lane_plan),
            "lane_affinity": {
                key: list(value or [])
                for key, value in self._lane_affinity.items()
            },
            "vision_actor_metadata": list(self._vision_actor_meta),
            "audio_actor_metadata": list(self._audio_actor_meta),
            "clip_actor_metadata": list(self._clip_actor_meta),
        }

    def _build_lane_actors(self, actor_cls, *, lane_type: str, preferred_gpu_ids: list[int | None]):
        actors = []
        for index, preferred_gpu_id in enumerate(preferred_gpu_ids):
            try:
                actors.append(
                    actor_cls.remote(
                        actor_slot=index,
                        preferred_gpu_id=preferred_gpu_id,
                    )
                )
            except Exception as exc:
                logger.warning(
                    "[AnalysisLanePool] actor 생성 실패 "
                    f"(lane={lane_type}, slot={index}, preferred_gpu={preferred_gpu_id}, error={exc})"
                )
                self._degraded_reasons.append(f"{lane_type}_actor_spawn_failed")
        return actors

    def _warmup_lane_actors(self, lane_type: str, actors):
        warmed_actors = []
        metadata = []
        for index, actor in enumerate(list(actors or [])):
            try:
                meta = ray.get(actor.warmup.remote())
                warmed_actors.append(actor)
                metadata.append(meta)
            except Exception as exc:
                logger.warning(
                    "[AnalysisLanePool] actor warmup 실패 "
                    f"(lane={lane_type}, slot={index}, error={exc})"
                )
                self._degraded_reasons.append(f"{lane_type}_actor_warmup_failed")
                try:
                    ray.kill(actor, no_restart=True)
                except Exception:
                    pass
        return warmed_actors, metadata


_analysis_lane_pool: AnalysisLanePool | None = None


def get_analysis_lane_pool() -> AnalysisLanePool:
    global _analysis_lane_pool
    if _analysis_lane_pool is None:
        _analysis_lane_pool = AnalysisLanePool()
        _analysis_lane_pool.warmup()
    return _analysis_lane_pool


def build_analysis_lane_plan(
    *,
    schedulable_gpu_count: int,
    topology_profile: str,
    vision_actor_count_override: int = 0,
    audio_actor_count_override: int = 0,
    clip_actor_count_override: int = 0,
) -> dict[str, int]:
    effective = max(0, int(schedulable_gpu_count or 0))
    profile = str(topology_profile or "balanced").strip().lower()

    if effective <= 0:
        return {
            "vision_actor_count": 0,
            "audio_actor_count": 0,
            "clip_actor_count": 0,
        }

    if profile == "analysis-first":
        plan = {
            "vision_actor_count": 2 if effective >= 4 else 1,
            "audio_actor_count": 2 if effective >= 6 else 1,
            "clip_actor_count": 1 if effective >= 3 else 0,
        }
        return _apply_actor_count_overrides(
            plan,
            effective_gpu_count=effective,
            vision_actor_count_override=vision_actor_count_override,
            audio_actor_count_override=audio_actor_count_override,
            clip_actor_count_override=clip_actor_count_override,
        )

    if profile == "clip-heavy":
        plan = {
            "vision_actor_count": 1,
            "audio_actor_count": 1,
            "clip_actor_count": 2 if effective >= 5 else (1 if effective >= 3 else 0),
        }
        return _apply_actor_count_overrides(
            plan,
            effective_gpu_count=effective,
            vision_actor_count_override=vision_actor_count_override,
            audio_actor_count_override=audio_actor_count_override,
            clip_actor_count_override=clip_actor_count_override,
        )

    plan = {
        "vision_actor_count": 2 if effective >= 5 else 1,
        "audio_actor_count": 2 if effective >= 6 else 1,
        "clip_actor_count": 2 if effective >= 7 else (1 if effective >= 3 else 0),
    }
    return _apply_actor_count_overrides(
        plan,
        effective_gpu_count=effective,
        vision_actor_count_override=vision_actor_count_override,
        audio_actor_count_override=audio_actor_count_override,
        clip_actor_count_override=clip_actor_count_override,
    )


def _apply_actor_count_overrides(
    plan: dict[str, int],
    *,
    effective_gpu_count: int,
    vision_actor_count_override: int,
    audio_actor_count_override: int,
    clip_actor_count_override: int,
) -> dict[str, int]:
    adjusted = dict(plan)
    overrides = {
        "vision_actor_count": vision_actor_count_override,
        "audio_actor_count": audio_actor_count_override,
        "clip_actor_count": clip_actor_count_override,
    }
    for key, value in overrides.items():
        override_value = int(value or 0)
        if override_value > 0:
            adjusted[key] = min(override_value, effective_gpu_count)
    return adjusted


def build_analysis_lane_affinity_plan(
    *,
    schedulable_gpu_ids: list[int],
    lane_plan: dict[str, int],
) -> dict[str, list[int | None]]:
    gpu_ids = list(schedulable_gpu_ids or [])
    if not gpu_ids:
        return {
            "vision_preferred_gpu_ids": [None] * int(lane_plan.get("vision_actor_count", 0) or 0),
            "audio_preferred_gpu_ids": [None] * int(lane_plan.get("audio_actor_count", 0) or 0),
            "clip_preferred_gpu_ids": [None] * int(lane_plan.get("clip_actor_count", 0) or 0),
        }

    lane_order = [
        ("vision_preferred_gpu_ids", int(lane_plan.get("vision_actor_count", 0) or 0)),
        ("audio_preferred_gpu_ids", int(lane_plan.get("audio_actor_count", 0) or 0)),
        ("clip_preferred_gpu_ids", int(lane_plan.get("clip_actor_count", 0) or 0)),
    ]
    affinity: dict[str, list[int | None]] = {}
    cursor = 0
    for key, count in lane_order:
        affinity[key] = []
        for _ in range(count):
            affinity[key].append(gpu_ids[cursor % len(gpu_ids)])
            cursor += 1
    return affinity
