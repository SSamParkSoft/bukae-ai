"""
Legacy-free sourcing helpers.

The old RabbitMQ sourcing pipeline has been removed. The benchmark runtime
still reuses the local source path helper for downloaded benchmark videos.
"""

from __future__ import annotations

import os

from src.utils.settings import settings


def build_local_source_video_path(job_id: str) -> str:
    source_dir = os.path.join(settings.temp_dir, "agent_sources")
    os.makedirs(source_dir, exist_ok=True)
    return os.path.join(source_dir, f"{job_id}.mp4")
