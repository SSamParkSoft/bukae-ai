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

from src.utils.settings import settings
from src.utils.runtime_logger import logger

# 싱글톤 모델 캐싱 관리: OCR 리더 GPU 메모리 홀드 (콜드 스타트 방지)
_easyocr_reader = None
_paddleocr_reader = None


def _normalize_ocr_engine(raw_engine: str | None) -> str:
    normalized = str(raw_engine or "easyocr").strip().lower().replace("-", "").replace("_", "")
    if normalized in {"paddle", "paddleocr"}:
        return "paddleocr"
    return "easyocr"


def _get_easyocr_reader() -> Any:
    global _easyocr_reader
    if _easyocr_reader is None:
        import easyocr

        logger.info("[OCRAnalyzer] EasyOCR 한/영 판독기 모델 로딩 중... (GPU=True)")
        # 최초 실행 시 모델 가중치가 다운로드됨.
        _easyocr_reader = easyocr.Reader(["ko", "en"], gpu=True)
    return _easyocr_reader


def _get_paddleocr_reader() -> Any:
    global _paddleocr_reader
    if _paddleocr_reader is not None:
        return _paddleocr_reader

    from paddleocr import PaddleOCR

    logger.info("[OCRAnalyzer] PaddleOCR 한글 판독기 모델 로딩 중... (GPU=True)")
    constructor_candidates = [
        {"use_angle_cls": True, "lang": "korean", "use_gpu": True, "show_log": False},
        {"use_textline_orientation": True, "lang": "korean"},
        {"lang": "korean"},
    ]
    last_error: Exception | None = None
    for kwargs in constructor_candidates:
        try:
            _paddleocr_reader = PaddleOCR(**kwargs)
            return _paddleocr_reader
        except Exception as error:
            last_error = error
    if last_error is not None:
        raise last_error
    raise RuntimeError("PaddleOCR 초기화에 실패했습니다.")


def _select_ocr_reader(requested_engine: str | None = None) -> tuple[Any, str, str]:
    requested = _normalize_ocr_engine(requested_engine or settings.ocr_engine)
    if requested == "paddleocr":
        try:
            return _get_paddleocr_reader(), "paddleocr", ""
        except Exception as error:
            reason = f"{error.__class__.__name__}: {error}"
            logger.warning(
                "[OCRAnalyzer] PaddleOCR 사용 불가. EasyOCR로 fallback합니다.",
                extra={"fallback_reason": reason},
            )
            return _get_easyocr_reader(), "easyocr", reason
    return _get_easyocr_reader(), "easyocr", ""


def preload_ocr_reader() -> None:
    _select_ocr_reader(settings.ocr_engine)


def _normalize_detected_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text).strip()
    return normalized


def _measure_text_bbox(bbox: Any, *, frame_width: float, frame_height: float) -> Dict[str, float]:
    if frame_width <= 0 or frame_height <= 0:
        return {"area_ratio": 0.0, "height_ratio": 0.0, "width_ratio": 0.0}

    try:
        points = [(float(point[0]), float(point[1])) for point in bbox or []]
    except (TypeError, ValueError, IndexError):
        return {"area_ratio": 0.0, "height_ratio": 0.0, "width_ratio": 0.0}

    if not points:
        return {"area_ratio": 0.0, "height_ratio": 0.0, "width_ratio": 0.0}

    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    box_width = max(0.0, min(max(xs), frame_width) - max(min(xs), 0.0))
    box_height = max(0.0, min(max(ys), frame_height) - max(min(ys), 0.0))
    return {
        "area_ratio": round(min(1.0, (box_width * box_height) / max(frame_width * frame_height, 1.0)), 5),
        "height_ratio": round(min(1.0, box_height / max(frame_height, 1.0)), 5),
        "width_ratio": round(min(1.0, box_width / max(frame_width, 1.0)), 5),
    }


def _extract_number_tokens(text: str) -> List[str]:
    tokens = re.findall(r"\d+(?:[.,]\d+)?\s*(?:%|초|분|시간|원|만원|개|회|배|명|살|세|년|개월|일)?", text or "")
    normalized: List[str] = []
    for token in tokens:
        compact = re.sub(r"\s+", "", token).strip()
        if compact and compact not in normalized:
            normalized.append(compact)
    return normalized[:8]


