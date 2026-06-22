from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate
from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.settings import settings


@dataclass(frozen=True)
class TranscriptChunkInput:
    index: int
    start_time_sec: float
    end_time_sec: float
    video_input: GeminiVideoInputCandidate
    prompt_start_time_sec: float
    prompt_end_time_sec: float
    clipped: bool


@dataclass(frozen=True)
class TranscriptChunkInputPlan:
    inputs: list[TranscriptChunkInput]
    cleanup_dir: Path | None = None

    def cleanup(self) -> None:
        if self.cleanup_dir is not None:
            shutil.rmtree(self.cleanup_dir, ignore_errors=True)


class TranscriptChunkInputBuilder:
    def chunk_ranges(self, duration_sec: float | None) -> list[tuple[float, float]]:
        if not bool(settings.benchmark_transcript_extraction_chunked_enabled):
            return [(0.0, float(duration_sec or 0.0))]
        duration = float(duration_sec or 0.0)
        chunk_seconds = max(5.0, float(settings.benchmark_transcript_extraction_chunk_seconds or 20.0))
        overlap_seconds = max(0.0, float(settings.benchmark_transcript_extraction_chunk_overlap_seconds or 0.0))
        overlap_seconds = min(overlap_seconds, chunk_seconds / 2)
        if duration <= 0 or duration <= chunk_seconds:
            return [(0.0, duration)]

        ranges: list[tuple[float, float]] = []
        step = max(1.0, chunk_seconds - overlap_seconds)
        start = 0.0
        while start < duration:
            end = min(duration, start + chunk_seconds)
            ranges.append((round(start, 3), round(end, 3)))
            if end >= duration:
                break
            start += step
        return ranges

    def build(
        self,
        *,
        prepared_source: PreparedBenchmarkSource | None,
        fallback_video_input: GeminiVideoInputCandidate,
        chunk_ranges: list[tuple[float, float]],
        duration_sec: float | None,
        project_id: str,
        benchmark_submission_id: str,
        clip_dir_name: str = "transcript_clips",
    ) -> TranscriptChunkInputPlan:
        if not self._should_use_local_clips(prepared_source=prepared_source, duration_sec=duration_sec):
            return TranscriptChunkInputPlan(
                inputs=[
                    TranscriptChunkInput(
                        index=index,
                        start_time_sec=start,
                        end_time_sec=end,
                        video_input=fallback_video_input,
                        prompt_start_time_sec=start,
                        prompt_end_time_sec=end,
                        clipped=False,
                    )
                    for index, (start, end) in enumerate(chunk_ranges, 1)
                ]
            )

        assert prepared_source is not None and prepared_source.local_path is not None
        clip_dir = self._clip_dir(
            prepared_source=prepared_source,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            clip_dir_name=clip_dir_name,
        )
        if clip_dir.exists():
            shutil.rmtree(clip_dir, ignore_errors=True)
        clip_dir.mkdir(parents=True, exist_ok=True)

        try:
            inputs = []
            for index, (start, end) in enumerate(chunk_ranges, 1):
                clip_path = self._create_clip(
                    source_path=prepared_source.local_path,
                    output_dir=clip_dir,
                    index=index,
                    start_time_sec=start,
                    end_time_sec=end,
                )
                inputs.append(
                    TranscriptChunkInput(
                        index=index,
                        start_time_sec=start,
                        end_time_sec=end,
                        video_input=GeminiVideoInputCandidate(
                            method="inline_clip_data",
                            mime_type="video/mp4",
                            local_path=clip_path,
                            fps=fallback_video_input.fps,
                        ),
                        prompt_start_time_sec=0.0,
                        prompt_end_time_sec=round(max(0.0, end - start), 3),
                        clipped=True,
                    )
                )
            return TranscriptChunkInputPlan(inputs=inputs, cleanup_dir=clip_dir)
        except Exception:
            shutil.rmtree(clip_dir, ignore_errors=True)
            raise

    def _should_use_local_clips(
        self,
        *,
        prepared_source: PreparedBenchmarkSource | None,
        duration_sec: float | None,
    ) -> bool:
        if prepared_source is None or prepared_source.local_path is None:
            return False
        threshold = max(0.0, float(settings.benchmark_transcript_extraction_clip_min_duration_seconds or 0.0))
        return float(duration_sec or 0.0) >= threshold

    def _clip_dir(
        self,
        *,
        prepared_source: PreparedBenchmarkSource,
        project_id: str,
        benchmark_submission_id: str,
        clip_dir_name: str,
    ) -> Path:
        base_dir = prepared_source.cleanup_dir or Path("temp") / "benchmark_sources" / project_id / benchmark_submission_id
        return Path(base_dir) / clip_dir_name

    def _create_clip(
        self,
        *,
        source_path: Path,
        output_dir: Path,
        index: int,
        start_time_sec: float,
        end_time_sec: float,
    ) -> Path:
        output_path = output_dir / (
            f"transcript_chunk_{index:03d}_{int(start_time_sec * 1000):08d}_{int(end_time_sec * 1000):08d}.mp4"
        )
        duration_sec = max(0.1, float(end_time_sec) - float(start_time_sec))
        command = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{float(start_time_sec):.3f}",
            "-i",
            str(source_path),
            "-t",
            f"{duration_sec:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            "scale='if(gt(ih,720),-2,iw)':'if(gt(ih,720),720,ih)'",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=max(1.0, float(settings.benchmark_transcript_extraction_clip_timeout_seconds or 30.0)),
            )
        except FileNotFoundError as exc:
            raise RuntimeError("ffmpeg is required to create benchmark transcript clips") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("ffmpeg timed out while creating benchmark transcript clip") from exc
        except subprocess.CalledProcessError as exc:
            stderr = str(exc.stderr or "").strip()
            raise RuntimeError(f"ffmpeg failed to create benchmark transcript clip: {stderr[:240]}") from exc
        if not output_path.exists() or output_path.stat().st_size <= 0:
            raise RuntimeError("ffmpeg did not produce benchmark transcript clip")
        return output_path
