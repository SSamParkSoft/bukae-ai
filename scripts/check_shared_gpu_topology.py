from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.utils.shared_gpu_topology import build_shared_gpu_report
from src.utils.shared_gpu_topology import parse_env_file


def _default_backend_env() -> Path:
    sibling_backend_env = ROOT_DIR.parent / "bukae-backend" / "worker" / ".env"
    if sibling_backend_env.exists():
        return sibling_backend_env
    return ROOT_DIR.parent / "bukae-backend" / "worker" / ".env.example"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="bukae-ai 분석 워커와 bukae-backend/worker의 shared GPU 토폴로지를 점검합니다."
    )
    parser.add_argument(
        "--analysis-env",
        type=Path,
        default=ROOT_DIR / ".env",
        help="bukae-ai env 파일 경로",
    )
    parser.add_argument(
        "--backend-env",
        type=Path,
        default=_default_backend_env(),
        help="bukae-backend worker env 파일 경로",
    )
    args = parser.parse_args()

    analysis_env = parse_env_file(args.analysis_env)
    backend_env = parse_env_file(args.backend_env)
    report = build_shared_gpu_report(analysis_env=analysis_env, backend_env=backend_env)
    report["inputs"] = {
        "analysis_env_path": str(args.analysis_env),
        "backend_env_path": str(args.backend_env),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
