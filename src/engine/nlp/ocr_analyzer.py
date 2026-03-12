"""
NLP Engine: OCR Analyzer (EasyOCR)
==================================
화면 상의 텍스트(자막, 제목 등)를 읽고, 화면 내의 어느 위치(Top/Mid/Bottom)에 
주로 분포하는지(Layout Ratio)를 추출합니다.

[비즈니스 요구사항]
- 숏폼 템플릿의 생명은 자막의 위치. 틱톡/릴스의 UI(좋아요, 캡션 등)를 침범하지 않는지?
- 13대 지표: "자막이 상단(Top), 중단(Mid), 하단(Bottom)에 각각 몇 %씩 모여 있는가?"

[기술 스펙]
- Model: JaidedAI EasyOCR (korean, english 지원 모델)
- 영상 전체를 모두 프레임 추론하면 비용이 과다하므로, 영상 전체 길이를 감안해
  "초당 n장" 또는 특정 간격의 프레임만 샘플링하여 텍스트 Bbox 추출.
"""
import os
import cv2
import time
import re
from typing import Dict, Any, List

import easyocr
from src.utils.status_logger import logger

# 싱글톤 모델 캐싱 관리: OCR 리더 GPU 메모리 홀드 (콜드 스타트 방지)
_ocr_reader = None

def _get_ocr_reader() -> easyocr.Reader:
    global _ocr_reader
    if _ocr_reader is None:
        logger.info("[OCRAnalyzer] EasyOCR 한/영 판독기 모델 로딩 중... (GPU=True)")
        # 최초 실행 시 모델 가중치가 다운로드됨.
        _ocr_reader = easyocr.Reader(['ko', 'en'], gpu=True)
    return _ocr_reader


def _normalize_detected_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text).strip()
    return normalized

def analyze_text_layout(video_path: str, sample_fps: float = 1.0) -> Dict[str, Any]:
    """
    영상 프레임을 주기적(sample_fps)으로 추출하여 나타나는 모든 자막의 Y축 Center를 구하고 
    상/중/하 분포 비율을 백분율(0.0~1.0)로 계산합니다.
    
    :param video_path: .mp4 동영상 로컬 절대 경로
    :param sample_fps: 텍스트 추출 프레임 주기 (기본값 초당 1장의 프레임만 검사하여 속도 보장)
    :return: 13대 지표에 합병될 Top/Mid/Bottom Text Layout 비율 딕셔너리
    """
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"[OCRAnalyzer] 레이아웃 분석 대상 비디오를 찾을 수 없습니다: {video_path}")

    reader = _get_ocr_reader()
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"[OCRAnalyzer] OpenCV 비디오 스트림 오류: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        fps = 30.0
        
    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    if height <= 0:
        cap.release()
        raise ValueError("[OCRAnalyzer] 영상의 높이(Height) 해상도를 파악할 수 없습니다.")
        
    # Y축 3분할 경계값 정의 (예: 1080p -> Top 360px, Mid 720px, Bottom 1080px)
    one_third_y = height / 3.0
    two_thirds_y = height * (2.0 / 3.0)
    
    frame_interval = int(round(fps / sample_fps))
    if frame_interval < 1:
         frame_interval = 1

    logger.info(f"[OCRAnalyzer] 자막 레이아웃 분석 시작 -> 간격: 매 {frame_interval} 프레임 (타겟 {sample_fps}FPS)")
    start_time = time.time()
    
    frame_count = 0
    sampled_count = 0
    
    # 영역별 나타난 문자 바운딩 박스 개수 누적
    top_hit, mid_hit, bottom_hit = 0, 0, 0
    detected_texts: List[str] = []
    text_events: List[Dict[str, Any]] = []
    seen_texts = set()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
                
            if frame_count % frame_interval == 0:
                sampled_count += 1
                # OpenCV 프레임(ndarray)를 직접 파라미터로 삽입
                # detail=1 -> 바운딩 박스(bbox), 텍스트(text), 확신도(confidence) 튜플 리스트 반환
                results = reader.readtext(frame, detail=1)
                
                timestamp_sec = round(frame_count / fps, 3)

                for res in results:
                    bbox, text, conf = res
                    # bbox: [[왼상x, 왼상y], [우상x, 우상y], [우하x, 우하y], [왼하x, 왼하y]]
                    # 텍스트가 극단적으로 작거나 신뢰도가 너무 낮으면 노이즈로 간주하고 무시 (confidence threshold)
                    if conf < 0.4:
                        continue

                    normalized_text = _normalize_detected_text(text)
                    if normalized_text and normalized_text not in seen_texts:
                        seen_texts.add(normalized_text)
                        detected_texts.append(normalized_text)
                        
                    # 바운딩 박스의 Y축 중앙점(Center Y) 도출
                    top_left_y = bbox[0][1]
                    bottom_right_y = bbox[2][1]
                    center_y = (top_left_y + bottom_right_y) / 2.0
                    
                    # 3분할 판정 및 히트 카운트
                    if center_y < one_third_y:
                        top_hit += 1
                        zone = "top"
                    elif center_y < two_thirds_y:
                        mid_hit += 1
                        zone = "mid"
                    else:
                        bottom_hit += 1
                        zone = "bottom"

                    if normalized_text:
                        text_events.append({
                            "time_sec": timestamp_sec,
                            "text": normalized_text,
                            "zone": zone,
                        })
                        
            frame_count += 1
            
    except Exception as e:
        logger.error(f"[OCRAnalyzer] 프레임 OCR 추론 중 오류 발생: {e}")
        raise e
    finally:
        cap.release()
        
    total_hits = top_hit + mid_hit + bottom_hit
    
    # 13대 지표 포맷팅 (0바이트 영상이거나 자막이 아예 없는 영상에 대한 안전 반환)
    if total_hits == 0:
        logger.warning("[OCRAnalyzer] 추출된 임계치 이상의 자막/텍스트가 화면에 존재하지 않습니다.")
        return {
            "top_text_ratio": 0.0,
            "mid_text_ratio": 0.0,
            "bottom_text_ratio": 0.0,
            "total_detected_texts": 0,
            "detected_texts": [],
            "unique_detected_text_count": 0,
            "text_events": [],
        }
        
    top_ratio = round(top_hit / total_hits, 4)
    mid_ratio = round(mid_hit / total_hits, 4)
    bottom_ratio = round(bottom_hit / total_hits, 4)
    
    elapsed = time.time() - start_time
    logger.info(f"[OCRAnalyzer] 레이아웃 분석 완료 (소요: {elapsed:.2f}초) -> "
                f"총검출 {total_hits}회, Top:{top_ratio}, Mid:{mid_ratio}, Bottom:{bottom_ratio}")

    return {
        "top_text_ratio": top_ratio,
        "mid_text_ratio": mid_ratio,
        "bottom_text_ratio": bottom_ratio,
        "total_detected_texts": total_hits,
        "detected_texts": detected_texts[:30],
        "unique_detected_text_count": len(detected_texts),
        "text_events": text_events[:120],
    }
