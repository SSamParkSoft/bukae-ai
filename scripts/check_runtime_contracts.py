#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import re
import sys


REPO = Path(__file__).resolve().parent.parent
CONTRACTS_PATH = REPO / "src/platform/contracts.py"

EXPECTED_ACTIVITIES = {
    "fetchReferenceMetadata",
    "cleanupReferencePreparedSource",
    "analyzeIndividualReference",
    "analyzeReferenceIdeation",
}

EXPECTED_CONTRACT_SNIPPETS = {
    '"reference-intelligence-analysis"',
    '"reference-metadata.v1"',
    '"reference-individual-analysis.v2"',
    '"reference-ideation-input.v1"',
}

EXPECTED_DOC_SNIPPETS = {
    "docs/generated/workflow-signals.md": {
        "reference-intelligence-analysis",
        "analyzeReferenceIdeation",
    },
    "docs/architecture/ai-backend-contracts.md": {
        "reference-intelligence-analysis",
        "analyzeReferenceIdeation",
    },
}


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _assert_contains_all(label: str, actual: set[str], expected: set[str], failures: list[str]) -> None:
    missing = sorted(expected - actual)
    if missing:
        failures.append(f"{label} missing entries: {', '.join(missing)}")


def main() -> int:
    failures: list[str] = []

    if not CONTRACTS_PATH.exists():
        print(f"FAIL: missing contracts file: {CONTRACTS_PATH.relative_to(REPO)}")
        return 1

    contracts_text = _read_text(CONTRACTS_PATH)
    constant_values = set(re.findall(r'^[A-Z0-9_]+\s*=\s*"([^"]+)"', contracts_text, re.MULTILINE))
    _assert_contains_all(str(CONTRACTS_PATH.relative_to(REPO)), constant_values, EXPECTED_ACTIVITIES, failures)

    missing_contract_snippets = sorted(
        snippet for snippet in EXPECTED_CONTRACT_SNIPPETS
        if snippet not in contracts_text
    )
    if missing_contract_snippets:
        failures.append(
            "src/platform/contracts.py missing payload contracts: " + ", ".join(missing_contract_snippets)
        )

    for relative_path, expected_snippets in EXPECTED_DOC_SNIPPETS.items():
        path = REPO / relative_path
        if not path.exists():
            failures.append(f"missing doc file: {relative_path}")
            continue
        text = _read_text(path)
        missing = sorted(snippet for snippet in expected_snippets if snippet not in text)
        if missing:
            failures.append(f"{relative_path} missing snippets: {', '.join(missing)}")

    if failures:
        print("FAIL: runtime contract drift detected")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("PASS: runtime contracts, workflow docs, and generated surfaces are aligned")
    return 0


if __name__ == "__main__":
    sys.exit(main())
