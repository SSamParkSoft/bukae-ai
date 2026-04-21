import ray

from src.utils.settings import settings
from src.utils.runtime_logger import logger


def run_analysis_tasks(job_id: str, video_path: str, run_vision_analysis, run_audio_ocr_analysis):
    """
    GPU 자원 구성에 따라 분석 태스크를 병렬 또는 직렬로 실행합니다.
    """
    if settings.analysis_actor_pool_enabled:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool
        try:
            pool = get_analysis_lane_pool()
            if pool.can_run_analysis():
                if settings.analysis_parallel_enabled and settings.analysis_schedulable_gpu_count >= 2:
                    return pool.run_parallel_analysis(job_id, video_path)

                logger.info(
                    f"[{job_id}] 🐢 단일 GPU/직렬 모드로 actor 기반 분석 태스크를 실행합니다. "
                    f"(visible={settings.worker_visible_gpu_ids}, reserve={settings.effective_analysis_gpu_reserve_count}, "
                    f"schedulable={settings.analysis_schedulable_gpu_count})"
                )
                return pool.run_sequential_analysis(job_id, video_path)

            logger.warning(
                f"[{job_id}] actor lane pool degraded -> 기본 Ray task 경로로 fallback 합니다. "
                f"(status={pool.status_snapshot()})"
            )
        except Exception as exc:
            logger.warning(
                f"[{job_id}] actor lane pool 초기화 실패 -> 기본 Ray task 경로로 fallback 합니다. "
                f"(error={exc})"
            )

    if settings.analysis_parallel_enabled and settings.analysis_schedulable_gpu_count >= 2:
        vision_future = run_vision_analysis.remote(job_id, video_path)
        audio_ocr_future = run_audio_ocr_analysis.remote(job_id, video_path)
        return ray.get([vision_future, audio_ocr_future])

    logger.info(
        f"[{job_id}] 🐢 단일 GPU/직렬 모드로 분석 태스크를 실행합니다. "
        f"(visible={settings.worker_visible_gpu_ids}, reserve={settings.effective_analysis_gpu_reserve_count}, "
        f"schedulable={settings.analysis_schedulable_gpu_count})"
    )
    vision_results = ray.get(run_vision_analysis.remote(job_id, video_path))
    audio_ocr_results = ray.get(run_audio_ocr_analysis.remote(job_id, video_path))
    return vision_results, audio_ocr_results
