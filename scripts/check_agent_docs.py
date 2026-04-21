#!/usr/bin/env python3
from pathlib import Path
import subprocess
import sys


REQUIRED_DOCS = [
    "AGENTS.md",
    "ARCHITECTURE.md",
    "docs/index.md",
    "docs/architecture/system-overview.md",
    "docs/architecture/ai-backend-contracts.md",
    "docs/architecture/workflow-lifecycle.md",
    "docs/architecture/agent-test-runtime.md",
    "docs/product/planning-flow.md",
    "docs/product/generation-flow.md",
    "docs/product/failure-surfaces.md",
    "docs/quality/quality-score.md",
    "docs/quality/planning-eval-rubric.md",
    "docs/quality/generation-eval-rubric.md",
    "docs/quality/review-checklists.md",
    "docs/plans/README.md",
    "docs/plans/active/README.md",
    "docs/plans/completed/README.md",
    "docs/plans/tech-debt.md",
    "docs/generated/api-shapes.md",
    "docs/generated/workflow-signals.md",
    "docs/generated/runtime-scenarios.yaml",
    "docs/references/harness-engineering.md",
]

REQUIRED_CODE = [
    "src/platform/temporal_worker.py",
    "src/platform/workflows/project_workflow.py",
    "src/platform/benchmark/benchmark_runtime.py",
    "src/platform/runtime_entrypoints.py",
    "src/platform/generation/generation_runtime.py",
]


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def main() -> int:
    repo = Path(__file__).resolve().parent.parent
    missing = [path for path in REQUIRED_DOCS + REQUIRED_CODE if not (repo / path).exists()]
    if missing:
        print("FAIL: missing required agent docs/code:")
        for path in missing:
            print(f"- {path}")
        return 1
    agents_lines = _read_lines(repo / "AGENTS.md")
    if len(agents_lines) > 140:
        print(f"FAIL: AGENTS.md too long ({len(agents_lines)} lines)")
        return 1
    index_lines = "\n".join(_read_lines(repo / "docs/index.md"))
    for required_ref in (
        "architecture/system-overview.md",
        "product/planning-flow.md",
        "quality/quality-score.md",
        "generated/runtime-scenarios.yaml",
        "references/harness-engineering.md",
    ):
        if required_ref not in index_lines:
            print(f"FAIL: docs/index.md missing reference to {required_ref}")
            return 1
    harness_rollout_paths = (
        repo / "docs/plans/active/agent-harness-rollout.md",
        repo / "docs/plans/completed/agent-harness-rollout.md",
    )
    if not any(path.exists() for path in harness_rollout_paths):
        print("FAIL: missing harness rollout plan")
        return 1
    contract_check = subprocess.run(
        [sys.executable, str(repo / "scripts/check_runtime_contracts.py")],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if contract_check.returncode != 0:
        output = contract_check.stdout.strip()
        error_output = contract_check.stderr.strip()
        print(output if output else "FAIL: runtime contract check failed")
        if error_output:
            print(error_output)
        return contract_check.returncode
    print("PASS: bukae-ai agent docs and core runtime files are present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
