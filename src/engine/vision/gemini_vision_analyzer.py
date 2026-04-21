"""
Vision Engine: Gemini Vision + CLIP 통합 영상 이해 엔진
=======================================================
영상 대표 프레임을 Gemini Vision API에 직접 전송해 AI가 영상 내용을 "눈으로 보고" 분석합니다.
추가로 CLIP 모델을 활용하여 각 프레임의 콘텐츠 카테고리를 고정밀도로 분류합니다.

[비즈니스 요구사항]
- 기존 YOLO/SceneDetect는 숫자(비율)만 뽑음: person_ratio=0.005, cps=10.68
- 이 엔진은 Gemini에게 실제 프레임을 보여줘 "LOL 미드라인 하이라이트" 같은 구체적 내용 파악
- Google Search Grounding 연동으로 트렌드/실시간 정보도 취합

[기술 스펙]
- 프레임 추출: OpenCV (기존 스택 활용)
- 이미지 직렬화: Pillow → JPEG bytes → Gemini Part 타입으로 전달
- CLIP: openai/clip-vit-base-patch32 (Huggingface transformers 경유 GPU 추론)
- Gemini Vision: google-genai SDK의 multimodal contents 지원
- Google Grounding: types.Tool(google_search=...) 내장 기능 (신규 라이브러리 없음)

[CLIP 활용 전략]
- 영상 전체를 대표하는 프레임 8~12장 추출
- 각 프레임에 대해 카테고리 후보 텍스트와 유사도(Cosine) 계산
- 다수결 집계로 영상 카테고리 결정
- Gemini Vision 분석 전에 CLIP 결과를 컨텍스트로 제공해 정확도 향상
"""
import os
import io
import cv2
import time
import base64
from typing import List, Dict, Any, Optional, Tuple

from PIL import Image
from src.utils.runtime_logger import logger
from src.utils.settings import settings


# ---------------------------------------------------------------------------
# CLIP 모델 싱글톤 관리 (지연 로딩 — import 시점이 아닌 최초 호출 시점에 VRAM 적재)
# ---------------------------------------------------------------------------
_clip_model = None
_clip_processor = None
_clip_device = "cpu"
_clip_model_name = ""
_clip_model_family = "clip"
_CLIP_COMPARISON_VERSION = "2026-04-16.clip-comparison.v1"


def _resolve_clip_model_family(model_name: str) -> str:
    normalized = str(model_name or "").strip().lower()
    if "openclip" in normalized or "laion/clip" in normalized or "laion/" in normalized:
        return "openclip"
    if "siglip" in normalized:
        return "siglip"
    return "clip"


def _get_clip_model():
    """CLIP 모델 지연 로딩 싱글톤. 최초 호출 시에만 VRAM에 적재합니다."""
    global _clip_model, _clip_processor, _clip_device, _clip_model_name, _clip_model_family
    configured_model_name = str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip()
    if _clip_model is None or _clip_processor is None or _clip_model_name != configured_model_name:
        try:
            import torch
            from transformers import AutoProcessor

            _clip_device = "cuda" if torch.cuda.is_available() else "cpu"
            _clip_model_family = _resolve_clip_model_family(configured_model_name)
            logger.info(
                f"[GeminiVisionAnalyzer] vision encoder 모델 로딩 중... "
                f"(model={configured_model_name}, family={_clip_model_family}, device={_clip_device})"
            )
            if _clip_model_family == "siglip":
                from transformers import SiglipModel

                _clip_model = SiglipModel.from_pretrained(configured_model_name).to(_clip_device)
                _clip_processor = AutoProcessor.from_pretrained(configured_model_name)
            else:
                from transformers import CLIPModel

                _clip_model = CLIPModel.from_pretrained(configured_model_name).to(_clip_device)
                _clip_processor = AutoProcessor.from_pretrained(configured_model_name)
            _clip_model_name = configured_model_name
            logger.info(
                f"[GeminiVisionAnalyzer] vision encoder 모델 로딩 완료 ✅ "
                f"(model={_clip_model_name}, family={_clip_model_family})"
            )
        except ImportError as e:
            logger.warning(
                f"[GeminiVisionAnalyzer] transformers 미설치 또는 vision encoder 미가용: {e}. "
                "CLIP/SigLIP 분류를 건너뜁니다."
            )
            return None, None
    return _clip_model, _clip_processor


def preload_clip_model() -> None:
    _get_clip_model()