def _read_ocr_results(*, reader: Any, frame: Any, ocr_engine: str) -> list[tuple[Any, str, float]]:
    if ocr_engine == "paddleocr":
        raw_results = reader.ocr(frame, cls=True)
        return _normalize_paddleocr_results(raw_results)
    return [
        (bbox, text, float(conf))
        for bbox, text, conf in reader.readtext(frame, detail=1)
    ]


def _normalize_paddleocr_results(raw_results: Any) -> list[tuple[Any, str, float]]:
    normalized: list[tuple[Any, str, float]] = []

    def visit(item: Any) -> None:
        if not item:
            return
        if _looks_like_paddleocr_result(item):
            bbox = item[0]
            text = str(item[1][0] or "").strip()
            confidence = float(item[1][1] or 0.0)
            normalized.append((bbox, text, confidence))
            return
        if isinstance(item, (list, tuple)):
            for child in item:
                visit(child)

    visit(raw_results)
    return normalized


def _looks_like_paddleocr_result(item: Any) -> bool:
    if not isinstance(item, (list, tuple)) or len(item) < 2:
        return False
    return _looks_like_bbox(item[0]) and _looks_like_text_score(item[1])


def _looks_like_bbox(value: Any) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) < 4:
        return False
    for point in value[:4]:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return False
        try:
            float(point[0])
            float(point[1])
        except (TypeError, ValueError):
            return False
    return True


def _looks_like_text_score(value: Any) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return False
    if not isinstance(value[0], str):
        return False
    try:
        float(value[1])
    except (TypeError, ValueError):
        return False
    return True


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

    requested_ocr_engine = _normalize_ocr_engine(settings.ocr_engine)
    reader, ocr_engine, fallback_reason = _select_ocr_reader(requested_ocr_engine)

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"[OCRAnalyzer] OpenCV 비디오 스트림 오류: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    if not fps or fps <= 0:
        fps = 30.0

    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    if height <= 0 or width <= 0:
        cap.release()
        raise ValueError("[OCRAnalyzer] 영상의 해상도를 파악할 수 없습니다.")

    frame_interval = int(round(fps / sample_fps))
    if frame_interval < 1:
        frame_interval = 1

    logger.info(f"[OCRAnalyzer] 자막 레이아웃 분석 시작 -> 간격: 매 {frame_interval} 프레임 (타겟 {sample_fps}FPS)")
    start_time = time.time()
    frame_count = 0
    sampled_frames: List[Dict[str, Any]] = []

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_count % frame_interval == 0:
                sampled_frames.append(
                    {
                        "timestamp_sec": round(frame_count / fps, 3),
                        "frame": frame,
                        "sampling_reasons": ["video_sampling"],
                    }
                )

            frame_count += 1

    except Exception as e:
        logger.error(f"[OCRAnalyzer] 프레임 OCR 추론 준비 중 오류 발생: {e}")
        raise e
    finally:
        cap.release()

    duration_sec = frame_count / fps if frame_count > 0 else 0.0
    result = _analyze_sampled_frames(
        reader=reader,
        sampled_frames=sampled_frames,
        height=float(height),
        width=float(width),
        inference_source="video_sampling",
        duration_sec=duration_sec,
        ocr_engine=ocr_engine,
        requested_ocr_engine=requested_ocr_engine,
        ocr_engine_fallback_reason=fallback_reason,
    )
    elapsed = time.time() - start_time
    logger.info(
        f"[OCRAnalyzer] 레이아웃 분석 완료 (소요: {elapsed:.2f}초) -> "
        f"총검출 {result['total_detected_texts']}회, "
        f"Top:{result['top_text_ratio']}, Mid:{result['mid_text_ratio']}, Bottom:{result['bottom_text_ratio']}"
    )
    return result


