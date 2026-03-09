import ray

from src.utils.status_logger import logger
from src.engine.vision.gemini_vision_analyzer import classify_video_with_clip, preload_clip_model


def execute_clip_classification(job_id: str, video_path: str, max_frames: int):
    logger.info(f"[{job_id}] 🧩 CLIP 분류 시작")
    result = classify_video_with_clip(video_path, max_frames=max_frames)
    logger.info(
        f"[{job_id}] 🧩 CLIP 분류 완료 -> {result.get('clip_category', '미분류')} "
        f"({result.get('clip_confidence', 0.0):.2f})"
    )
    return result


@ray.remote(num_gpus=1, max_retries=1)
def run_clip_classification(job_id: str, video_path: str, max_frames: int):
    return execute_clip_classification(job_id, video_path, max_frames)


@ray.remote(num_gpus=1, max_restarts=1, max_task_retries=1)
class ClipClassificationActor:
    def __init__(self):
        preload_clip_model()

    def warmup(self) -> bool:
        return True

    def classify(self, job_id: str, video_path: str, max_frames: int):
        return execute_clip_classification(job_id, video_path, max_frames)
