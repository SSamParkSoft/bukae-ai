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
    normalized_words = [
        word
        for word in words
        if isinstance(word, dict)
        and _number(word.get("start_time_sec")) is not None
        and _number(word.get("end_time_sec")) is not None
    ]
    normalized_words.sort(
        key=lambda item: (
            _number(item.get("start_time_sec")) or 0.0,
            _number(item.get("end_time_sec")) or 0.0,
        )
    )
    for index, word in enumerate(normalized_words):
        if not isinstance(word, dict):
            continue
        text = str(word.get("text") or "").strip()
        word_end = _number(word.get("end_time_sec"))
        if word_end is None or word_end < start or word_end > end:
            continue
        if _is_sentence_end(text):
            next_speech_start = _next_speech_start_sec(normalized_words, index)
            safe_cut = _safe_cut_after_sentence_end(word_end, next_speech_start)
            candidates.append(
                {
                    "time_sec": round(word_end, 3),
                    "safe_cut_sec": round(safe_cut, 3),
                    **(
                        {"next_speech_start_sec": round(next_speech_start, 3)}
                        if next_speech_start is not None
                        else {}
                    ),
                    "padding_sec": round(max(0.0, safe_cut - word_end), 3),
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


def safe_cut_for_boundary(
    candidates: list[dict[str, Any]],
    *,
    selected_boundary_sec: float,
    hard_end_sec: float,
) -> float:
    matched = boundary_candidate_for_selection(selected_boundary_sec, candidates)
    if matched is None:
        return min(float(selected_boundary_sec), float(hard_end_sec))
    safe_cut = _number(matched.get("safe_cut_sec"))
    if safe_cut is None:
        safe_cut = _number(matched.get("time_sec"))
    if safe_cut is None:
        safe_cut = float(selected_boundary_sec)
    return min(float(safe_cut), float(hard_end_sec))


def boundary_candidate_for_selection(
    selected_boundary_sec: float,
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    selected = float(selected_boundary_sec)
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        candidate_time = _number(candidate.get("time_sec"))
        if candidate_time is not None and abs(selected - candidate_time) <= 0.15:
            return candidate
    return None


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


def _next_speech_start_sec(words: list[dict[str, Any]], index: int) -> float | None:
    for next_word in words[index + 1 :]:
        start = _number(next_word.get("start_time_sec"))
        if start is not None:
            return start
    return None


def _safe_cut_after_sentence_end(sentence_end_sec: float, next_speech_start_sec: float | None) -> float:
    sentence_end = float(sentence_end_sec)
    if next_speech_start_sec is None:
        return sentence_end + 0.3
    next_start = float(next_speech_start_sec)
    gap = next_start - sentence_end
    if gap <= 0:
        return sentence_end
    if gap >= 0.5:
        desired = sentence_end + 0.3
    elif gap >= 0.25:
        desired = sentence_end + gap * 0.6
    else:
        desired = sentence_end + 0.15
    return max(sentence_end, min(desired, next_start - 0.03))


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
