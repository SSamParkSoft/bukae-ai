from __future__ import annotations

import math
from pathlib import Path
from time import perf_counter
from typing import Any


VISUAL_MOTION_ANALYSIS_VERSION = "visual_motion_analysis.v1"
DEFAULT_MAX_TOTAL_FRAMES = 40


def build_visual_motion_analysis(
    *,
    local_video_path: Path | None,
    scenes: list[dict[str, Any]],
    duration_sec: float | None,
    max_total_frames: int = DEFAULT_MAX_TOTAL_FRAMES,
) -> dict[str, Any]:
    """Build compact scene-level motion/directing signals for generation prompts.

    This intentionally stores no raw landmarks. MediaPipe/OpenCV are imported
    lazily so local unit tests and non-vision environments can still run.
    """

    started_at = perf_counter()
    normalized_scenes = _normalize_scenes(scenes, duration_sec=duration_sec)
    if not normalized_scenes:
        return _empty_result("no_scenes", latency_ms=_elapsed_ms(started_at))
    if local_video_path is None or not Path(local_video_path).exists():
        return _empty_result("source_video_unavailable", scenes=normalized_scenes, latency_ms=_elapsed_ms(started_at))

    try:
        import cv2  # type: ignore
    except Exception as exc:  # pragma: no cover - depends on runtime image
        return _empty_result(
            "opencv_unavailable",
            scenes=normalized_scenes,
            latency_ms=_elapsed_ms(started_at),
            error_type=type(exc).__name__,
        )

    mediapipe_bundle = _load_mediapipe_bundle()
    if mediapipe_bundle is None:
        return _empty_result("mediapipe_unavailable", scenes=normalized_scenes, latency_ms=_elapsed_ms(started_at))

    capture = cv2.VideoCapture(str(local_video_path))
    if not capture.isOpened():
        return _empty_result("video_open_failed", scenes=normalized_scenes, latency_ms=_elapsed_ms(started_at))

    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    sampled_budget = max(1, int(max_total_frames or DEFAULT_MAX_TOTAL_FRAMES))
    sample_plan = _build_sample_plan(normalized_scenes, max_total_frames=sampled_budget)
    scene_results: list[dict[str, Any]] = []
    total_sampled = 0

    face_mesh = mediapipe_bundle["face_mesh"]
    hands = mediapipe_bundle["hands"]
    pose = mediapipe_bundle["pose"]

    try:
        with face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1, refine_landmarks=True) as face_detector, \
            hands.Hands(static_image_mode=True, max_num_hands=2) as hand_detector, \
            pose.Pose(static_image_mode=True) as pose_detector:
            for scene in normalized_scenes:
                samples = sample_plan.get(int(scene["scene_number"]), [])
                frame_observations: list[dict[str, Any]] = []
                previous_gray = None
                for sample_time in samples:
                    frame = _read_frame_at(capture, sample_time, fps=fps, frame_count=frame_count, cv2=cv2)
                    if frame is None:
                        continue
                    total_sampled += 1
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    motion_delta = _motion_delta(previous_gray, gray, cv2=cv2)
                    previous_gray = gray
                    frame_observations.append(
                        _analyze_frame(
                            rgb,
                            face_detector=face_detector,
                            hand_detector=hand_detector,
                            pose_detector=pose_detector,
                            motion_delta=motion_delta,
                        )
                    )
                scene_results.append(_summarize_scene(scene, frame_observations))
    finally:
        capture.release()

    return {
        "version": VISUAL_MOTION_ANALYSIS_VERSION,
        "status": "analyzed",
        "source": "opencv_mediapipe_representative_frames",
        "sampled_frame_count": total_sampled,
        "max_sampled_frame_count": sampled_budget,
        "latency_ms": _elapsed_ms(started_at),
        "scenes": scene_results,
    }


def compact_visual_motion_beats(value: Any, *, max_scenes: int = 10) -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return []
    beats = []
    for scene in list(value.get("scenes") or [])[:max_scenes]:
        if not isinstance(scene, dict):
            continue
        beats.append(
            {
                "scene_number": scene.get("scene_number"),
                "time_range": _format_time_range(scene.get("start_time_sec"), scene.get("end_time_sec")),
                "composition": _text(scene.get("composition"), 80),
                "face_direction": _text(scene.get("face_direction"), 80),
                "body_pose": _text(scene.get("body_pose"), 80),
                "hand_activity": _text(scene.get("hand_activity"), 80),
                "expression_hint": _text(scene.get("expression_hint"), 100),
                "motion_level": _text(scene.get("motion_level"), 60),
            }
        )
    return beats


def _load_mediapipe_bundle() -> dict[str, Any] | None:
    try:
        import mediapipe as mp  # type: ignore
    except Exception:  # pragma: no cover - depends on runtime image
        return None
    return {
        "face_mesh": mp.solutions.face_mesh,
        "hands": mp.solutions.hands,
        "pose": mp.solutions.pose,
    }


