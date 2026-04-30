"""
Vision Pipeline: Analysis Task (Ray Actor)
========================================
PySceneDetect(컷 분석)과 YOLO(객체 점유율 분석) 엔진을 단일 Ray 기반 백그라운드 태스크로 묶습니다.

[비즈니스 요구사항]
- GPU를 점유하는 무거운 시각 분석 작업들을 메인 프로세스나 다른 Worker 모듈과 격리합니다.
- `sourcing_task`가 준비한 로컬 임시 비디오를 분석하고 지표(Metrics) 딕셔너리를 반환합니다.

[Ray 스펙]
- @ray.remote(num_gpus=1): 이 함수가 실행될 때 Ray 클러스터의 논리적/물리적 GPU 1개를 독점 할당받습니다.
- OOM 방지 및 VRAM 스케줄링 충돌을 프레임워크 레벨에서 차단하는 핵심 역할입니다.
"""
import os
import socket
from typing import Any

import ray

from src.engine.vision.object_detector import analyze_objects, analyze_objects_from_frame_bank, preload_yolo_model
from src.engine.vision.scene_analyzer import analyze_scenes_with_trace
from src.utils.settings import settings
from src.utils.runtime_logger import logger


def execute_vision_analysis(job_id: str, video_path: str) -> dict[str, Any]:
    logger.info(f"[{job_id}] 👁️ Vision Analysis Actor 할당 및 실행 시작 (Target: {video_path})")
    
    if not os.path.exists(video_path):
        err_msg = f"비전 분석을 위한 타겟 비디오가 존재하지 않습니다: {video_path}"
        logger.error(f"[{job_id}] {err_msg}")
        raise FileNotFoundError(err_msg)
        
    try:
        scene_detection_result = analyze_scenes_with_trace(
            video_path=video_path,
            threshold=settings.scene_detection_threshold,
            fallback_profile=settings.scene_detection_fallback_profile,
        )
        scenes_data = list(scene_detection_result.get("cuts") or [])
        scene_detection_trace = dict(scene_detection_result.get("trace") or {})
        use_frame_bank_objects = bool(settings.framebank_enabled)
        if use_frame_bank_objects:
            logger.info(
                f"[{job_id}] 👁️ FrameBank 활성화 상태라 video-sampling YOLO 분석은 생략합니다."
            )
            objects_data = {}
        else:
            objects_data = analyze_objects(video_path=video_path, sample_fps=settings.yolo_sample_fps)
        
        vision_metrics = {
            "cuts": scenes_data,
            "total_cuts": len(scenes_data),
            "scene_detection_trace": scene_detection_trace,
            "person_ratio": objects_data.get("person_ratio", 0.0),
            "product_ratio": objects_data.get("product_ratio", 0.0),
            "person_detected_frame_ratio": objects_data.get("person_detected_frame_ratio", 0.0),
            "max_person_ratio": objects_data.get("max_person_ratio", 0.0),
        }
        
        logger.info(f"[{job_id}] 👁️ Vision Analysis 완료 -> 총 {len(scenes_data)} 컷, "
                    f"인물 비중: {vision_metrics['person_ratio']}, 사물 비중: {vision_metrics['product_ratio']}, "
                    f"scene_detection_attempts={scene_detection_trace.get('attempt_count')}, "
                    f"scene_detection_algorithm={scene_detection_trace.get('selected_algorithm')}, "
                    f"video_sampling_yolo={'skip' if use_frame_bank_objects else 'run'}")
                    
        return vision_metrics
        
    except Exception as e:
        logger.error(f"[{job_id}] ❌ Vision Analysis 중 치명적 오류 발생: {str(e)}")
        raise e

@ray.remote(num_gpus=1, max_retries=1)
def run_vision_analysis(job_id: str, video_path: str) -> dict[str, Any]:
    """
    Ray 클러스터의 워커 노드(GPU 할당)에서 독립적으로 실행되는 비전 분석 파이프라인.
    
    :param job_id: 로그 추적용 현재 처리 중인 영상의 고유 식별자
    :param video_path: 분석할 로컬 비디오 파일 경로
    :return: 컷 리스트와 객체 비율이 병합된 비전 지표 Dictionary 반환
             (추후 Audio/NLP 결과와 합쳐져 Skeleton.json 이 됨)
    """
    return execute_vision_analysis(job_id, video_path)


@ray.remote(num_gpus=1, max_restarts=1, max_task_retries=1)
class VisionAnalysisActor:
    def __init__(self, actor_slot: int = 0, preferred_gpu_id: int | None = None):
        self._actor_slot = int(actor_slot or 0)
        self._preferred_gpu_id = preferred_gpu_id
        preload_yolo_model()

    def warmup(self) -> dict[str, Any]:
        return self.describe()

    def analyze(self, job_id: str, video_path: str) -> dict[str, Any]:
        return execute_vision_analysis(job_id, video_path)

    def analyze_objects_from_frame_bank(self, job_id: str, frame_bank: dict[str, Any]) -> dict[str, Any]:
        logger.info(f"[{job_id}] 👁️ Vision Actor에서 FrameBank 기반 객체 분석 시작")
        return analyze_objects_from_frame_bank(
            frame_bank=frame_bank,
            batch_size=max(1, int(settings.yolo_batch_size or 1)),
        )

    def describe(self) -> dict[str, Any]:
        gpu_ids = list(ray.get_runtime_context().get_accelerator_ids().get("GPU", []))
        return {
            "lane_type": "vision",
            "actor_slot": self._actor_slot,
            "preferred_gpu_id": self._preferred_gpu_id,
            "assigned_gpu_ids": gpu_ids,
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES", ""),
            "hostname": socket.gethostname(),
            "pid": os.getpid(),
        }
