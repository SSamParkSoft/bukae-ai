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
from src.utils.runtime_logger import logger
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
    sampled_packets: list[dict[str, Any]] = []
    sampled_count = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break # 영상 끝 도달

            if frame_count % frame_interval == 0:
                sampled_count += 1
                sampled_packets.append(
                    {
                        "frame": frame,
                        "timestamp_sec": round(frame_count / fps, 3),
                        "frame_id": f"video_{frame_count}",
                    }
                )

            frame_count += 1
            
    except Exception as e:
        logger.error(f"[ObjectDetector] 프레임 추론 중 오류 발생: {e}")
        raise e
    finally:
        cap.release()

    if sampled_count == 0:
        logger.warning(f"[ObjectDetector] 샘플링된 프레임이 0개입니다. 아주 짧은 영상이거나 손상된 파일일 수 있습니다.")
        return _empty_metrics(sampled_count=0, inference_source="video_sampling")

    return _analyze_frames(
        model=model,
        frame_packets=sampled_packets,
        total_screen_area=total_screen_area,
        batch_size=max(1, int(settings.yolo_batch_size or 1)),
        inference_source="video_sampling",
        sampled_count=sampled_count,
    )


def analyze_objects_from_frame_bank(
    frame_bank: dict[str, Any],
    *,
    batch_size: int | None = None,
) -> Dict[str, Any]:
    frames_meta = list(frame_bank.get("frames") or [])
    frame_packets: list[dict[str, Any]] = []
    total_screen_area = 0.0

    for frame_meta in frames_meta:
        local_path = str(frame_meta.get("local_path") or "").strip()
        if not local_path or not os.path.exists(local_path):
            continue
        frame = cv2.imread(local_path)
        if frame is None:
            continue
        if total_screen_area <= 0:
            total_screen_area = float(frame.shape[0] * frame.shape[1])
        frame_packets.append(
            {
                "frame": frame,
                "timestamp_sec": round(float(frame_meta.get("timestamp_sec", 0.0) or 0.0), 3),
                "frame_id": str(frame_meta.get("frame_id") or "").strip(),
            }
        )

    if not frame_packets or total_screen_area <= 0:
        logger.warning("[ObjectDetector] FrameBank 기반 객체 분석을 건너뜁니다. 사용 가능한 프레임이 없습니다.")
        return _empty_metrics(sampled_count=0, inference_source="frame_bank")

    model = _get_yolo_model()
    return _analyze_frames(
        model=model,
        frame_packets=frame_packets,
        total_screen_area=total_screen_area,
        batch_size=max(1, int(batch_size or settings.yolo_batch_size or 1)),
        inference_source="frame_bank",
        sampled_count=len(frame_packets),
    )


def _analyze_frames(
    *,
    model: YOLO,
    frame_packets: list[dict[str, Any]],
    total_screen_area: float,
    batch_size: int,
    inference_source: str,
    sampled_count: int,
) -> Dict[str, Any]:
    if not frame_packets or sampled_count <= 0 or total_screen_area <= 0:
        return _empty_metrics(sampled_count=0, inference_source=inference_source)

    total_person_ratio = 0.0
    total_phone_ratio = 0.0
    person_detected_frames = 0
    max_person_ratio = 0.0
    object_timeline: list[dict[str, Any]] = []

    try:
        result_pairs, tracking_status, tracking_fallback_reason = _run_yolo_results(
            model=model,
            frame_packets=frame_packets,
            batch_size=batch_size,
            tracking_enabled=bool(settings.yolo_tracking_enabled),
            tracker=str(settings.yolo_tracker or "bytetrack.yaml"),
        )
        for packet, result in result_pairs:
            frame_analysis = _frame_analysis_from_result(
                result=result,
                total_screen_area=total_screen_area,
            )
            current_person_ratio = frame_analysis["person_ratio"]
            current_phone_ratio = frame_analysis["product_ratio"]
            total_person_ratio += current_person_ratio
            total_phone_ratio += current_phone_ratio
            if current_person_ratio > 0.0:
                person_detected_frames += 1
                max_person_ratio = max(max_person_ratio, current_person_ratio)
            object_timeline.append(
                {
                    "frame_id": str(packet.get("frame_id") or "").strip(),
                    "timestamp_sec": round(float(packet.get("timestamp_sec", 0.0) or 0.0), 3),
                    "person_ratio": round(float(frame_analysis["person_ratio"]), 4),
                    "product_ratio": round(float(frame_analysis["product_ratio"]), 4),
                    "person_present": bool(frame_analysis["person_present"]),
                    "product_present": bool(frame_analysis["product_present"]),
                    "detected_labels": list(frame_analysis["detected_labels"]),
                    "track_ids": list(frame_analysis["track_ids"]),
                }
            )
    except Exception as e:
        logger.error(f"[ObjectDetector] 배치 프레임 추론 중 오류 발생: {e}")
        raise e

    avg_person_ratio = round(total_person_ratio / sampled_count, 4)
    avg_phone_ratio = round(total_phone_ratio / sampled_count, 4)
    person_detected_frame_ratio = round(person_detected_frames / sampled_count, 4)
    max_person_ratio = round(max_person_ratio, 4)

    logger.info(
        "[ObjectDetector] 분석 종료 -> "
        f"source={inference_source}, sampled={sampled_count}, batch={batch_size}, "
        f"Person: {avg_person_ratio}, Product/Phone: {avg_phone_ratio}, "
        f"Person detected frames: {person_detected_frame_ratio}, Max person ratio: {max_person_ratio}, "
        f"tracking={tracking_status}"
    )

    return {
        "person_ratio": avg_person_ratio,
        "product_ratio": avg_phone_ratio,
        "person_detected_frame_ratio": person_detected_frame_ratio,
        "max_person_ratio": max_person_ratio,
        "sampled_count": sampled_count,
        "inference_source": inference_source,
        "tracking_enabled": bool(settings.yolo_tracking_enabled),
        "tracker": str(settings.yolo_tracker or "bytetrack.yaml"),
        "tracking_status": tracking_status,
        "tracking_fallback_reason": tracking_fallback_reason,
        "object_timeline": object_timeline[:180],
    }


