#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.platform.benchmark.source_materializer import (
    BenchmarkSourceAuthenticationError,
    BenchmarkSourceDownloaderError,
    BenchmarkSourceDurationExceededError,
    cleanup_prepared_benchmark_source,
    prepare_benchmark_source,
)


def _infer_platform(url: str) -> str:
    lowered = url.lower()
    if "instagram.com" in lowered:
        return "INSTAGRAM"
    if "tiktok.com" in lowered:
        return "TIKTOK"
    return "YOUTUBE"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smoke-test URL-based social benchmark source download with the current .env settings."
    )
    parser.add_argument("--url", required=True, help="Reference video URL to download and validate.")
    parser.add_argument("--platform", default="", help="Override platform type. Defaults to URL inference.")
    args = parser.parse_args()

    platform = (args.platform or _infer_platform(args.url)).strip().upper()
    project_id = f"healthcheck-{uuid4()}"
    submission_id = f"source-{uuid4()}"

    try:
        prepared = prepare_benchmark_source(
            source_url=args.url,
            platform_type=platform,
            project_id=project_id,
            benchmark_submission_id=submission_id,
        )
        print(
            "OK "
            f"platform={platform} mode={prepared.mode} mime_type={prepared.mime_type} "
            f"duration_sec={prepared.duration_sec} file_uri={prepared.file_uri}",
            flush=True,
        )
        cleanup_prepared_benchmark_source(prepared)
        return 0
    except BenchmarkSourceAuthenticationError as exc:
        print(f"AUTH_REQUIRED platform={platform} detail={exc}", file=sys.stderr, flush=True)
        return 20
    except BenchmarkSourceDurationExceededError as exc:
        print(
            "TOO_LONG "
            f"platform={platform} duration_sec={exc.duration_sec} max_duration_sec={exc.max_duration_sec} detail={exc}",
            file=sys.stderr,
            flush=True,
        )
        return 21
    except BenchmarkSourceDownloaderError as exc:
        print(f"DOWNLOAD_FAILED platform={platform} detail={exc}", file=sys.stderr, flush=True)
        return 22
    except Exception as exc:
        print(f"UNKNOWN platform={platform} type={type(exc).__name__} detail={exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