def analyze_text_layout_from_frame_bank(frame_bank: dict[str, Any]) -> Dict[str, Any]:
    requested_ocr_engine = _normalize_ocr_engine(settings.ocr_engine)
    reader, ocr_engine, fallback_reason = _select_ocr_reader(requested_ocr_engine)
    sampled_frames: List[Dict[str, Any]] = []
    height = 0.0
    width = 0.0

    for frame_meta in list(frame_bank.get("frames") or []):
        local_path = str(frame_meta.get("local_path") or "").strip()
        if not local_path or not os.path.exists(local_path):
            continue
        frame = cv2.imread(local_path)
        if frame is None:
            continue
        height = height or float(frame.shape[0])
        width = width or float(frame.shape[1])
        sampled_frames.append(
            {
                "timestamp_sec": float(frame_meta.get("timestamp_sec", 0.0) or 0.0),
                "frame": frame,
                "sampling_reasons": list(frame_meta.get("sampling_reasons") or []),
            }
        )

    if not sampled_frames or height <= 0 or width <= 0:
        logger.warning("[OCRAnalyzer] FrameBank 기반 OCR을 건너뜁니다. 사용 가능한 프레임이 없습니다.")
        return _empty_ocr_metrics(
            inference_source="frame_bank",
            sampled_count=0,
            ocr_engine=ocr_engine,
            requested_ocr_engine=requested_ocr_engine,
            ocr_engine_fallback_reason=fallback_reason,
        )

    return _analyze_sampled_frames(
        reader=reader,
        sampled_frames=sampled_frames,
        height=height,
        width=width,
        inference_source="frame_bank",
        duration_sec=float(frame_bank.get("duration_sec", 0.0) or 0.0),
        ocr_engine=ocr_engine,
        requested_ocr_engine=requested_ocr_engine,
        ocr_engine_fallback_reason=fallback_reason,
    )


def _analyze_sampled_frames(
    *,
    reader: Any,
    sampled_frames: List[Dict[str, Any]],
    height: float,
    width: float,
    inference_source: str,
    duration_sec: float,
    ocr_engine: str,
    requested_ocr_engine: str,
    ocr_engine_fallback_reason: str,
) -> Dict[str, Any]:
    if height <= 0 or width <= 0 or not sampled_frames:
        return _empty_ocr_metrics(
            inference_source=inference_source,
            sampled_count=0,
            ocr_engine=ocr_engine,
            requested_ocr_engine=requested_ocr_engine,
            ocr_engine_fallback_reason=ocr_engine_fallback_reason,
        )

    one_third_y = height / 3.0
    two_thirds_y = height * (2.0 / 3.0)

    top_hit, mid_hit, bottom_hit = 0, 0, 0
    detected_texts: List[str] = []
    seen_texts = set()
    raw_text_hits: List[Dict[str, Any]] = []

    try:
        for sampled_frame in sampled_frames:
            timestamp_sec = float(sampled_frame.get("timestamp_sec", 0.0) or 0.0)
            frame = sampled_frame.get("frame")
            sampling_reasons = list(sampled_frame.get("sampling_reasons") or [])
            if frame is None:
                continue
            results = _read_ocr_results(reader=reader, frame=frame, ocr_engine=ocr_engine)

            for bbox, text, conf in results:
                if conf < 0.4:
                    continue

                normalized_text = _normalize_detected_text(text)
                if normalized_text and normalized_text not in seen_texts:
                    seen_texts.add(normalized_text)
                    detected_texts.append(normalized_text)

                top_left_y = bbox[0][1]
                bottom_right_y = bbox[2][1]
                center_y = (top_left_y + bottom_right_y) / 2.0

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
                    bbox_metrics = _measure_text_bbox(bbox, frame_width=width, frame_height=height)
                    number_tokens = _extract_number_tokens(normalized_text)
                    raw_text_hits.append(
                        {
                            "time_sec": round(timestamp_sec, 3),
                            "text": normalized_text,
                            "zone": zone,
                            "confidence": round(float(conf), 4),
                            "area_ratio": bbox_metrics["area_ratio"],
                            "text_height_ratio": bbox_metrics["height_ratio"],
                            "has_number": bool(number_tokens),
                            "number_tokens": number_tokens,
                            "large_text": bool(
                                bbox_metrics["area_ratio"] >= 0.08
                                or bbox_metrics["height_ratio"] >= 0.075
                            ),
                            "sampling_reasons": sampling_reasons,
                            "emphasis": _classify_text_emphasis(
                                timestamp_sec=timestamp_sec,
                                duration_sec=duration_sec,
                                sampling_reasons=sampling_reasons,
                            ),
                        }
                    )

    except Exception as e:
        logger.error(f"[OCRAnalyzer] 프레임 OCR 추론 중 오류 발생: {e}")
        raise e

    total_hits = top_hit + mid_hit + bottom_hit
    if total_hits == 0:
        logger.warning("[OCRAnalyzer] 추출된 임계치 이상의 자막/텍스트가 화면에 존재하지 않습니다.")
        return _empty_ocr_metrics(
            inference_source=inference_source,
            sampled_count=len(sampled_frames),
            ocr_engine=ocr_engine,
            requested_ocr_engine=requested_ocr_engine,
            ocr_engine_fallback_reason=ocr_engine_fallback_reason,
        )

    text_events = _merge_text_hits(raw_text_hits, duration_sec=duration_sec)
    emphasis_counts = _count_text_event_emphasis(text_events)
    area_summary = _summarize_text_area(text_events)

    return {
        "top_text_ratio": round(top_hit / total_hits, 4),
        "mid_text_ratio": round(mid_hit / total_hits, 4),
        "bottom_text_ratio": round(bottom_hit / total_hits, 4),
        "total_detected_texts": total_hits,
        "detected_texts": detected_texts[:30],
        "unique_detected_text_count": len(detected_texts),
        "text_events": text_events[:120],
        "text_emphasis_counts": emphasis_counts,
        "hook_text_event_count": emphasis_counts.get("hook", 0),
        "body_text_event_count": emphasis_counts.get("body", 0),
        "cta_text_event_count": emphasis_counts.get("cta", 0),
        "max_text_area_ratio": area_summary["max_text_area_ratio"],
        "avg_text_area_ratio": area_summary["avg_text_area_ratio"],
        "large_text_event_count": area_summary["large_text_event_count"],
        "number_emphasis_count": area_summary["number_emphasis_count"],
        "number_tokens": area_summary["number_tokens"],
        "sampled_count": len(sampled_frames),
        "inference_source": inference_source,
        "ocr_engine": ocr_engine,
        "ocr_engine_requested": requested_ocr_engine,
        "ocr_engine_fallback_reason": ocr_engine_fallback_reason,
    }


