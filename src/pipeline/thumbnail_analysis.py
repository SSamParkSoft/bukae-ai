from __future__ import annotations

import os
from typing import Any

from src.agent.llm_client import llm_client
from src.pipeline.downloader import SourceDownloadResult
from src.utils.runtime_logger import logger


def build_unavailable_thumbnail_analysis(reason: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "source": "none",
        "mainText": "",
        "textRatio": 0.0,
        "layoutComposition": "썸네일 이미지를 확보하지 못해 분석할 수 없습니다.",
        "ctrGrade": "C",
        "facePresence": "불명",
        "numberEmphasis": False,
        "emotionTrigger": "불명",
        "coreAnalysis": "썸네일 이미지 분석이 실행되지 않았습니다.",
        "evidence": [reason],
        "visualElements": [],
        "imageSize": {"width": 0, "height": 0},
    }


async def analyze_thumbnail_image(
    *,
    job_id: str,
    thumbnail_asset: dict[str, Any],
    source_metadata: SourceDownloadResult,
) -> dict[str, Any]:
    image_path = str(thumbnail_asset.get("local_path") or "").strip()
    if not image_path:
        return build_unavailable_thumbnail_analysis("로컬 썸네일 파일 경로가 없습니다.")
    if not os.path.exists(image_path):
        return build_unavailable_thumbnail_analysis(f"로컬 썸네일 파일을 찾을 수 없습니다: {image_path}")

    fallback = _build_local_fallback_analysis(
        image_path=image_path,
        thumbnail_asset=thumbnail_asset,
    )
    try:
        with open(image_path, "rb") as image_file:
            image_bytes = image_file.read()
        model_result = await llm_client.generate_thumbnail_analysis_async(
            image_bytes=image_bytes,
            source_url=source_metadata.source_url,
            platform_type=source_metadata.platform_type,
            dominant_colors=list(thumbnail_asset.get("dominant_colors") or []),
        )
        return _coerce_thumbnail_analysis(
            model_result,
            thumbnail_asset=thumbnail_asset,
            fallback=fallback,
        )
    except Exception as exc:
        logger.warning(f"[{job_id}] thumbnail image analysis failed; using local fallback: {exc}")
        return {
            **fallback,
            "status": "fallback",
            "evidence": [
                *list(fallback.get("evidence") or []),
                f"Gemini 썸네일 이미지 분석 실패: {type(exc).__name__}",
            ],
        }


def _build_local_fallback_analysis(
    *,
    image_path: str,
    thumbnail_asset: dict[str, Any],
) -> dict[str, Any]:
    width = 0
    height = 0
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            width, height = image.size
    except Exception:
        pass

    colors = list(thumbnail_asset.get("dominant_colors") or [])
    source = str(thumbnail_asset.get("source") or "unknown")
    return {
        "status": "fallback",
        "source": source,
        "mainText": "",
        "textRatio": 0.0,
        "layoutComposition": "이미지 기반 모델 분석 실패로 색상/해상도 중심의 제한 분석만 제공합니다.",
        "ctrGrade": "C",
        "facePresence": "불명",
        "numberEmphasis": False,
        "emotionTrigger": "불명",
        "coreAnalysis": "썸네일 이미지는 확보했지만 멀티모달 분석 결과를 만들지 못했습니다.",
        "evidence": [
            f"썸네일 소스: {source}",
            f"이미지 크기: {width}x{height}",
            f"주요 색상: {', '.join(colors) or '추출 실패'}",
        ],
        "visualElements": [],
        "imageSize": {"width": width, "height": height},
    }


def _coerce_thumbnail_analysis(
    result: dict[str, Any],
    *,
    thumbnail_asset: dict[str, Any],
    fallback: dict[str, Any],
) -> dict[str, Any]:
    text_ratio = _clamp_float(result.get("textRatio"), 0.0, 1.0, float(fallback.get("textRatio", 0.0)))
    ctr_grade = str(result.get("ctrGrade") or fallback.get("ctrGrade") or "C").strip().upper()
    if ctr_grade not in {"A", "B", "C"}:
        ctr_grade = "C"

    evidence = [str(item).strip() for item in result.get("evidence") or [] if str(item).strip()]
    visual_elements = [str(item).strip() for item in result.get("visualElements") or [] if str(item).strip()]
    colors = list(thumbnail_asset.get("dominant_colors") or [])
    if not evidence:
        evidence = list(fallback.get("evidence") or [])
    if colors and not any("주요 색상" in item for item in evidence):
        evidence.append(f"주요 색상: {', '.join(colors)}")

    return {
        **fallback,
        "status": "ready",
        "source": str(thumbnail_asset.get("source") or fallback.get("source") or "unknown"),
        "mainText": str(result.get("mainText") or "").strip(),
        "textRatio": round(text_ratio, 3),
        "layoutComposition": str(result.get("layoutComposition") or fallback.get("layoutComposition") or "").strip(),
        "ctrGrade": ctr_grade,
        "facePresence": _normalize_face_presence(result.get("facePresence")),
        "numberEmphasis": bool(result.get("numberEmphasis")),
        "emotionTrigger": str(result.get("emotionTrigger") or fallback.get("emotionTrigger") or "").strip(),
        "coreAnalysis": str(result.get("coreAnalysis") or fallback.get("coreAnalysis") or "").strip(),
        "evidence": evidence[:6],
        "visualElements": visual_elements[:8],
    }


def _normalize_face_presence(value: Any) -> str:
    normalized = str(value or "").strip()
    if normalized in {"있음", "부분", "없음", "불명"}:
        return normalized
    lowered = normalized.lower()
    if lowered in {"yes", "true", "visible", "present", "face"}:
        return "있음"
    if lowered in {"partial", "part"}:
        return "부분"
    if lowered in {"no", "false", "none", "absent"}:
        return "없음"
    return "불명"


def _clamp_float(value: Any, minimum: float, maximum: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))
