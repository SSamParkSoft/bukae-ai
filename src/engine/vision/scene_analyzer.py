"""
Vision Engine: Scene Analyzer
=============================
PySceneDetect 라이브러리를 활용하여 원본 영상의 컷(Shot) 전환 지점을 추출하는 모듈입니다.

[비즈니스 요구사항]
- 숏폼 영상(빠른 컷 전환이 특징)에서 화면 전환(Cut) 리듬을 수치화하기 위함.
- 초당 컷 수, 영상의 전체 대비 컷 밀도 등의 13대 지표 중 '시각적 역동성'을 벤치마크하는데 사용됩니다.

[기술 스펙]
- 알고리즘: ContentDetector (화소의 명도/색상 차이를 기반으로 샷 전환 감지)
- 임계값(Threshold): 숏폼 특성상 약간 민감한 27.0 (기본값 30.0) 사용 권장
"""
import os
import logging
from typing import List, Dict, Any

# HACK: pyscenedetect는 기본적으로 cv2 처리를 내장하고 있습니다.
from scenedetect import detect, ContentDetector

from src.utils.status_logger import logger

def analyze_scenes(video_path: str, threshold: float = 27.0) -> List[Dict[str, Any]]:
    """
    주어진 비디오 파일에서 컷 전환 지점(Cut List)을 추출합니다.
    
    :param video_path: 분석할 원본 비디오의 로컬 절대 경로 (ex. .mp4)
    :param threshold: 컷 감지 민감도. 낮을수록 미세한 화면 전환도 컷으로 인식합니다. (기본 27.0)
    :return: 컷 단위의 딕셔너리 리스트.
             [{'cut_index': 1, 'start_time_sec': 0.0, 'end_time_sec': 1.5, 'duration_sec': 1.5}, ...]
    :raises FileNotFoundError: 비디오 파일이 시스템에 존재하지 않을 경우
    """
    if not os.path.exists(video_path):
        logger.error(f"[SceneAnalyzer] 대상 파일을 찾을 수 없습니다: {video_path}")
        raise FileNotFoundError(f"비디오 파일 유실됨: {video_path}")
        
    logger.info(f"[SceneAnalyzer] 컷 전환(Scene Detection) 분석 시작 (Threshold: {threshold}) -> {video_path}")
    
    try:
        # detect 함수는 (start_time, end_time) 튜플의 리스트를 반환합니다. (기본적으로 FrameTimecode 객체)
        scene_list = detect(video_path, ContentDetector(threshold=threshold))
        
        result: List[Dict[str, Any]] = []
        for i, scene in enumerate(scene_list):
            start_tc, end_tc = scene[0], scene[1]
            
            # get_seconds() 메서드를 통해 초 단위 부동소수점 시간 도출
            start_sec = start_tc.get_seconds()
            end_sec = end_tc.get_seconds()
            
            result.append({
                "cut_index": i + 1,
                "start_time_sec": round(start_sec, 3),
                "end_time_sec": round(end_sec, 3),
                "duration_sec": round(end_sec - start_sec, 3)
            })
            
        logger.info(f"[SceneAnalyzer] 총 {len(result)}개의 컷 분할 검출 완료.")
        return result
        
    except Exception as e:
        logger.error(f"[SceneAnalyzer] PySceneDetect 실행 중 런타임 에러 발생: {e}")
        # 상위 Ray Actor로 예외를 전파하여 에이전트 상태를 실패(FAILED) 핸들링 하도록 유도
        raise e
