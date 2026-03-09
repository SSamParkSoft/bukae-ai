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
from src.utils.status_logger import logger


# ---------------------------------------------------------------------------
# CLIP 모델 싱글톤 관리 (지연 로딩 — import 시점이 아닌 최초 호출 시점에 VRAM 적재)
# ---------------------------------------------------------------------------
_clip_model = None
_clip_processor = None
_clip_device = "cpu"


def _get_clip_model():
    """CLIP 모델 지연 로딩 싱글톤. 최초 호출 시에만 VRAM에 적재합니다."""
    global _clip_model, _clip_processor, _clip_device
    if _clip_model is None or _clip_processor is None:
        try:
            import torch
            from transformers import CLIPProcessor, CLIPModel

            _clip_device = "cuda" if torch.cuda.is_available() else "cpu"
            logger.info(
                f"[GeminiVisionAnalyzer] CLIP openai/clip-vit-base-patch32 "
                f"모델 로딩 중... (device={_clip_device})"
            )
            _clip_model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(_clip_device)
            _clip_processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
            logger.info("[GeminiVisionAnalyzer] CLIP 모델 로딩 완료 ✅")
        except ImportError as e:
            logger.warning(
                f"[GeminiVisionAnalyzer] transformers 미설치 또는 CLIP 미가용: {e}. "
                "CLIP 분류를 건너뜁니다."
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


def _extract_representative_frames(
    video_path: str,
    max_frames: int = 10,
    interval_sec: float = 3.0,
) -> List[bytes]:
    """
    영상에서 대표 프레임을 추출하고 JPEG bytes 리스트로 반환합니다.

    :param video_path: .mp4 영상 경로
    :param max_frames: 최대 프레임 수 (Gemini 토큰 예산 고려)
    :param interval_sec: 프레임 추출 간격(초)
    :return: 각 프레임의 JPEG 인코딩 bytes 리스트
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

    frame_bytes_list: List[bytes] = []
    frame_idx = 0

    try:
        while len(frame_bytes_list) < max_frames:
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
            frame_bytes_list.append(buf.getvalue())

            frame_idx += frame_interval
            if frame_idx >= total_frames:
                break

    finally:
        cap.release()

    logger.info(
        f"[GeminiVisionAnalyzer] 대표 프레임 {len(frame_bytes_list)}장 추출 완료 "
        f"(영상길이: {total_sec:.1f}초, 간격: {actual_interval:.1f}초)"
    )
    return frame_bytes_list


def _run_clip_classification(frame_bytes_list: List[bytes]) -> Dict[str, Any]:
    """
    추출된 프레임들을 CLIP에 입력하여 콘텐츠 카테고리를 분류합니다.

    :param frame_bytes_list: 대표 프레임의 JPEG bytes 리스트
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
        }

    try:
        import torch

        # 각 프레임의 카테고리 점수를 누적할 배열
        accumulated_scores: Dict[str, float] = {label: 0.0 for label in _CLIP_LABELS}
        processed_count = 0

        for frame_bytes in frame_bytes_list:
            try:
                pil_img = Image.open(io.BytesIO(frame_bytes)).convert("RGB")

                # CLIP 입력 전처리
                inputs = processor(
                    text=_CLIP_TEXTS,
                    images=pil_img,
                    return_tensors="pt",
                    padding=True,
                )
                # GPU로 이동
                inputs = {k: v.to(_clip_device) for k, v in inputs.items()}

                with torch.no_grad():
                    outputs = model(**inputs)
                    # 이미지-텍스트 유사도 점수 (Softmax 적용된 확률)
                    logits_per_image = outputs.logits_per_image
                    probs = logits_per_image.softmax(dim=1)[0].cpu().tolist()

                for label, prob in zip(_CLIP_LABELS, probs):
                    accumulated_scores[label] += prob

                processed_count += 1

            except Exception as frame_e:
                logger.warning(f"[GeminiVisionAnalyzer] CLIP 프레임 처리 중 오류 (건너뜀): {frame_e}")
                continue

        if processed_count == 0:
            return {"clip_category": "미분류", "clip_confidence": 0.0, "clip_scores": {}, "clip_available": True}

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
        }

    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] CLIP 분류 중 오류: {e}")
        return {"clip_category": "미분류", "clip_confidence": 0.0, "clip_scores": {}, "clip_available": True}


def classify_video_with_clip(video_path: str, max_frames: int = 10) -> Dict[str, Any]:
    try:
        frame_bytes_list = _extract_representative_frames(video_path, max_frames=max_frames)
    except Exception as e:
        logger.error(f"[GeminiVisionAnalyzer] CLIP용 프레임 추출 실패: {e}")
        return {"clip_category": "미분류", "clip_confidence": 0.0, "clip_scores": {}, "clip_available": False}

    if not frame_bytes_list:
        return {"clip_category": "미분류", "clip_confidence": 0.0, "clip_scores": {}, "clip_available": False}

    return _run_clip_classification(frame_bytes_list)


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