def _empty_ocr_metrics(
    *,
    inference_source: str,
    sampled_count: int,
    ocr_engine: str = "easyocr",
    requested_ocr_engine: str = "easyocr",
    ocr_engine_fallback_reason: str = "",
) -> Dict[str, Any]:
    return {
        "top_text_ratio": 0.0,
        "mid_text_ratio": 0.0,
        "bottom_text_ratio": 0.0,
        "total_detected_texts": 0,
        "detected_texts": [],
        "unique_detected_text_count": 0,
        "text_events": [],
        "text_emphasis_counts": {"hook": 0, "body": 0, "cta": 0},
        "hook_text_event_count": 0,
        "body_text_event_count": 0,
        "cta_text_event_count": 0,
        "max_text_area_ratio": 0.0,
        "avg_text_area_ratio": 0.0,
        "large_text_event_count": 0,
        "number_emphasis_count": 0,
        "number_tokens": [],
        "sampled_count": sampled_count,
        "inference_source": inference_source,
        "ocr_engine": ocr_engine,
        "ocr_engine_requested": requested_ocr_engine,
        "ocr_engine_fallback_reason": ocr_engine_fallback_reason,
    }


def _classify_text_emphasis(
    *,
    timestamp_sec: float,
    duration_sec: float,
    sampling_reasons: List[str],
) -> str:
    reasons = set(sampling_reasons or [])
    if "cta_candidate" in reasons:
        return "cta"
    if reasons.intersection({"hook_dense", "transition_dense"}):
        return "hook"
    if duration_sec > 0:
        cta_start = max(0.0, duration_sec - min(4.0, max(1.0, duration_sec * 0.2)))
        if timestamp_sec >= cta_start:
            return "cta"
    if timestamp_sec <= 5.0:
        return "hook"
    return "body"