# ---------------------------------------------------------------------------
# CLIP 카테고리 후보 텍스트 (프롬프트 엔지니어링된 설명문)
# 짧은 라벨보다 긴 설명문이 CLIP 임베딩 정확도를 높임
# ---------------------------------------------------------------------------
_CLIP_CANDIDATE_TEXTS: List[Tuple[str, str]] = [
    ("게임",        "a video game screen, gaming UI, HUD, minimap, health bar, video game gameplay"),
    ("음식·먹방",   "food, eating, restaurant, cooking, meal, delicious food close-up"),
    ("스포츠·운동", "sports, exercise, gym, workout, fitness, running, basketball, soccer"),
    ("여행·일상",   "travel, vlog, outdoor scenery, daily life, street, nature, city"),
    ("상품홍보",    "product showcase, unboxing, e-commerce, item close-up, advertisement"),
    ("뷰티·패션",   "makeup tutorial, skincare, fashion outfit, beauty product, clothing"),
    ("교육·정보",   "educational content, whiteboard, tutorial, study, textbook, information"),
    ("콘서트·공연", "concert, performance, stage, music, dancing, singer, band"),
]

# 카테고리 라벨만 분리 (결과 반환용)
_CLIP_LABELS = [label for label, _ in _CLIP_CANDIDATE_TEXTS]
_CLIP_TEXTS = [text for _, text in _CLIP_CANDIDATE_TEXTS]


