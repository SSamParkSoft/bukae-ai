from __future__ import annotations

import ray

from src.utils.settings import settings
from src.utils.status_logger import logger


class AnalysisLanePool:
    def __init__(self):
        self._vision_actors = []
        self._audio_actors = []
        self._clip_actors = []
        self._vision_index = 0
        self._audio_index = 0
        self._clip_index = 0

    def warmup(self) -> None:
        if self._vision_actors or self._audio_actors or self._clip_actors:
            return

        from src.pipeline.analysis_vision_task import VisionAnalysisActor
        from src.pipeline.analysis_audio_ocr_task import AudioOcrAnalysisActor
        from src.pipeline.clip_classification_task import ClipClassificationActor

        production_gpu_count = len(settings.production_gpu_ids)
        experiment_gpu_count = len(settings.experiment_gpu_ids)

        vision_actor_count = 1 if production_gpu_count >= 1 else 0
        audio_actor_count = 1 if production_gpu_count >= 2 else vision_actor_count
        clip_actor_count = 1 if (production_gpu_count + experiment_gpu_count) >= 3 else 0

        self._vision_actors = [VisionAnalysisActor.remote() for _ in range(vision_actor_count)]
        self._audio_actors = [AudioOcrAnalysisActor.remote() for _ in range(audio_actor_count)]
        self._clip_actors = [ClipClassificationActor.remote() for _ in range(clip_actor_count)]

        warmup_calls = (
            [actor.warmup.remote() for actor in self._vision_actors]
            + [actor.warmup.remote() for actor in self._audio_actors]
            + [actor.warmup.remote() for actor in self._clip_actors]
        )
        if warmup_calls:
            ray.get(warmup_calls)

        logger.info(
            "[AnalysisLanePool] warmup 완료 "
            f"(vision={len(self._vision_actors)}, audio={len(self._audio_actors)}, clip={len(self._clip_actors)}, "
            f"profile={settings.ai_gpu_topology_profile}, mode={settings.analysis_worker_mode}, "
            f"visible={settings.worker_visible_gpu_ids})"
        )

    def run_parallel_analysis(self, job_id: str, video_path: str):
        vision_actor = self._next_actor(self._vision_actors, "vision")
        audio_actor = self._next_actor(self._audio_actors, "audio")
        return ray.get(
            [
                vision_actor.analyze.remote(job_id, video_path),
                audio_actor.analyze.remote(job_id, video_path),
            ]
        )

    def run_sequential_analysis(self, job_id: str, video_path: str):
        vision_actor = self._next_actor(self._vision_actors, "vision")
        audio_actor = self._next_actor(self._audio_actors, "audio")
        vision_result = ray.get(vision_actor.analyze.remote(job_id, video_path))
        audio_result = ray.get(audio_actor.analyze.remote(job_id, video_path))
        return vision_result, audio_result

    def run_clip_classification(self, job_id: str, video_path: str, max_frames: int):
        clip_actor = self._next_actor(self._clip_actors, "clip")
        return ray.get(clip_actor.classify.remote(job_id, video_path, max_frames))

    def _next_actor(self, actors, actor_type: str):
        if not actors:
            raise RuntimeError(f"{actor_type} actor pool 이 초기화되지 않았습니다.")

        if actor_type == "vision":
            actor = actors[self._vision_index % len(actors)]
            self._vision_index += 1
            return actor
        if actor_type == "audio":
            actor = actors[self._audio_index % len(actors)]
            self._audio_index += 1
            return actor

        actor = actors[self._clip_index % len(actors)]
        self._clip_index += 1
        return actor


_analysis_lane_pool: AnalysisLanePool | None = None


def get_analysis_lane_pool() -> AnalysisLanePool:
    global _analysis_lane_pool
    if _analysis_lane_pool is None:
        _analysis_lane_pool = AnalysisLanePool()
        _analysis_lane_pool.warmup()
    return _analysis_lane_pool
