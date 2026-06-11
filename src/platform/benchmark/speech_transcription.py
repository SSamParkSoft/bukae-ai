from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.platform.benchmark.transcript_extraction import normalize_benchmark_transcript_payload
from src.utils.settings import settings


class BenchmarkSpeechTranscriptionError(RuntimeError):
    pass


def is_faster_whisper_enabled() -> bool:
    provider = str(settings.benchmark_speech_transcription_provider or "").strip().lower().replace("-", "_")
    return provider == "faster_whisper"


def transcribe_benchmark_speech_with_faster_whisper(video_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if not video_path.exists():
        raise BenchmarkSpeechTranscriptionError(f"benchmark source video does not exist: {video_path}")

    started_at = time.perf_counter()
    model_name = str(settings.benchmark_faster_whisper_model_name or "large-v3").strip() or "large-v3"
    device = str(settings.benchmark_faster_whisper_device or "cuda").strip() or "cuda"
    compute_type = str(settings.benchmark_faster_whisper_compute_type or "float16").strip() or "float16"
    beam_size = max(1, int(settings.benchmark_faster_whisper_beam_size or 5))
    batch_size = max(1, int(settings.benchmark_faster_whisper_batch_size or 1))
    vad_filter = bool(settings.benchmark_faster_whisper_vad_filter)

    try:
        model = _faster_whisper_model(model_name, device, compute_type)
        segments_iter, info = _transcribe(
            model=model,
            video_path=video_path,
            beam_size=beam_size,
            batch_size=batch_size,
            vad_filter=vad_filter,
        )
        raw_segments = list(segments_iter)
    except Exception as exc:
        raise BenchmarkSpeechTranscriptionError(str(exc)) from exc

    segments = []
    for segment in raw_segments:
        segments.extend(_segments_from_faster_whisper_segment(segment))
    for index, segment in enumerate(segments, 1):
        segment["index"] = index

    language = str(getattr(info, "language", "") or "").strip() or "ko"
    payload = normalize_benchmark_transcript_payload(
        {
            "version": "benchmark_transcript.v2",
            "language": language,
            "segments": segments,
        }
    )
    trace = {
        "enabled": True,
        "provider": "faster_whisper",
        "status": "success",
        "model": model_name,
        "device": device,
        "compute_type": compute_type,
        "beam_size": beam_size,
        "batch_size": batch_size,
        "vad_filter": vad_filter,
        "language": language,
        "segment_count": len(segments),
        "faster_whisper_segment_count": len(segments),
        "faster_whisper_segments": [dict(segment) for segment in segments],
        "word_timestamp_segments": any(str(segment.get("notes") or "") == "faster-whisper-word" for segment in segments),
        "latency_ms": int((time.perf_counter() - started_at) * 1000),
    }
    return payload, trace


def _segments_from_faster_whisper_segment(segment: Any) -> list[dict[str, Any]]:
    word_segments = _word_segments_from_faster_whisper_segment(segment)
    if word_segments:
        return word_segments
    text = str(getattr(segment, "text", "") or "").strip()
    if not text:
        return []
    return [
        {
            "index": 0,
            "start_time_sec": round(float(getattr(segment, "start", 0.0) or 0.0), 3),
            "end_time_sec": round(float(getattr(segment, "end", 0.0) or 0.0), 3),
            "type": "SPEECH",
            "text": text,
            "confidence": "OBSERVED",
            "notes": "faster-whisper",
        }
    ]


def _word_segments_from_faster_whisper_segment(segment: Any) -> list[dict[str, Any]]:
    words = list(getattr(segment, "words", None) or [])
    output = []
    for word in words:
        text = str(getattr(word, "word", "") or "").strip()
        start = getattr(word, "start", None)
        end = getattr(word, "end", None)
        if not text or start is None or end is None:
            continue
        start_sec = float(start)
        end_sec = float(end)
        if end_sec <= start_sec:
            continue
        output.append(
            {
                "index": 0,
                "start_time_sec": round(start_sec, 3),
                "end_time_sec": round(end_sec, 3),
                "type": "SPEECH",
                "text": text,
                "confidence": "OBSERVED",
                "notes": "faster-whisper-word",
            }
        )
    return output


@lru_cache(maxsize=4)
def _faster_whisper_model(model_name: str, device: str, compute_type: str) -> Any:
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        raise BenchmarkSpeechTranscriptionError("faster-whisper is not installed") from exc
    return WhisperModel(model_name, device=device, compute_type=compute_type)


def _transcribe(
    *,
    model: Any,
    video_path: Path,
    beam_size: int,
    batch_size: int,
    vad_filter: bool,
) -> tuple[Any, Any]:
    if batch_size > 1:
        try:
            from faster_whisper import BatchedInferencePipeline

            batched_model = BatchedInferencePipeline(model=model)
            return batched_model.transcribe(
                str(video_path),
                batch_size=batch_size,
                vad_filter=vad_filter,
                beam_size=beam_size,
                word_timestamps=True,
            )
        except TypeError:
            pass
    return model.transcribe(
        str(video_path),
        vad_filter=vad_filter,
        beam_size=beam_size,
        word_timestamps=True,
    )
