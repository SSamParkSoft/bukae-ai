"""
Vision Engine: Object Detector (YOLO)
=====================================
Ultralytics YOLOv8 모델을 활용해 영상의 매 초(sec)마다 주요 프레임을 샘플링하고,
인물(얼굴/몸) 및 사물(스마트폰 등 제품 대용량 클래스)의 바운딩 박스를 검출합니다.

[비즈니스 요구사항]
- 숏폼 벤치마크 핵심 지표: "화면 내 인물/제품이 차지하는 시각적 픽셀 비중(비율)은 몇 %인가?"
- 전체 영상을 모두 추론하면 OOM(Out of Memory) 또는 막대한 GPU 병목이 뒤따르므로, 초당 n 프레임(FPS down-sampling) 단위로 추론합니다.

[기술 스펙]
- Model: 'yolov8n.pt' (성능과 속도의 타협점인 Nano 모델 기본값, VRAM 부족 시 유리, 필요 시 'yolov8s.pt' 등으로 변경 가능)
- Inference Device: torch.cuda.is_available()에 따라 자동 할당
"""
import os
import cv2
import torch
import numpy as np
from typing import Dict, Any

from ultralytics import YOLO
from src.utils.status_logger import logger
from src.utils.settings import settings

# 싱글톤 형태로 로딩하여 메모리 누수 방지 및 콜드 스타트 오버헤드 완화
_yolo_model = None

def _get_yolo_model() -> YOLO:
    """YOLO 모델 지연 렌더링(Lazy Loading). 워커 메모리를 최대한 아끼기 위함."""
    global _yolo_model
    if _yolo_model is None:
        logger.info(f"[ObjectDetector] {settings.yolo_model_name} 가중치 메모리 적재 중...")
        # 'yolov8n.pt' 가중치는 첫 실행 시 울트라리틱스 서버에서 다운로드되어 자동 캐시됩니다.
        _yolo_model = YOLO(settings.yolo_model_name)
    return _yolo_model


def preload_yolo_model() -> None:
    _get_yolo_model()

def analyze_objects(video_path: str, sample_fps: int = 2) -> Dict[str, float]:
    """
    비디오에서 초당 `sample_fps`만큼 프레임을 추출해 YOLO로 객체를 검출하고,
    '사람' 및 '스마트폰(제품 대용)'이 화면 내에서 차지한 평균 면적의 비율(0.0 ~ 1.0)을 반환합니다.
    
    :param video_path: 분석 대상 원본 비디오 경로
    :param sample_fps: 샘플링할 초당 프레임 수 (기본 2 FPS). 무거운 영상의 경우 1 FPS로 타협 가능.
    :return: 검출된 각 주요 클래스별 평균 화면 점유율. (ex. {"person_ratio": 0.35, "cell_phone_ratio": 0.05})
    """
    if not os.path.exists(video_path):
        logger.error(f"[ObjectDetector] 대상 파일을 찾을 수 없습니다: {video_path}")
        raise FileNotFoundError(f"비디오 파일 유실됨: {video_path}")

    model = _get_yolo_model()
    
    # OpenCV를 통한 비디오 스트림 캡처
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"[ObjectDetector] OpenCV 비디오 스트림을 열 수 없습니다: {video_path}")

    # 영상 메타데이터 파싱
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        fps = 30.0 # Default fallback
    
    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    total_screen_area = width * height
    
    # 샘플링 프레임 간격 산출 (ex. 원본 30fps 영상에서 sample_fps 2로 설정 시 15프레임마다 추론)
    frame_interval = int(round(fps / sample_fps))
    if frame_interval < 1:
        frame_interval = 1

    logger.info(f"[ObjectDetector] 분석 시작 -> 해상도: {int(width)}x{int(height)}, "
                f"간격: 매 {frame_interval} 프레임마다 추출 (타겟 {sample_fps} FPS)")

    frame_count = 0
    sampled_count = 0
    
    # 누적 점유율 합계 유지 변수
    total_person_ratio = 0.0
    total_phone_ratio = 0.0
    person_detected_frames = 0
    max_person_ratio = 0.0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break # 영상 끝 도달

            if frame_count % frame_interval == 0:
                sampled_count += 1
                
                # YOLOv8 추론 실시 (device 자동 할당됨)
                # verbose=False로 설정하여 콘솔 출력을 억제(성능 확보 및 로그 공해 방지)
                results = model(frame, verbose=False)
                
                # 현재 프레임에서의 클래스별 픽셀 면적 합산
                current_person_area = 0.0
                current_phone_area = 0.0
                
                # YOLO 결과 파싱
                for r in results:
                    boxes = r.boxes
                    for box in boxes:
                        # box.cls는 Tensor, int()로 캐스팅 필요
                        cls_id = int(box.cls[0].item())
                        
                        # YOLO COCO 데이터셋 기본 인덱스
                        # 0: person, 67: cell phone
                        if cls_id in (0, 67):
                            # bouding box 좌표: [x1, y1, x2, y2]
                            xyxy = box.xyxy[0].cpu().numpy()
                            w_box = xyxy[2] - xyxy[0]
                            h_box = xyxy[3] - xyxy[1]
                            box_area = w_box * h_box
                            
                            if cls_id == 0:
                                current_person_area += box_area
                            elif cls_id == 67:
                                current_phone_area += box_area
                                
                # 화면 전체 면적 대비 현재 프레임의 점유 비율(%) 누적 (0.0 ~ 1.0)
                # 바운딩 박스가 겹칠 경우 전체 면적을 초과(>1.0)할 수 있으므로 min(1.0, value)로 보정
                current_person_ratio = min(1.0, current_person_area / total_screen_area)
                current_phone_ratio = min(1.0, current_phone_area / total_screen_area)

                total_person_ratio += current_person_ratio
                total_phone_ratio += min(1.0, current_phone_area / total_screen_area)
                if current_person_ratio > 0.0:
                    person_detected_frames += 1
                    max_person_ratio = max(max_person_ratio, current_person_ratio)

            frame_count += 1
            
    except Exception as e:
        logger.error(f"[ObjectDetector] 프레임 추론 중 오류 발생: {e}")
        raise e
    finally:
        cap.release()

    if sampled_count == 0:
        logger.warning(f"[ObjectDetector] 샘플링된 프레임이 0개입니다. 아주 짧은 영상이거나 손상된 파일일 수 있습니다.")
        return {
            "person_ratio": 0.0,
            "product_ratio": 0.0,
            "person_detected_frame_ratio": 0.0,
            "max_person_ratio": 0.0,
        }

    # 평균 도출 (전체 합계 / 추출된 프레임 수)
    avg_person_ratio = round(total_person_ratio / sampled_count, 4)
    avg_phone_ratio = round(total_phone_ratio / sampled_count, 4)
    person_detected_frame_ratio = round(person_detected_frames / sampled_count, 4)
    max_person_ratio = round(max_person_ratio, 4)
    
    logger.info(
        "[ObjectDetector] 분석 종료 -> "
        f"도출된 평균 백분율(Person: {avg_person_ratio}, Product/Phone: {avg_phone_ratio}), "
        f"Person detected frames: {person_detected_frame_ratio}, Max person ratio: {max_person_ratio}"
    )

    return {
        "person_ratio": avg_person_ratio,
        "product_ratio": avg_phone_ratio,
        "person_detected_frame_ratio": person_detected_frame_ratio,
        "max_person_ratio": max_person_ratio,
    }