def _normalize_scenes(scenes: list[dict[str, Any]], *, duration_sec: float | None) -> list[dict[str, Any]]:
    normalized = []
    cursor = 0.0
    for index, scene in enumerate(list(scenes or []), start=1):
        if not isinstance(scene, dict):
            continue
        start = _float(scene.get("start_time_sec"), cursor)
        end = _float(scene.get("end_time_sec"), start + _float(scene.get("duration_sec"), 0.0))
        if end <= start:
            end = start + max(0.5, _float(scene.get("duration_sec"), 1.0))
        if duration_sec and duration_sec > 0:
            start = min(max(0.0, start), float(duration_sec))
            end = min(max(start, end), float(duration_sec))
        normalized.append(
            {
                "scene_number": int(_float(scene.get("scene_number"), index) or index),
                "start_time_sec": round(start, 3),
                "end_time_sec": round(end, 3),
                "duration_sec": round(max(0.0, end - start), 3),
            }
        )
        cursor = end
    return normalized


def _build_sample_plan(scenes: list[dict[str, Any]], *, max_total_frames: int) -> dict[int, list[float]]:
    scene_count = max(1, len(scenes))
    base_per_scene = max(1, min(5, max_total_frames // scene_count))
    plan: dict[int, list[float]] = {}
    remaining = max_total_frames
    for scene in scenes:
        if remaining <= 0:
            plan[int(scene["scene_number"])] = []
            continue
        duration = float(scene.get("duration_sec") or 0.0)
        sample_count = 5 if duration >= 8.0 and base_per_scene >= 5 else min(3, base_per_scene)
        sample_count = max(1, min(sample_count, remaining))
        ratios = [0.5] if sample_count == 1 else ([0.2, 0.5, 0.8] if sample_count <= 3 else [0.15, 0.35, 0.5, 0.65, 0.85])
        start = float(scene["start_time_sec"])
        end = float(scene["end_time_sec"])
        plan[int(scene["scene_number"])] = [round(start + max(0.0, end - start) * ratio, 3) for ratio in ratios[:sample_count]]
        remaining -= sample_count
    return plan


def _read_frame_at(capture: Any, timestamp_sec: float, *, fps: float, frame_count: int, cv2: Any) -> Any | None:
    if fps > 0:
        frame_index = int(max(0, min(frame_count - 1 if frame_count > 0 else math.inf, round(timestamp_sec * fps))))
        capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
    else:
        capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, timestamp_sec) * 1000.0)
    ok, frame = capture.read()
    return frame if ok else None


def _motion_delta(previous_gray: Any, gray: Any, *, cv2: Any) -> float:
    if previous_gray is None:
        return 0.0
    try:
        diff = cv2.absdiff(previous_gray, gray)
        return float(diff.mean())
    except Exception:
        return 0.0


def _analyze_frame(
    rgb: Any,
    *,
    face_detector: Any,
    hand_detector: Any,
    pose_detector: Any,
    motion_delta: float,
) -> dict[str, Any]:
    face_result = face_detector.process(rgb)
    hand_result = hand_detector.process(rgb)
    pose_result = pose_detector.process(rgb)
    face_landmarks = list(getattr(face_result, "multi_face_landmarks", None) or [])
    hand_landmarks = list(getattr(hand_result, "multi_hand_landmarks", None) or [])
    pose_landmarks = getattr(getattr(pose_result, "pose_landmarks", None), "landmark", None)
    return {
        "has_face": bool(face_landmarks),
        "has_hands": bool(hand_landmarks),
        "hand_count": len(hand_landmarks),
        "face_direction": _face_direction(face_landmarks[0]) if face_landmarks else "",
        "expression_hint": _expression_hint(face_landmarks[0]) if face_landmarks else "",
        "body_pose": _body_pose(pose_landmarks),
        "composition": _composition(face_landmarks[0] if face_landmarks else None, pose_landmarks),
        "motion_delta": motion_delta,
    }


def _summarize_scene(scene: dict[str, Any], observations: list[dict[str, Any]]) -> dict[str, Any]:
    hand_counts = [int(obs.get("hand_count") or 0) for obs in observations]
    motion_values = [float(obs.get("motion_delta") or 0.0) for obs in observations]
    result = {
        "scene_number": scene["scene_number"],
        "start_time_sec": scene["start_time_sec"],
        "end_time_sec": scene["end_time_sec"],
        "sampled_frame_count": len(observations),
        "composition": _mode_text([obs.get("composition") for obs in observations], "구도 관찰 제한"),
        "face_direction": _mode_text([obs.get("face_direction") for obs in observations], "얼굴 방향 관찰 제한"),
        "body_pose": _mode_text([obs.get("body_pose") for obs in observations], "몸 방향 관찰 제한"),
        "hand_activity": _hand_activity(hand_counts),
        "expression_hint": _mode_text([obs.get("expression_hint") for obs in observations], "표정 관찰 제한"),
        "motion_level": _motion_level(motion_values),
    }
    return result