def _merge_text_hits(raw_hits: List[Dict[str, Any]], *, duration_sec: float) -> List[Dict[str, Any]]:
    if not raw_hits:
        return []

    ordered_hits = sorted(raw_hits, key=lambda item: (float(item.get("time_sec", 0.0)), str(item.get("text", ""))))
    merged: List[Dict[str, Any]] = []
    merge_gap_sec = 0.75 if duration_sec <= 30 else 1.0

    for hit in ordered_hits:
        text = str(hit.get("text", "")).strip()
        zone = str(hit.get("zone", "")).strip() or "mid"
        emphasis = str(hit.get("emphasis", "")).strip() or "body"
        timestamp_sec = round(float(hit.get("time_sec", 0.0) or 0.0), 3)
        confidence = round(float(hit.get("confidence", 0.0) or 0.0), 4)
        area_ratio = round(float(hit.get("area_ratio", 0.0) or 0.0), 5)
        text_height_ratio = round(float(hit.get("text_height_ratio", 0.0) or 0.0), 5)
        has_number = bool(hit.get("has_number"))
        number_tokens = [str(token).strip() for token in list(hit.get("number_tokens") or []) if str(token).strip()]
        large_text = bool(hit.get("large_text"))
        sampling_reasons = list(hit.get("sampling_reasons") or [])

        if (
            merged
            and merged[-1].get("text") == text
            and merged[-1].get("zone") == zone
            and merged[-1].get("emphasis") == emphasis
            and timestamp_sec - float(merged[-1].get("end_time_sec", timestamp_sec)) <= merge_gap_sec
        ):
            merged[-1]["end_time_sec"] = timestamp_sec
            merged[-1]["duration_sec"] = round(
                float(merged[-1]["end_time_sec"]) - float(merged[-1]["start_time_sec"]),
                3,
            )
            merged[-1]["occurrence_count"] = int(merged[-1].get("occurrence_count", 1) or 1) + 1
            merged[-1]["confidence_max"] = round(
                max(float(merged[-1].get("confidence_max", 0.0) or 0.0), confidence),
                4,
            )
            previous_count = int(merged[-1].get("occurrence_count", 1) or 1) - 1
            previous_avg = float(merged[-1].get("area_ratio_avg", 0.0) or 0.0)
            occurrence_count = int(merged[-1].get("occurrence_count", 1) or 1)
            merged[-1]["area_ratio_max"] = round(
                max(float(merged[-1].get("area_ratio_max", 0.0) or 0.0), area_ratio),
                5,
            )
            merged[-1]["area_ratio_avg"] = round(
                ((previous_avg * previous_count) + area_ratio) / max(occurrence_count, 1),
                5,
            )
            merged[-1]["text_height_ratio_max"] = round(
                max(float(merged[-1].get("text_height_ratio_max", 0.0) or 0.0), text_height_ratio),
                5,
            )
            merged[-1]["has_number"] = bool(merged[-1].get("has_number")) or has_number
            merged[-1]["large_text"] = bool(merged[-1].get("large_text")) or large_text
            merged[-1]["number_tokens"] = sorted(
                {
                    *list(merged[-1].get("number_tokens") or []),
                    *number_tokens,
                }
            )[:8]
            merged[-1]["sampling_reasons"] = sorted(
                {
                    *list(merged[-1].get("sampling_reasons") or []),
                    *sampling_reasons,
                }
            )
            continue

        merged.append(
            {
                "time_sec": timestamp_sec,
                "start_time_sec": timestamp_sec,
                "end_time_sec": timestamp_sec,
                "duration_sec": 0.0,
                "text": text,
                "zone": zone,
                "emphasis": emphasis,
                "occurrence_count": 1,
                "confidence_max": confidence,
                "area_ratio_max": area_ratio,
                "area_ratio_avg": area_ratio,
                "text_height_ratio_max": text_height_ratio,
                "has_number": has_number,
                "number_tokens": number_tokens[:8],
                "large_text": large_text,
                "sampling_reasons": sorted(set(sampling_reasons)),
            }
        )

    return merged[:120]


def _summarize_text_area(text_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not text_events:
        return {
            "max_text_area_ratio": 0.0,
            "avg_text_area_ratio": 0.0,
            "large_text_event_count": 0,
            "number_emphasis_count": 0,
            "number_tokens": [],
        }

    areas = [float(event.get("area_ratio_max", 0.0) or 0.0) for event in text_events]
    number_tokens: List[str] = []
    for event in text_events:
        for token in list(event.get("number_tokens") or []):
            token_text = str(token).strip()
            if token_text and token_text not in number_tokens:
                number_tokens.append(token_text)

    return {
        "max_text_area_ratio": round(max(areas, default=0.0), 5),
        "avg_text_area_ratio": round(sum(areas) / max(len(areas), 1), 5),
        "large_text_event_count": sum(1 for event in text_events if event.get("large_text")),
        "number_emphasis_count": sum(1 for event in text_events if event.get("has_number")),
        "number_tokens": number_tokens[:12],
    }


def _count_text_event_emphasis(text_events: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"hook": 0, "body": 0, "cta": 0}
    for event in text_events or []:
        emphasis = str(event.get("emphasis", "")).strip()
        if emphasis in counts:
            counts[emphasis] += 1
    return counts
