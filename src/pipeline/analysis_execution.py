import ray

from src.utils.settings import settings
from src.utils.status_logger import logger


def run_analysis_tasks(job_id: str, video_path: str, run_vision_analysis, run_audio_ocr_analysis):
    """
    GPU 자원 구성에 따라 분석 태스크를 병렬 또는 직렬로 실행합니다.
    """
    if settings.analysis_actor_pool_enabled:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool
        pool = get_analysis_lane_pool()
        if settings.analysis_parallel_enabled and len(settings.production_gpu_ids) >= 2:
            return pool.run_parallel_analysis(job_id, video_path)

        logger.info(
            f"[{job_id}] 🐢 단일 GPU/직렬 모드로 actor 기반 분석 태스크를 실행합니다. "
            f"(production_gpus={settings.production_gpu_ids})"
        )
        return pool.run_sequential_analysis(job_id, video_path)

    if settings.analysis_parallel_enabled and len(settings.production_gpu_ids) >= 2:
        vision_future = run_vision_analysis.remote(job_id, video_path)
        audio_ocr_future = run_audio_ocr_analysis.remote(job_id, video_path)
        return ray.get([vision_future, audio_ocr_future])

    logger.info(
        f"[{job_id}] 🐢 단일 GPU/직렬 모드로 분석 태스크를 실행합니다. "
        f"(production_gpus={settings.production_gpu_ids})"
    )
    vision_results = ray.get(run_vision_analysis.remote(job_id, video_path))
    audio_ocr_results = ray.get(run_audio_ocr_analysis.remote(job_id, video_path))
    return vision_results, audio_ocr_results
