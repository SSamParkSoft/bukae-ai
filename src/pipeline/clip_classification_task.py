import os
import socket

import ray

from src.utils.runtime_logger import logger
from src.engine.vision.gemini_vision_analyzer import (
    classify_frame_bank_with_clip,
    classify_video_with_clip,
    preload_clip_model,
)


def execute_clip_classification(job_id: str, video_path: str, max_frames: int):
    logger.info(f"[{job_id}] 🧩 CLIP 분류 시작")
    result = classify_video_with_clip(video_path, max_frames=max_frames)
    logger.info(
        f"[{job_id}] 🧩 CLIP 분류 완료 -> {result.get('clip_category', '미분류')} "
        f"({result.get('clip_confidence', 0.0):.2f})"
    )
    return result


def execute_clip_classification_from_frame_bank(job_id: str, frame_bank: dict, max_frames: int):
    logger.info(f"[{job_id}] 🧩 CLIP FrameBank 분류 시작")
    result = classify_frame_bank_with_clip(frame_bank, max_frames=max_frames)
    logger.info(
        f"[{job_id}] 🧩 CLIP FrameBank 분류 완료 -> {result.get('clip_category', '미분류')} "
        f"({result.get('clip_confidence', 0.0):.2f})"
    )
    return result


@ray.remote(num_gpus=1, max_retries=1)
def run_clip_classification(job_id: str, video_path: str, max_frames: int):
    return execute_clip_classification(job_id, video_path, max_frames)


@ray.remote(num_gpus=1, max_restarts=1, max_task_retries=1)
class ClipClassificationActor:
    def __init__(self, actor_slot: int = 0, preferred_gpu_id: int | None = None):
        self._actor_slot = int(actor_slot or 0)
        self._preferred_gpu_id = preferred_gpu_id
        preload_clip_model()

    def warmup(self) -> dict:
        return self.describe()

    def classify(self, job_id: str, video_path: str, max_frames: int):
        return execute_clip_classification(job_id, video_path, max_frames)

    def classify_from_frame_bank(self, job_id: str, frame_bank: dict, max_frames: int):
        return execute_clip_classification_from_frame_bank(job_id, frame_bank, max_frames)

    def describe(self) -> dict:
        gpu_ids = list(ray.get_runtime_context().get_accelerator_ids().get("GPU", []))
        return {
            "lane_type": "clip",
            "actor_slot": self._actor_slot,
            "preferred_gpu_id": self._preferred_gpu_id,
            "assigned_gpu_ids": gpu_ids,
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES", ""),
            "hostname": socket.gethostname(),
            "pid": os.getpid(),
        }
