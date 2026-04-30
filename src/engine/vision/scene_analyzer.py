"""
Vision Engine: Scene Analyzer
=============================
PySceneDetect 라이브러리를 활용하여 원본 영상의 컷(Shot) 전환 지점을 추출하는 모듈입니다.

[비즈니스 요구사항]
- 숏폼 영상(빠른 컷 전환이 특징)에서 화면 전환(Cut) 리듬을 수치화하기 위함.
- 초당 컷 수, 영상의 전체 대비 컷 밀도 등의 13대 지표 중 '시각적 역동성'을 벤치마크하는데 사용됩니다.

[기술 스펙]
- 알고리즘 1: ContentDetector (화소 명도/색상 차이 기반) — 기본 시도, 단계적 임계값 하향
- 알고리즘 2: AdaptiveDetector (프레임 통계 기반 자동조정) — ContentDetector 전부 실패 시 최후 수단
- 게임 영상/스크린레코딩처럼 색상 변화가 점진적인 영상은 낮은 임계값이 필요하므로
  단계적 Adaptive Fallback 방식을 사용합니다.
"""
import os
from typing import List, Dict, Any

from scenedetect import detect, ContentDetector, AdaptiveDetector

from src.utils.runtime_logger import logger

# 단계적 임계값 목록 (높은 값부터 시작해 컷 감지 실패 시 점진적으로 낮춤)
# 27.0: 일반 영상 기본값 / 18.0: 게임 UI처럼 점진적 전환 / 12.0: 스크린레코딩 / 8.0: 최후 민감값
_CONTENT_DETECTOR_THRESHOLDS = [27.0, 18.0, 12.0, 8.0]


def analyze_scenes(video_path: str, threshold: float = 27.0) -> List[Dict[str, Any]]:
    return analyze_scenes_with_trace(video_path=video_path, threshold=threshold)["cuts"]