def _run_yolo_results(
    *,
    model: YOLO,
    frame_packets: list[dict[str, Any]],
    batch_size: int,
    tracking_enabled: bool,
    tracker: str,
) -> tuple[list[tuple[dict[str, Any], Any]], str, str]:
    if tracking_enabled:
        try:
            tracked_pairs: list[tuple[dict[str, Any], Any]] = []
            for packet in frame_packets:
                results = model.track(
                    source=packet["frame"],
                    verbose=False,
                    persist=True,
                    tracker=tracker,
                )
                result_list = list(results or [])
                if result_list:
                    tracked_pairs.append((packet, result_list[0]))
            if tracked_pairs:
                return tracked_pairs, "tracking", ""
        except Exception as error:
            reason = f"{error.__class__.__name__}: {error}"
            logger.warning(
                "[ObjectDetector] YOLO tracking 실패. predict 경로로 fallback합니다.",
                extra={"tracker": tracker, "fallback_reason": reason},
            )
            predicted_pairs = _run_yolo_predict_batches(
                model=model,
                frame_packets=frame_packets,
                batch_size=batch_size,
            )
            return predicted_pairs, "predict_fallback", reason

    return _run_yolo_predict_batches(
        model=model,
        frame_packets=frame_packets,
        batch_size=batch_size,
    ), "predict", ""


def _run_yolo_predict_batches(
    *,
    model: YOLO,
    frame_packets: list[dict[str, Any]],
    batch_size: int,
) -> list[tuple[dict[str, Any], Any]]:
    pairs: list[tuple[dict[str, Any], Any]] = []
    for batch_start in range(0, len(frame_packets), batch_size):
        batch_packets = frame_packets[batch_start: batch_start + batch_size]
        batch_frames = [packet["frame"] for packet in batch_packets]
        results = model.predict(source=batch_frames, verbose=False)
        pairs.extend(zip(batch_packets, results))
    return pairs


def _frame_analysis_from_result(*, result: Any, total_screen_area: float) -> Dict[str, Any]:
    current_person_area = 0.0
    current_phone_area = 0.0
    detected_labels: list[str] = []
    track_ids: list[int] = []

    boxes = result.boxes
    for box in boxes:
        cls_id = int(box.cls[0].item())
        if cls_id not in (0, 67):
            continue
        track_id = _track_id_from_box(box)
        if track_id is not None and track_id not in track_ids:
            track_ids.append(track_id)
        xyxy = box.xyxy[0].cpu().numpy()
        w_box = xyxy[2] - xyxy[0]
        h_box = xyxy[3] - xyxy[1]
        box_area = w_box * h_box
        if cls_id == 0:
            current_person_area += box_area
            if "person" not in detected_labels:
                detected_labels.append("person")
        elif cls_id == 67:
            current_phone_area += box_area
            if "product" not in detected_labels:
                detected_labels.append("product")

    current_person_ratio = min(1.0, current_person_area / total_screen_area)
    current_phone_ratio = min(1.0, current_phone_area / total_screen_area)
    return {
        "person_ratio": current_person_ratio,
        "product_ratio": current_phone_ratio,
        "person_present": current_person_ratio > 0.0,
        "product_present": current_phone_ratio > 0.0,
        "detected_labels": detected_labels,
        "track_ids": track_ids,
    }


def _track_id_from_box(box: Any) -> int | None:
    raw_id = getattr(box, "id", None)
    if raw_id is None:
        return None
    try:
        if hasattr(raw_id, "item"):
            return int(raw_id.item())
        if isinstance(raw_id, (list, tuple)) and raw_id:
            first = raw_id[0]
            if hasattr(first, "item"):
                return int(first.item())
            return int(first)
        return int(raw_id)
    except (TypeError, ValueError):
        return None


def _empty_metrics(*, sampled_count: int, inference_source: str) -> Dict[str, Any]:
    return {
        "person_ratio": 0.0,
        "product_ratio": 0.0,
        "person_detected_frame_ratio": 0.0,
        "max_person_ratio": 0.0,
        "sampled_count": sampled_count,
        "inference_source": inference_source,
        "tracking_enabled": bool(settings.yolo_tracking_enabled),
        "tracker": str(settings.yolo_tracker or "bytetrack.yaml"),
        "tracking_status": "not_run",
        "tracking_fallback_reason": "",
        "object_timeline": [],
    }
