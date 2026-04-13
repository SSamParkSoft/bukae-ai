#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import re
import sys


REPO = Path(__file__).resolve().parent.parent
CONTRACTS_PATH = REPO / "src/platform/contracts.py"

EXPECTED_SIGNALS = {
    "submitBenchmark",
    "submitReferenceSelection",
    "selectCategory",
    "submitIntake",
    "submitPlanningMessage",
    "approveBrief",
    "requestBriefRevision",
    "requestGeneration",
}

EXPECTED_ACTIVITIES = {
    "fetchBenchmarkContext",
    "persistBenchmarkAnalysis",
    "fetchPlanningContext",
    "persistPlanningResult",
    "fetchGenerationContext",
    "persistGenerationResult",
    "recordProjectFailure",
}

EXPECTED_CONTRACT_SNIPPETS = {
    'alias="projectId"',
    'alias="userId"',
    'alias="testLabel"',
    'alias="benchmarkSubmissionId"',
    'alias="sourceUrl"',
    'alias="normalizedSourceUrl"',
    'alias="platformType"',
    'alias="requestedReferencePoints"',
    'alias="referenceSelectionId"',
    'alias="benchmarkAnalysisId"',
    'alias="selectedDimensions"',
    'alias="selectionNotes"',
    'alias="preferredDimensions"',
    'alias="avoidedDimensions"',
    'alias="dimensionPriorities"',
    'alias="dimensionStrengths"',
    'alias="selectionRationaleCards"',
    'alias="intakeSubmissionId"',
    'alias="normalizedPayload"',
    'alias="planningSessionId"',
    'alias="messageType"',
    'alias="briefVersionId"',
    'alias="approvedByUserId"',
    'alias="revisionNote"',
    'alias="generationRequestId"',
    'alias="generationMode"',
    'alias="variantCount"',
}

EXPECTED_DOC_SNIPPETS = {
    "docs/generated/api-shapes.md": {
        "canonicalSlotState",
        "reopened_slots",
        "requested_values",
        "revision_summary",
        "productionSurface.revision_focus",
        "generation_strategy_context.revision_hints",
    },
    "docs/generated/workflow-signals.md": {
        "refresh_request",
        "faceExposurePlan",
        "targetDurationSec",
        "uploadPlatforms",
        "shootPlanned",
        "shootEnvironment",
    },
    "docs/architecture/ai-backend-contracts.md": {
        "ProjectWorkflow",
        "project-lifecycle",
        "project-persistence",
        "canonicalSlotState",
        "revision_hints",
    },
    "docs/architecture/agent-test-runtime.md": {
        "슬롯 인터뷰 질문",
        "기획안 승인 후 산출물 생성",
        "failure source",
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
    _assert_contains_all(str(CONTRACTS_PATH.relative_to(REPO)), constant_values, EXPECTED_SIGNALS, failures)
    _assert_contains_all(str(CONTRACTS_PATH.relative_to(REPO)), constant_values, EXPECTED_ACTIVITIES, failures)

    missing_contract_snippets = sorted(
        snippet for snippet in EXPECTED_CONTRACT_SNIPPETS
        if snippet not in contracts_text
    )
    if missing_contract_snippets:
        failures.append(
            "src/platform/contracts.py missing aliases: " + ", ".join(missing_contract_snippets)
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
