"""
Vision Pipeline: Analysis Task (Ray Actor)
========================================
PySceneDetect(컷 분석)과 YOLO(객체 점유율 분석) 엔진을 단일 Ray 기반 백그라운드 태스크로 묶습니다.

[비즈니스 요구사항]
- GPU를 점유하는 무거운 시각 분석 작업들을 메인 프로세스(Spring/FastAPI)나 다른 독립 Worker 모듈과 격리하여 비동기 병렬 처리합니다.
- `sourcing_task`를 통해 다운로드 된 로컬 임시 비디오 경로를 넘겨받아 분석을 수행하고 지표(Metrics) 딕셔너리를 반환합니다.

[Ray 스펙]
- @ray.remote(num_gpus=1): 이 함수가 실행될 때 Ray 클러스터의 논리적/물리적 GPU 1개를 독점 할당받습니다.
- OOM 방지 및 VRAM 스케줄링 충돌을 프레임워크 레벨에서 차단하는 핵심 역할입니다.
"""
import os
import ray
from typing import Dict, Any

from src.utils.status_logger import logger
from src.engine.vision.scene_analyzer import analyze_scenes
from src.engine.vision.object_detector import analyze_objects

@ray.remote(num_gpus=1, max_retries=1)
def run_vision_analysis(job_id: str, video_path: str) -> Dict[str, Any]:
    """
    Ray 클러스터의 워커 노드(GPU 할당)에서 독립적으로 실행되는 비전 분석 파이프라인.
    
    :param job_id: 로그 추적용 현재 처리 중인 영상의 고유 식별자
    :param video_path: 분석할 로컬 비디오 파일 경로
    :return: 컷 리스트와 객체 비율이 병합된 비전 지표 Dictionary 반환
             (추후 Audio/NLP 결과와 합쳐져 Skeleton.json 이 됨)
    """
    logger.info(f"[{job_id}] 👁️ Vision Analysis Actor 할당 및 실행 시작 (Target: {video_path})")
    
    if not os.path.exists(video_path):
        err_msg = f"비전 분석을 위한 타겟 비디오가 존재하지 않습니다: {video_path}"
        logger.error(f"[{job_id}] {err_msg}")
        raise FileNotFoundError(err_msg)
        
    try:
        # 1. 컷(Scenes) 타임리스트 도출
        # Threshold 27.0 -> 숏폼 특성에 맞춰 민감도 세팅 
        scenes_data = analyze_scenes(video_path=video_path, threshold=27.0)
        
        # 2. 인물 및 사물 픽셀 점유율 도출 (YOLO)
        # sample_fps=2 -> 초당 2번만 추론하여 숏폼 전체의 "평균" 비중 도출 (성능 타협)
        objects_data = analyze_objects(video_path=video_path, sample_fps=2)
        
        # 3. Vision 지표 레이아웃 병합
        vision_metrics = {
            "cuts": scenes_data,
            "total_cuts": len(scenes_data), # 13대 지표: 전체 컷 수
            "person_ratio": objects_data.get("person_ratio", 0.0),   # 13대 지표: 인물 비중
            "product_ratio": objects_data.get("product_ratio", 0.0)  # 13대 지표: 사물 비중
        }
        
        logger.info(f"[{job_id}] 👁️ Vision Analysis 완료 -> 총 {len(scenes_data)} 컷, "
                    f"인물 비중: {vision_metrics['person_ratio']}, 사물 비중: {vision_metrics['product_ratio']}")
                    
        return vision_metrics
        
    except Exception as e:
        logger.error(f"[{job_id}] ❌ Vision Analysis 중 치명적 오류 발생: {str(e)}")
        # 에러 전파 시 다른 병렬 태스크(Audio/NLP) 수행 상태와 합쳐져 전체 Fail 처리 됨
        raise e
