from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TranscriptRetryRange:
    parent_chunk_index: int
    subchunk_index: int
    start_time_sec: float
    end_time_sec: float
    retry_depth: int
    parent_start_time_sec: float
    parent_end_time_sec: float

    @property
    def duration_sec(self) -> float:
        return max(0.0, self.end_time_sec - self.start_time_sec)

    def order_key(self) -> tuple[float, float, int, int, int]:
        return (
            round(self.start_time_sec, 3),
            round(self.end_time_sec, 3),
            int(self.parent_chunk_index),
            int(self.subchunk_index),
            int(self.retry_depth),
        )


def build_retry_subranges(
    *,
    parent_chunk_index: int,
    start_time_sec: float,
    end_time_sec: float,
    retry_depth: int,
    target_subrange_seconds: float,
) -> list[TranscriptRetryRange]:
    start = round(float(start_time_sec), 3)
    end = round(max(start, float(end_time_sec)), 3)
    target = max(1.0, float(target_subrange_seconds or 0.0))
    if end <= start:
        return []

    result: list[TranscriptRetryRange] = []
    current = start
    subchunk_index = 1
    while current < end:
        subrange_end = round(min(end, current + target), 3)
        result.append(
            TranscriptRetryRange(
                parent_chunk_index=int(parent_chunk_index),
                subchunk_index=subchunk_index,
                start_time_sec=round(current, 3),
                end_time_sec=subrange_end,
                retry_depth=int(retry_depth),
                parent_start_time_sec=start,
                parent_end_time_sec=end,
            )
        )
        current = subrange_end
        subchunk_index += 1
    return result


def order_retry_ranges(ranges: list[TranscriptRetryRange]) -> list[TranscriptRetryRange]:
    return sorted(ranges, key=lambda item: item.order_key())