def _extract_representative_frame_packets(
    video_path: str,
    max_frames: int = 10,
    interval_sec: float = 3.0,
) -> List[Dict[str, Any]]:
    """
    영상에서 대표 프레임을 추출하고 JPEG bytes 리스트로 반환합니다.

    :param video_path: .mp4 영상 경로
    :param max_frames: 최대 프레임 수 (Gemini 토큰 예산 고려)
    :param interval_sec: 프레임 추출 간격(초)
    :return: 각 프레임의 JPEG 인코딩 bytes + 메타데이터 패킷
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"[GeminiVisionAnalyzer] 비디오 스트림 오류: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    total_sec = total_frames / fps

    # 실제 간격 조정 (영상이 짧으면 간격을 줄여서 최대한 많이 수집)
    actual_interval = min(interval_sec, total_sec / max(max_frames, 1))
    frame_interval = max(1, int(fps * actual_interval))

    frame_packets: List[Dict[str, Any]] = []
    frame_idx = 0

    try:
        while len(frame_packets) < max_frames:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if not ret:
                break

            # OpenCV BGR → RGB 변환 후 PIL 이미지로 변환하여 JPEG 압축
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_img = Image.fromarray(rgb_frame)

            # 최대 해상도 제한 (720p): 토큰 절약 및 API 전송 속도 최적화
            pil_img.thumbnail((720, 1280), Image.LANCZOS)

            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=85)
            timestamp_sec = round(frame_idx / fps, 3)
            frame_packets.append(
                {
                    "frame_bytes": buf.getvalue(),
                    "frame_index": frame_idx,
                    "timestamp_sec": timestamp_sec,
                    "sampling_reasons": ["video_interval"],
                    "frame_id": f"video_{frame_idx}",
                }
            )

            frame_idx += frame_interval
            if frame_idx >= total_frames:
                break

    finally:
        cap.release()

    logger.info(
        f"[GeminiVisionAnalyzer] 대표 프레임 {len(frame_packets)}장 추출 완료 "
        f"(영상길이: {total_sec:.1f}초, 간격: {actual_interval:.1f}초)"
    )
    return frame_packets


def _extract_representative_frames(
    video_path: str,
    max_frames: int = 10,
    interval_sec: float = 3.0,
) -> List[bytes]:
    return [
        packet["frame_bytes"]
        for packet in _extract_representative_frame_packets(
            video_path,
            max_frames=max_frames,
            interval_sec=interval_sec,
        )
    ]


def _load_frame_bank_packets(frame_bank: Dict[str, Any], max_frames: int = 10) -> List[Dict[str, Any]]:
    frames = list(frame_bank.get("frames") or [])
    if not frames:
        return []

    selected_frames = _select_frame_bank_frames(frames, max_frames=max_frames)
    frame_packets: List[Dict[str, Any]] = []
    for frame in selected_frames:
        local_path = str(frame.get("local_path") or "").strip()
        if not local_path or not os.path.exists(local_path):
            continue
        try:
            with open(local_path, "rb") as handle:
                frame_packets.append(
                    {
                        "frame_bytes": handle.read(),
                        "frame_index": int(frame.get("frame_index", 0) or 0),
                        "timestamp_sec": round(float(frame.get("timestamp_sec", 0.0) or 0.0), 3),
                        "scene_number": int(frame.get("scene_number", 0) or 0),
                        "sampling_reasons": list(frame.get("sampling_reasons") or []),
                        "quality_score": round(float(frame.get("quality_score", 0.0) or 0.0), 4),
                        "quality_grade": str(frame.get("quality_grade", "")).strip(),
                        "frame_id": str(frame.get("frame_id") or "").strip(),
                    }
                )
        except OSError as exc:
            logger.warning(f"[GeminiVisionAnalyzer] FrameBank frame read 실패 (건너뜀): {local_path} | {exc}")
    return frame_packets


def _select_frame_bank_frames(frames: List[Dict[str, Any]], max_frames: int) -> List[Dict[str, Any]]:
    if max_frames <= 0 or len(frames) <= max_frames:
        return list(frames)

    priority_frames: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for frame in frames:
        reasons = set(frame.get("sampling_reasons") or [])
        if reasons.intersection({"hook_dense", "cta_candidate", "cut_boundary", "transition_dense"}):
            frame_id = str(frame.get("frame_id") or "")
            if frame_id and frame_id not in seen_ids:
                priority_frames.append(frame)
                seen_ids.add(frame_id)
        if len(priority_frames) >= max_frames:
            return priority_frames[:max_frames]

    remaining_slots = max_frames - len(priority_frames)
    remainder = [frame for frame in frames if str(frame.get("frame_id") or "") not in seen_ids]
    if remaining_slots <= 0 or not remainder:
        return priority_frames[:max_frames]

    if len(remainder) <= remaining_slots:
        return priority_frames + remainder

    picked: List[Dict[str, Any]] = []
    denominator = max(remaining_slots - 1, 1)
    max_index = len(remainder) - 1
    for index in range(remaining_slots):
        picked_index = round((max_index * index) / denominator) if denominator else 0
        picked.append(remainder[picked_index])
    return priority_frames + picked


def _top_label_pairs(probs: List[float], topn: int = 3) -> List[Dict[str, Any]]:
    pairs = sorted(zip(_CLIP_LABELS, probs), key=lambda item: item[1], reverse=True)[:topn]
    return [{"label": label, "score": round(float(score), 4)} for label, score in pairs]


def _build_clip_evidence_summary(
    frame_evidence: List[Dict[str, Any]],
    dominant_label: str,
    dominant_confidence: float,
) -> Dict[str, Any]:
    total_frames = len(frame_evidence)
    if not total_frames:
        return {
            "dominant_label": dominant_label,
            "dominant_confidence": round(float(dominant_confidence), 4),
            "dominant_frame_count": 0,
            "dominant_frame_ratio": 0.0,
            "hook_frame_count": 0,
            "cta_frame_count": 0,
            "secondary_labels": [],
            "representative_frames": [],
            "scene_label_summaries": [],
            "visual_motif_clusters": [],
            "model_name": str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "model_family": _resolve_clip_model_family(settings.clip_model_name),
            "summary_line": "",
        }

    dominant_frames = [frame for frame in frame_evidence if str(frame.get("top_label") or "") == dominant_label]
    label_counts: Dict[str, int] = {}
    for frame in frame_evidence:
        label = str(frame.get("top_label") or "").strip()
        if label:
            label_counts[label] = label_counts.get(label, 0) + 1

    secondary_labels = [
        label for label, _count in sorted(label_counts.items(), key=lambda item: item[1], reverse=True)
        if label and label != dominant_label
    ][:2]

    representative_frames = sorted(
        dominant_frames or frame_evidence,
        key=lambda frame: float(frame.get("top_confidence", 0.0) or 0.0),
        reverse=True,
    )[:4]
    representative_frames = [
        {
            "timestamp_sec": round(float(frame.get("timestamp_sec", 0.0) or 0.0), 3),
            "top_label": str(frame.get("top_label") or "").strip(),
            "top_confidence": round(float(frame.get("top_confidence", 0.0) or 0.0), 4),
            "sampling_reasons": list(frame.get("sampling_reasons") or []),
        }
        for frame in representative_frames
    ]

    hook_frame_count = sum(
        1 for frame in frame_evidence
        if set(str(reason).strip() for reason in list(frame.get("sampling_reasons") or []))
        .intersection({"hook_dense", "transition_dense"})
    )
    cta_frame_count = sum(
        1 for frame in frame_evidence
        if "cta_candidate" in {str(reason).strip() for reason in list(frame.get("sampling_reasons") or [])}
    )
    dominant_frame_count = len(dominant_frames)
    dominant_ratio = round(dominant_frame_count / total_frames, 3)

    summary_parts = [
        f"대표 프레임 {total_frames}장 중 {dominant_frame_count}장이 '{dominant_label}'로 수렴했습니다.",
        f"평균 신뢰도는 {round(float(dominant_confidence), 4)}입니다.",
    ]
    if representative_frames:
        lead = representative_frames[0]
        summary_parts.append(
            f"가장 강한 프레임은 {lead['timestamp_sec']}초 지점에서 {lead['top_label']} ({lead['top_confidence']})입니다."
        )
    if hook_frame_count:
        summary_parts.append(f"초반/전환 구간 프레임 {hook_frame_count}장에서도 같은 시각 문법이 반복됩니다.")
    if cta_frame_count:
        summary_parts.append(f"마지막 CTA 후보 프레임 {cta_frame_count}장까지 같은 방향이 이어집니다.")
    if secondary_labels:
        summary_parts.append(f"보조 라벨은 {', '.join(secondary_labels)}입니다.")

    scene_label_summaries = _build_scene_label_summaries(frame_evidence)
    visual_motif_clusters = _build_visual_motif_clusters(frame_evidence)
    if scene_label_summaries:
        summary_parts.append(f"씬 단위로는 {len(scene_label_summaries)}개 구간의 시각 라벨이 정리됩니다.")
    if visual_motif_clusters:
        lead_motif = visual_motif_clusters[0]
        motif_label = str(lead_motif.get("label") or "").strip()
        motif_frames = int(lead_motif.get("frame_count", 0) or 0)
        if motif_label and motif_frames:
            summary_parts.append(f"가장 반복된 시각 모티프는 '{motif_label}' 계열이며 {motif_frames}개 프레임에서 반복됩니다.")

    return {
        "dominant_label": dominant_label,
        "dominant_confidence": round(float(dominant_confidence), 4),
        "dominant_frame_count": dominant_frame_count,
        "dominant_frame_ratio": dominant_ratio,
        "hook_frame_count": hook_frame_count,
        "cta_frame_count": cta_frame_count,
        "secondary_labels": secondary_labels,
        "representative_frames": representative_frames,
        "scene_label_summaries": scene_label_summaries,
        "visual_motif_clusters": visual_motif_clusters,
        "model_name": str(_clip_model_name or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
        "model_family": str(_clip_model_family or _resolve_clip_model_family(settings.clip_model_name)),
        "summary_line": " ".join(summary_parts).strip(),
    }


def _clip_comparison_candidates(model_name: str) -> List[Dict[str, str]]:
    baseline_family = _resolve_clip_model_family(model_name)
    candidates: List[Dict[str, str]] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        normalized = str(name or "").strip()
        if not normalized or normalized == str(model_name or "").strip() or normalized in seen:
            return
        seen.add(normalized)
        candidates.append(
            {
                "model_name": normalized,
                "model_family": _resolve_clip_model_family(normalized),
            }
        )

    if baseline_family == "clip":
        add("google/siglip-base-patch16-224")
        add("laion/CLIP-ViT-B-32-laion2B-s34B-b79K")
    elif baseline_family == "siglip":
        add("openai/clip-vit-base-patch32")
        add("laion/CLIP-ViT-B-32-laion2B-s34B-b79K")
    else:
        add("openai/clip-vit-base-patch32")
        add("google/siglip-base-patch16-224")
    return candidates


def _build_clip_comparison_plan(
    *,
    model_name: str,
    frame_source: str,
    frame_count: int,
) -> Dict[str, Any]:
    candidates = _clip_comparison_candidates(model_name)
    return {
        "contract_version": _CLIP_COMPARISON_VERSION,
        "baseline": {
            "model_name": str(model_name or "").strip(),
            "model_family": _resolve_clip_model_family(model_name),
        },
        "candidates": candidates,
        "frame_source": str(frame_source or "").strip(),
        "frame_count": int(frame_count or 0),
        "comparison_axes": [
            "category_agreement",
            "top1_confidence_delta",
            "scene_label_overlap",
            "motif_cluster_overlap",
        ],
        "recommended_run_order": [
            str(model_name or "").strip(),
            *[candidate["model_name"] for candidate in candidates],
        ],
    }


def _build_clip_quality_log(
    *,
    clip_result: Dict[str, Any],
    frame_source: str,
    frame_count: int,
) -> Dict[str, Any]:
    clip_summary = dict((clip_result or {}).get("clip_evidence_summary") or {})
    comparison_plan = dict((clip_result or {}).get("clip_comparison_plan") or {})
    summary_line = " ".join(str(clip_summary.get("summary_line", "")).split()).strip()
    dominant_label = str((clip_result or {}).get("clip_category", "미분류") or "미분류").strip()
    dominant_confidence = round(float((clip_result or {}).get("clip_confidence", 0.0) or 0.0), 4)
    return {
        "contract_version": _CLIP_COMPARISON_VERSION,
        "baseline_model_name": str((clip_result or {}).get("clip_model_name") or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
        "baseline_model_family": str((clip_result or {}).get("clip_model_family") or _resolve_clip_model_family(settings.clip_model_name)).strip(),
        "frame_source": str(frame_source or "").strip(),
        "frame_count": int(frame_count or 0),
        "dominant_label": dominant_label,
        "dominant_confidence": dominant_confidence,
        "scene_label_count": len(list(clip_summary.get("scene_label_summaries") or [])),
        "motif_cluster_count": len(list(clip_summary.get("visual_motif_clusters") or [])),
        "comparison_candidate_count": len(list(comparison_plan.get("candidates") or [])),
        "comparison_ready": bool(comparison_plan.get("candidates")),
        "summary_line": summary_line,
    }


def _attach_clip_experiment_surfaces(
    clip_result: Dict[str, Any],
    *,
    frame_source: str,
    frame_count: int,
) -> Dict[str, Any]:
    result = dict(clip_result or {})
    comparison_plan = _build_clip_comparison_plan(
        model_name=str(result.get("clip_model_name") or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
        frame_source=frame_source,
        frame_count=frame_count,
    )
    result["clip_comparison_plan"] = comparison_plan
    result["clip_quality_log"] = _build_clip_quality_log(
        clip_result={**result, "clip_comparison_plan": comparison_plan},
        frame_source=frame_source,
        frame_count=frame_count,
    )
    return result


def _scene_bucket_key(frame: Dict[str, Any]) -> tuple[str, int | str]:
    scene_number = int(frame.get("scene_number", 0) or 0)
    if scene_number > 0:
        return ("scene", scene_number)
    reasons = {str(reason).strip() for reason in list(frame.get("sampling_reasons") or [])}
    if reasons.intersection({"hook_dense", "transition_dense"}):
        return ("stage", "hook_window")
    if "cta_candidate" in reasons:
        return ("stage", "cta_window")
    return ("stage", "body_window")


def _scene_bucket_label(bucket_type: str, bucket_value: int | str) -> str:
    if bucket_type == "scene":
        return f"{int(bucket_value)}번 씬"
    mapping = {
        "hook_window": "초반 훅 구간",
        "body_window": "중반 전개 구간",
        "cta_window": "마지막 CTA 구간",
    }
    return mapping.get(str(bucket_value), str(bucket_value))


def _build_scene_label_summaries(frame_evidence: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not frame_evidence:
        return []

    ordered_groups: Dict[tuple[str, int | str], List[Dict[str, Any]]] = {}
    for frame in sorted(frame_evidence, key=lambda item: float(item.get("timestamp_sec", 0.0) or 0.0)):
        key = _scene_bucket_key(frame)
        ordered_groups.setdefault(key, []).append(frame)

    summaries: List[Dict[str, Any]] = []
    for (bucket_type, bucket_value), frames in ordered_groups.items():
        label_counts: Dict[str, int] = {}
        label_scores: Dict[str, float] = {}
        for frame in frames:
            label = str(frame.get("top_label") or "").strip()
            if not label:
                continue
            label_counts[label] = label_counts.get(label, 0) + 1
            label_scores[label] = label_scores.get(label, 0.0) + float(frame.get("top_confidence", 0.0) or 0.0)
        if not label_counts:
            continue

        dominant_label = max(
            label_counts,
            key=lambda label: (label_counts[label], label_scores.get(label, 0.0)),
        )
        frame_count = len(frames)
        dominant_count = label_counts[dominant_label]
        lead_frame = max(
            [frame for frame in frames if str(frame.get("top_label") or "").strip() == dominant_label] or frames,
            key=lambda frame: float(frame.get("top_confidence", 0.0) or 0.0),
        )
        secondary_labels = [
            label
            for label, _count in sorted(label_counts.items(), key=lambda item: item[1], reverse=True)
            if label != dominant_label
        ][:2]
        summaries.append(
            {
                "scene_number": int(bucket_value) if bucket_type == "scene" else 0,
                "stage_bucket": "" if bucket_type == "scene" else str(bucket_value),
                "scene_label": _scene_bucket_label(bucket_type, bucket_value),
                "dominant_label": dominant_label,
                "frame_count": frame_count,
                "dominant_frame_count": dominant_count,
                "dominant_frame_ratio": round(dominant_count / max(frame_count, 1), 3),
                "lead_timestamp_sec": round(float(lead_frame.get("timestamp_sec", 0.0) or 0.0), 3),
                "secondary_labels": secondary_labels,
                "summary_line": (
                    f"{_scene_bucket_label(bucket_type, bucket_value)}은(는) 대표 프레임 {frame_count}장 중 "
                    f"{dominant_count}장이 '{dominant_label}'로 읽힙니다."
                ),
            }
        )
    return summaries


def _build_visual_motif_clusters(frame_evidence: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not frame_evidence:
        return []

    clusters: Dict[str, Dict[str, Any]] = {}
    for frame in frame_evidence:
        label = str(frame.get("top_label") or "").strip()
        if not label:
            continue
        cluster = clusters.setdefault(
            label,
            {
                "label": label,
                "frame_count": 0,
                "score_sum": 0.0,
                "scene_numbers": [],
                "stage_buckets": [],
                "lead_timestamp_sec": None,
            },
        )
        cluster["frame_count"] += 1
        cluster["score_sum"] += float(frame.get("top_confidence", 0.0) or 0.0)
        scene_number = int(frame.get("scene_number", 0) or 0)
        if scene_number > 0 and scene_number not in cluster["scene_numbers"]:
            cluster["scene_numbers"].append(scene_number)
        stage_bucket = _scene_bucket_key(frame)[1]
        if isinstance(stage_bucket, str) and stage_bucket not in cluster["stage_buckets"]:
            cluster["stage_buckets"].append(stage_bucket)
        frame_timestamp = float(frame.get("timestamp_sec", 0.0) or 0.0)
        if cluster["lead_timestamp_sec"] is None:
            cluster["lead_timestamp_sec"] = frame_timestamp
        else:
            cluster["lead_timestamp_sec"] = min(float(cluster["lead_timestamp_sec"]), frame_timestamp)

    total_frames = max(len(frame_evidence), 1)
    summaries: List[Dict[str, Any]] = []
    for cluster in clusters.values():
        frame_count = int(cluster["frame_count"] or 0)
        scene_numbers = sorted(int(value) for value in cluster["scene_numbers"])
        stage_buckets = [str(value).strip() for value in cluster["stage_buckets"] if str(value).strip()]
        summaries.append(
            {
                "label": str(cluster["label"]),
                "frame_count": frame_count,
                "frame_ratio": round(frame_count / total_frames, 3),
                "avg_confidence": round(float(cluster["score_sum"] or 0.0) / max(frame_count, 1), 4),
                "scene_numbers": scene_numbers,
                "stage_buckets": stage_buckets,
                "lead_timestamp_sec": round(float(cluster["lead_timestamp_sec"] or 0.0), 3),
                "summary_line": (
                    f"'{cluster['label']}' 모티프가 {frame_count}개 프레임에서 반복되며 "
                    f"{len(scene_numbers) or len(stage_buckets)}개 구간에 걸쳐 이어집니다."
                ),
            }
        )
    return sorted(
        summaries,
        key=lambda item: (int(item.get("frame_count", 0) or 0), float(item.get("avg_confidence", 0.0) or 0.0)),
        reverse=True,
    )[:4]


def _run_clip_classification(frame_packets: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    추출된 프레임들을 CLIP에 입력하여 콘텐츠 카테고리를 분류합니다.

    :param frame_packets: 대표 프레임 패킷 리스트
    :return: 카테고리와 신뢰도 딕셔너리
    """
    model, processor = _get_clip_model()
    if model is None or processor is None:
        # CLIP 미가용 시 graceful fallback
        return {
            "clip_category": "미분류",
            "clip_confidence": 0.0,
            "clip_scores": {},
            "clip_available": False,
            "clip_frame_evidence": [],
            "clip_evidence_summary": {},
            "clip_model_name": str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": _resolve_clip_model_family(settings.clip_model_name),
        }

    try:
        import torch

        batch_size = max(1, int(settings.clip_batch_size or 1))
        accumulated_scores: Dict[str, float] = {label: 0.0 for label in _CLIP_LABELS}
        processed_count = 0

        frame_evidence: List[Dict[str, Any]] = []
        for batch_start in range(0, len(frame_packets), batch_size):
            batch_packets = frame_packets[batch_start: batch_start + batch_size]
            try:
                pil_images = [
                    Image.open(io.BytesIO(packet.get("frame_bytes", b""))).convert("RGB")
                    for packet in batch_packets
                ]
                inputs = processor(
                    text=_CLIP_TEXTS,
                    images=pil_images,
                    return_tensors="pt",
                    padding=True,
                )
                inputs = {k: v.to(_clip_device) for k, v in inputs.items()}

                with torch.no_grad():
                    outputs = model(**inputs)
                    logits_per_image = outputs.logits_per_image
                    probs_batch = logits_per_image.softmax(dim=1).cpu().tolist()

                for packet, probs in zip(batch_packets, probs_batch):
                    for label, prob in zip(_CLIP_LABELS, probs):
                        accumulated_scores[label] += prob

                    top_labels = _top_label_pairs(probs, topn=3)
                    frame_evidence.append(
                        {
                            "frame_id": str(packet.get("frame_id") or "").strip(),
                            "frame_index": int(packet.get("frame_index", 0) or 0),
                            "timestamp_sec": round(float(packet.get("timestamp_sec", 0.0) or 0.0), 3),
                            "scene_number": int(packet.get("scene_number", 0) or 0),
                            "sampling_reasons": list(packet.get("sampling_reasons") or []),
                            "quality_score": round(float(packet.get("quality_score", 0.0) or 0.0), 4),
                            "quality_grade": str(packet.get("quality_grade", "") or "").strip(),
                            "top_label": str(top_labels[0]["label"]) if top_labels else "",
                            "top_confidence": round(float(top_labels[0]["score"]), 4) if top_labels else 0.0,
                            "top_labels": top_labels,
                        }
                    )
                    processed_count += 1
            except Exception as frame_e:
                logger.warning(f"[GeminiVisionAnalyzer] CLIP 프레임 batch 처리 중 오류 (건너뜀): {frame_e}")
                continue

        if processed_count == 0:
            return {
                "clip_category": "미분류",
                "clip_confidence": 0.0,
                "clip_scores": {},
                "clip_available": True,
                "clip_frame_evidence": [],
                "clip_evidence_summary": {},
                "clip_model_name": str(_clip_model_name or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
                "clip_model_family": str(_clip_model_family or _resolve_clip_model_family(settings.clip_model_name)),
            }

        # 평균 내기
        avg_scores = {label: score / processed_count for label, score in accumulated_scores.items()}
        best_label = max(avg_scores, key=avg_scores.get)
        best_score = avg_scores[best_label]

        # 상위 3개 카테고리만 로그 출력 (디버깅)
        top3 = sorted(avg_scores.items(), key=lambda x: x[1], reverse=True)[:3]
        logger.info(
            f"[GeminiVisionAnalyzer] CLIP 분류 결과: {best_label} ({best_score:.3f}) | "
            f"Top3: {[(k, f'{v:.3f}') for k, v in top3]}"
        )

        return {
            "clip_category": best_label,
            "clip_confidence": round(best_score, 4),
            "clip_scores": {k: round(v, 4) for k, v in avg_scores.items()},
            "clip_available": True,
            "clip_frame_evidence": frame_evidence[:24],
            "clip_evidence_summary": _build_clip_evidence_summary(frame_evidence, best_label, best_score),
            "clip_model_name": str(_clip_model_name or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": str(_clip_model_family or _resolve_clip_model_family(settings.clip_model_name)),
        }

    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] CLIP 분류 중 오류: {e}")
        return {
            "clip_category": "미분류",
            "clip_confidence": 0.0,
            "clip_scores": {},
            "clip_available": True,
            "clip_frame_evidence": [],
            "clip_evidence_summary": {},
            "clip_model_name": str(_clip_model_name or settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": str(_clip_model_family or _resolve_clip_model_family(settings.clip_model_name)),
        }


def classify_video_with_clip(video_path: str, max_frames: int = 10) -> Dict[str, Any]:
    try:
        frame_packets = _extract_representative_frame_packets(video_path, max_frames=max_frames)
    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] CLIP용 프레임 추출 실패: {e}")
        return {
            "clip_category": "미분류",
            "clip_confidence": 0.0,
            "clip_scores": {},
            "clip_available": False,
            "clip_frame_evidence": [],
            "clip_evidence_summary": {},
            "clip_model_name": str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": _resolve_clip_model_family(settings.clip_model_name),
        }

    if not frame_packets:
        return _attach_clip_experiment_surfaces({
            "clip_category": "미분류",
            "clip_confidence": 0.0,
            "clip_scores": {},
            "clip_available": False,
            "clip_frame_evidence": [],
            "clip_evidence_summary": {},
            "clip_model_name": str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": _resolve_clip_model_family(settings.clip_model_name),
        }, frame_source="video_sampling", frame_count=0)

    result = _run_clip_classification(frame_packets)
    result["clip_frame_source"] = "video_sampling"
    result["clip_frame_count"] = len(frame_packets)
    return _attach_clip_experiment_surfaces(result, frame_source="video_sampling", frame_count=len(frame_packets))


def classify_frame_bank_with_clip(frame_bank: Dict[str, Any], max_frames: int = 10) -> Dict[str, Any]:
    frame_packets = _load_frame_bank_packets(frame_bank, max_frames=max_frames)
    if not frame_packets:
        return _attach_clip_experiment_surfaces({
            "clip_category": "미분류",
            "clip_confidence": 0.0,
            "clip_scores": {},
            "clip_available": False,
            "clip_frame_evidence": [],
            "clip_evidence_summary": {},
            "clip_model_name": str(settings.clip_model_name or "openai/clip-vit-base-patch32").strip(),
            "clip_model_family": _resolve_clip_model_family(settings.clip_model_name),
        }, frame_source="frame_bank", frame_count=0)

    result = _run_clip_classification(frame_packets)
    result["clip_frame_source"] = "frame_bank"
    result["clip_frame_count"] = len(frame_packets)
    return _attach_clip_experiment_surfaces(result, frame_source="frame_bank", frame_count=len(frame_packets))


async def analyze_video_with_gemini_vision(
    video_path: str,
    transcript_preview: str,
    llm_client,  # GeminiClient 인스턴스 (순환 import 방지용 타입 힌트 생략)
    max_frames: int = 10,
    precomputed_clip_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    영상 대표 프레임 + STT 대사 텍스트를 Gemini Vision에 전송하여
    영상 내용을 심층 분석합니다. CLIP 분류 결과도 함께 컨텍스트로 제공합니다.

    :param video_path: 분석할 영상 파일 경로
    :param transcript_preview: STT로 추출된 대사 미리보기 (최대 500자)
    :param llm_client: GeminiClient 싱글톤 인스턴스
    :param max_frames: Gemini에 전송할 최대 프레임 수
    :return: Gemini Vision이 생성한 구조화 분석 결과
    """
    start_time = time.time()
    logger.info(f"[GeminiVisionAnalyzer] Gemini Vision 심층 분석 시작 → {video_path}")

    # 1단계: 대표 프레임 추출
    try:
        frame_bytes_list = _extract_representative_frames(video_path, max_frames=max_frames)
    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] 프레임 추출 실패: {e}")
        return _make_fallback_vision_result(reason=f"프레임 추출 실패: {e}")

    if not frame_bytes_list:
        logger.warning("[GeminiVisionAnalyzer] 추출된 프레임 없음 → Fallback 반환")
        return _make_fallback_vision_result(reason="추출된 프레임 없음")

    # 2단계: CLIP 카테고리 분류 (Ray task에서 선계산된 결과 우선 사용)
    if precomputed_clip_result is not None:
        clip_result = dict(precomputed_clip_result)
        logger.info("[GeminiVisionAnalyzer] 사전 계산된 CLIP 결과를 사용합니다.")
    else:
        logger.info("[GeminiVisionAnalyzer] CLIP 카테고리 분류 시작...")
        clip_result = _run_clip_classification(frame_bytes_list)

    # 3단계: Gemini Vision 호출
    clip_context = (
        f"CLIP 모델이 이 영상을 '{clip_result['clip_category']}' 카테고리로 분류했습니다. "
        f"(신뢰도: {clip_result['clip_confidence']:.2f})"
        if clip_result.get("clip_available")
        else ""
    )

    try:
        vision_result = await llm_client.generate_vision_analysis_async(
            frame_bytes_list=frame_bytes_list,
            transcript_preview=transcript_preview,
            clip_context=clip_context,
        )
    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] Gemini Vision API 호출 실패: {e}")
        # Vision 실패해도 CLIP 결과는 살려서 반환
        vision_result = _make_fallback_vision_result(reason=f"Gemini Vision API 오류: {e}")

    # 4단계: CLIP 결과 병합
    vision_result["clip_category"] = clip_result.get("clip_category", "미분류")
    vision_result["clip_confidence"] = clip_result.get("clip_confidence", 0.0)

    elapsed = time.time() - start_time
    logger.info(
        f"[GeminiVisionAnalyzer] 심층 분석 완료 (소요: {elapsed:.1f}초) → "
        f"콘텐츠: {vision_result.get('detected_content_type', '미상')}, "
        f"CLIP: {clip_result.get('clip_category', '미분류')}"
    )
    return vision_result


def _make_fallback_vision_result(reason: str = "") -> Dict[str, Any]:
    """Vision 분석 실패 시 기본값 반환 (파이프라인 중단 방지)."""
    return {
        "detected_content_type": "미분류",
        "game_title_guess": "",
        "core_summary": f"Gemini Vision 분석 불가. {reason}",
        "hook_strategy": "",
        "story_structure": "",
        "viral_elements": [],
        "editing_points": "",
        "visual_style": "",
        "detected_elements": [],
        "audio_style_guess": "",
        "estimated_audience": "",
        "grounding_search_query": "",
        "clip_category": "미분류",
        "clip_confidence": 0.0,
    }
