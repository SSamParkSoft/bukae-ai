"""
Benchmark source path helpers.

다운로드된 benchmark 원본 비디오의 로컬 경로를 계산한다.
"""

from __future__ import annotations

import os

from src.utils.settings import settings


def build_local_source_video_path(job_id: str) -> str:
    source_dir = os.path.join(settings.temp_dir, "agent_sources")
    os.makedirs(source_dir, exist_ok=True)
    return os.path.join(source_dir, f"{job_id}.mp4")