def analyze_scenes_with_trace(
    video_path: str,
    threshold: float = 27.0,
    fallback_profile: str = "balanced",
) -> Dict[str, Any]:
    """
    주어진 비디오 파일에서 컷 전환 지점(Cut List)을 추출합니다.

    [Adaptive Fallback 전략]
    ContentDetector가 컷을 1개도 감지하지 못하면 임계값을 단계적으로 낮춰 재시도합니다.
    모든 임계값에서도 실패하면 AdaptiveDetector(통계 기반 자동조정)로 최종 시도합니다.
    이 전략은 게임 스크린레코딩, 단색 배경 영상 등 색상 변화가 적은 영상에서도 동작합니다.

    :param video_path: 분석할 원본 비디오의 로컬 절대 경로 (ex. .mp4)
    :param threshold: ContentDetector 초기 임계값 (단계적 Fallback이 있으므로 시작점 역할만 함)
    :return: cuts와 trace를 포함한 딕셔너리
    :raises FileNotFoundError: 비디오 파일이 시스템에 존재하지 않을 경우
    """
    if not os.path.exists(video_path):
        logger.error(f"[SceneAnalyzer] 대상 파일을 찾을 수 없습니다: {video_path}")
        raise FileNotFoundError(f"비디오 파일 유실됨: {video_path}")

    logger.info(f"[SceneAnalyzer] 컷 전환(Scene Detection) 분석 시작 → {video_path}")

    try:
        profile = _normalize_fallback_profile(fallback_profile)
        thresholds_to_try = _content_thresholds_for_profile(
            threshold=threshold,
            fallback_profile=profile,
        )
        use_adaptive_fallback = profile != "content-only"

        scene_list = []
        used_threshold = None
        used_algorithm = ""
        attempts: list[dict[str, Any]] = []

        for current_threshold in thresholds_to_try:
            logger.info(f"[SceneAnalyzer] ContentDetector 시도 (Threshold: {current_threshold})")
            candidate = detect(video_path, ContentDetector(threshold=current_threshold))
            accepted = len(candidate) >= 2
            attempts.append(
                {
                    "algorithm": "ContentDetector",
                    "threshold": current_threshold,
                    "scene_count": len(candidate),
                    "accepted": accepted,
                }
            )

            # 씬이 1개인 경우는 컷 전환이 없는 것이므로 최소 2씬(=1컷) 이상이어야 유효
            if accepted:
                scene_list = candidate
                used_threshold = current_threshold
                used_algorithm = "ContentDetector"
                logger.info(
                    f"[SceneAnalyzer] ContentDetector(threshold={current_threshold})로 "
                    f"{len(candidate)}씬 감지 성공 ✅"
                )
                break
            else:
                logger.warning(
                    f"[SceneAnalyzer] ContentDetector(threshold={current_threshold})에서 "
                    f"{len(candidate)}씬 감지 → 임계값 낮춰 재시도..."
                )

        # 2단계: ContentDetector 전 단계 실패 시 AdaptiveDetector로 최후 시도
        if len(scene_list) < 2 and use_adaptive_fallback:
            logger.warning(
                "[SceneAnalyzer] ContentDetector 전 단계 실패 → "
                "AdaptiveDetector(통계 기반 자동조정)로 최후 시도"
            )
            scene_list = detect(video_path, AdaptiveDetector())
            used_threshold = "AdaptiveDetector"
            used_algorithm = "AdaptiveDetector"
            attempts.append(
                {
                    "algorithm": "AdaptiveDetector",
                    "threshold": "",
                    "scene_count": len(scene_list),
                    "accepted": len(scene_list) >= 2,
                }
            )
            logger.info(
                f"[SceneAnalyzer] AdaptiveDetector 결과: {len(scene_list)}씬 감지"
            )

        # 3단계: 결과 포맷팅
        result: List[Dict[str, Any]] = []
        for i, scene in enumerate(scene_list):
            start_tc, end_tc = scene[0], scene[1]
            start_sec = start_tc.get_seconds()
            end_sec = end_tc.get_seconds()

            result.append({
                "cut_index": i + 1,
                "start_time_sec": round(start_sec, 3),
                "end_time_sec": round(end_sec, 3),
                "duration_sec": round(end_sec - start_sec, 3)
            })

        trace = {
            "profile": profile,
            "attempt_count": len(attempts),
            "attempts": attempts,
            "selected_algorithm": used_algorithm or "none",
            "selected_threshold": used_threshold,
            "fallback_attempt_count": max(0, len(attempts) - 1),
            "cut_count": len(result),
            "scene_count": len(scene_list),
        }
        logger.info(
            f"[SceneAnalyzer] 총 {len(result)}개의 컷 분할 검출 완료 "
            f"(profile={profile}, algorithm={trace['selected_algorithm']}, threshold={used_threshold}, "
            f"attempts={trace['attempt_count']})"
        )
        return {"cuts": result, "trace": trace}

    except Exception as e:
        logger.error(f"[SceneAnalyzer] PySceneDetect 실행 중 런타임 에러 발생: {e}")
        raise e


def _normalize_fallback_profile(raw_profile: str) -> str:
    profile = str(raw_profile or "balanced").strip().lower().replace("_", "-")
    aliases = {
        "fast": "short",
        "lite": "short",
        "default": "balanced",
        "quality": "exhaustive",
    }
    profile = aliases.get(profile, profile)
    if profile not in {"short", "balanced", "exhaustive", "content-only"}:
        logger.warning(f"[SceneAnalyzer] unknown fallback profile={raw_profile}; falling back to balanced")
        return "balanced"
    return profile


def _content_thresholds_for_profile(*, threshold: float, fallback_profile: str) -> list[float]:
    profile = _normalize_fallback_profile(fallback_profile)
    if profile == "short":
        base = [threshold, 18.0]
    elif profile == "content-only":
        base = [threshold, 18.0, 12.0]
    else:
        base = _CONTENT_DETECTOR_THRESHOLDS
    if profile == "exhaustive":
        base = [threshold] + [t for t in _CONTENT_DETECTOR_THRESHOLDS if t != threshold]
    ordered: list[float] = []
    for value in base:
        normalized = float(value)
        if normalized not in ordered:
            ordered.append(normalized)
    return ordered