def _face_direction(face_landmarks: Any) -> str:
    landmarks = getattr(face_landmarks, "landmark", [])
    if len(landmarks) <= 454:
        return ""
    nose_x = float(landmarks[1].x)
    left_x = float(landmarks[234].x)
    right_x = float(landmarks[454].x)
    center = (left_x + right_x) / 2
    width = max(0.001, abs(right_x - left_x))
    offset = (nose_x - center) / width
    if offset > 0.08:
        return "오른쪽을 향함"
    if offset < -0.08:
        return "왼쪽을 향함"
    return "정면에 가까움"


def _expression_hint(face_landmarks: Any) -> str:
    landmarks = getattr(face_landmarks, "landmark", [])
    if len(landmarks) <= 14:
        return ""
    mouth_open = abs(float(landmarks[13].y) - float(landmarks[14].y))
    if mouth_open > 0.035:
        return "말하거나 반응하는 입모양"
    return "표정 변화가 작음"


def _body_pose(pose_landmarks: Any) -> str:
    if not pose_landmarks or len(pose_landmarks) <= 16:
        return ""
    left_shoulder = pose_landmarks[11]
    right_shoulder = pose_landmarks[12]
    left_wrist = pose_landmarks[15]
    right_wrist = pose_landmarks[16]
    if _visible(left_wrist) and _visible(right_wrist):
        if float(left_wrist.x) > float(right_shoulder.x) and float(right_wrist.x) < float(left_shoulder.x):
            return "팔을 교차하거나 팔짱에 가까움"
    shoulder_span = abs(float(left_shoulder.x) - float(right_shoulder.x))
    if shoulder_span > 0.18:
        return "상반신 정면에 가까움"
    return "상반신 측면 또는 각도 있음"


def _composition(face_landmarks: Any, pose_landmarks: Any) -> str:
    if face_landmarks is not None:
        xs = [float(item.x) for item in getattr(face_landmarks, "landmark", [])]
        ys = [float(item.y) for item in getattr(face_landmarks, "landmark", [])]
        if xs and ys:
            face_height = max(ys) - min(ys)
            center_x = (max(xs) + min(xs)) / 2
            size = "클로즈업" if face_height > 0.28 else "상반신 바스트샷"
            if center_x < 0.42:
                return f"좌측 배치 {size}"
            if center_x > 0.58:
                return f"우측 배치 {size}"
            return f"중앙 배치 {size}"
    if pose_landmarks:
        return "인물 중심 구도"
    return ""


def _hand_activity(hand_counts: list[int]) -> str:
    if not hand_counts:
        return "손동작 관찰 제한"
    avg = sum(hand_counts) / len(hand_counts)
    if avg >= 1.5:
        return "손 노출과 제스처가 뚜렷함"
    if avg >= 0.5:
        return "손동작이 일부 보임"
    return "손동작 낮음"


def _motion_level(values: list[float]) -> str:
    if not values:
        return "움직임 관찰 제한"
    avg = sum(values) / len(values)
    if avg >= 18:
        return "움직임 높음"
    if avg >= 7:
        return "움직임 보통"
    return "움직임 낮음"


def _mode_text(values: list[Any], fallback: str) -> str:
    counts: dict[str, int] = {}
    for value in values:
        text = str(value or "").strip()
        if text:
            counts[text] = counts.get(text, 0) + 1
    if not counts:
        return fallback
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def _empty_result(
    status: str,
    *,
    scenes: list[dict[str, Any]] | None = None,
    latency_ms: int = 0,
    error_type: str = "",
) -> dict[str, Any]:
    return {
        "version": VISUAL_MOTION_ANALYSIS_VERSION,
        "status": status,
        "source": "opencv_mediapipe_representative_frames",
        "sampled_frame_count": 0,
        "max_sampled_frame_count": DEFAULT_MAX_TOTAL_FRAMES,
        "latency_ms": latency_ms,
        **({"error_type": error_type} if error_type else {}),
        "scenes": [
            {
                "scene_number": scene["scene_number"],
                "start_time_sec": scene["start_time_sec"],
                "end_time_sec": scene["end_time_sec"],
                "sampled_frame_count": 0,
                "composition": "구도 관찰 제한",
                "face_direction": "얼굴 방향 관찰 제한",
                "body_pose": "몸 방향 관찰 제한",
                "hand_activity": "손동작 관찰 제한",
                "expression_hint": "표정 관찰 제한",
                "motion_level": "움직임 관찰 제한",
            }
            for scene in list(scenes or [])
        ],
    }


def _format_time_range(start: Any, end: Any) -> str:
    return f"{round(_float(start, 0.0), 2)}-{round(_float(end, 0.0), 2)}"


def _visible(landmark: Any) -> bool:
    return float(getattr(landmark, "visibility", 1.0) or 0.0) >= 0.5


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _elapsed_ms(started_at: float) -> int:
    return int((perf_counter() - started_at) * 1000)
