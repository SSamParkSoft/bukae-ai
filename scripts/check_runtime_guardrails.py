from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.utils.runtime_guardrails import inspect_runtime_guardrails
from src.utils.settings import settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect temp/cache/runtime guardrails for bukae-ai.")
    parser.add_argument("--min-free-gb", type=float, default=20.0)
    parser.add_argument("--max-cache-gb", type=float, default=10.0)
    parser.add_argument("--json", action="store_true", help="Print JSON only.")
    args = parser.parse_args()

    report = inspect_runtime_guardrails(
        temp_dir=settings.temp_dir,
        local_vlm_enabled=bool(settings.local_vlm_enabled),
        local_vlm_model_name=str(settings.local_vlm_model_name or ""),
        min_free_gb=float(args.min_free_gb),
        max_cache_gb=float(args.max_cache_gb),
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))

    return 2 if report.get("status") == "warn" else 0


if __name__ == "__main__":
    raise SystemExit(main())
