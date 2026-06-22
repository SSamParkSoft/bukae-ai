from __future__ import annotations

from typing import Any

_SENTENCE_ENDINGS = ("다.", "요.", "죠.", "니다.", "습니다.", "세요.", "다!", "요!", "죠!", "니다!", "습니다!", "세요!")


def build_transcript_boundary_candidates(
    words: list[dict[str, Any]],
    *,
    target_sec: float,
    search_window_sec: float = 4.0,
) -> list[dict[str, Any]]:
    """Build timing-only chunk boundary candidates from FW word timestamps."""
    target = float(target_sec)
    window = max(0.0, float(search_window_sec))
    start = target - window
    end = target + window
    candidates: list[dict[str, Any]] = []
    for word in words:
        if not isinstance(word, dict):
            continue
        text = str(word.get("text") or "").strip()
        word_end = _number(word.get("end_time_sec"))
        if word_end is None or word_end < start or word_end > end:
            continue
        if _is_sentence_end(text):
            candidates.append(
                {
                    "time_sec": round(word_end, 3),
                    "distance_to_target_sec": round(abs(word_end - target), 3),
                    "reason": "speech_sentence_end",
                    "source": "faster_whisper_timing",
                }
            )
    candidates.sort(key=lambda item: (item["distance_to_target_sec"], item["time_sec"]))
    return candidates


def fallback_transcript_boundary(
    candidates: list[dict[str, Any]],
    *,
    target_sec: float,
    hard_end_sec: float,
) -> float:
    if candidates:
        return float(candidates[0]["time_sec"])
    return min(float(target_sec), float(hard_end_sec))


def build_chunk_ranges_from_boundaries(
    *,
    duration_sec: float,
    selected_boundaries: list[float],
) -> list[tuple[float, float]]:
    duration = max(0.0, float(duration_sec))
    boundaries = [0.0]
    boundaries.extend(float(value) for value in selected_boundaries if 0.0 < float(value) < duration)
    boundaries.append(duration)
    normalized = sorted(set(round(value, 3) for value in boundaries))
    return [
        (normalized[index], normalized[index + 1])
        for index in range(len(normalized) - 1)
        if normalized[index + 1] > normalized[index]
    ]


def previous_tail_from_chunk_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    speech_segments = [
        segment
        for segment in (payload or {}).get("segments") or []
        if isinstance(segment, dict)
        and str(segment.get("type") or "").upper() == "SPEECH"
        and str(segment.get("text") or "").strip()
    ]
    if not speech_segments:
        return None
    segment = speech_segments[-1]
    return {
        "text": str(segment.get("text") or "").strip(),
        "source": "previous_chunk_llm_narration",
        "start_time_sec": segment.get("start_time_sec"),
        "end_time_sec": segment.get("end_time_sec"),
    }


def _is_sentence_end(text: str) -> bool:
    return any(text.endswith(ending) for ending in _SENTENCE_ENDINGS)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
