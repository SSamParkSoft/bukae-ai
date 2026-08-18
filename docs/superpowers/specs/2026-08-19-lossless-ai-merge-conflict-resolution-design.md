# Lossless AI merge conflict resolution design

## Status and scope

This is a design-only artifact for the blocked promotion merge. It does not
resolve the merge, publish an image, push a ref, deploy, enable traffic, or
perform rollback. Implementation is intentionally omitted until this spec is
reviewed by the user.

The merge inputs are fixed:

- current live `main`: `52359643abbeadf757a9589d46a8d24b8790b3c1`
- full AI candidate: `8d05be343896db054072a93a29b41af59b0237ca`
- three-way merge base: `a6b4ccea7bc88911ba53b359c6294975c1711ca8`
- existing merge worktree: `/private/tmp/bukae-ai-promotion-20260818170737-ca892d`
- existing merge branch: `codex/stage-a-ai-20260818170737-ca892d`

The eventual result must be a real `git merge --no-ff` commit with both input
histories reachable. Every commit on both sides remains reachable; no squash,
rebase, cherry-pick filtering, force push, history rewrite, repository/worktree
cleanup, resource deletion, test deletion, V1 compatibility path, or Frontend
change is allowed. Existing runtime `finally` cleanup of transient materialized
inputs is preserved only where it is already part of the product behavior.
Only these six conflicted paths may receive semantic conflict resolution:

```text
docs/architecture/ai-backend-contracts.md
src/platform/benchmark/engines/gemini_direct_engine.py
src/platform/benchmark/prompts/reference_analysis_prompt.py
src/platform/reference_intelligence/contracts.py
tests/test_reference_analysis_single_call.py
tests/test_reference_intelligence.py
```

## Frozen semantic boundary

The canonical individual analysis is closed `reference_analysis.v2`. The
legacy `reference_analysis.v1` result is rejected at the AI activity boundary;
it is never adapted, repaired, backfilled, re-analyzed, or emitted as a V2
result. Internal metadata, activity identity, source-materialization, and
typed failure mechanisms from current `main` may remain when they do not accept
or emit a legacy result. `reference-common.v1`, prompt request/response
versions, metadata versions, and cleanup receipts are separate contracts and
are not silently renamed by this merge.

The V2 root keys are exactly:

```text
schemaVersion, videoSummary, transcriptSegments, scenes,
frameworkStages, overallStyle, exportPrompt
```

`scenes[]` keys are exactly:

```text
id, startSec, endSec, subject, action, camera, framing, composition,
captionSignals, audioSignals, visibleContent, narrativeFunction
```

`frameworkStages[]` keys are exactly:

```text
id, name, startSec, endSec, role, contentSummary, sceneIds,
transcriptSegmentIds, style
```

`overallStyle` has exactly the six string keys
`summary`, `visualTone`, `editingRhythm`, `captionStrategy`,
`soundStrategy`, and `emotionalArc`. Seven-array style categories are allowed
only under `frameworkStages[].style`; each observation is closed and must carry
`startSec`, `endSec`, `sceneIds`, `choice`, `pattern`, `effect`, `role`, and
`intensity`.

The validator must reject unknown keys, invalid or non-contiguous time ranges,
unresolved scene/transcript references, duplicate ownership, missing scene
coverage, non-positive/non-canonical duration, and the V1 schema version.
Source identity and activity identity remain at their existing envelope
boundary (`referenceAnalysisId`, `sourceId`, workflow/run identity where
present); they are not added to the closed canonical result.

## File-by-file resolution policy

### `docs/architecture/ai-backend-contracts.md`

Keep current-main statements about metadata acquisition, platform
canonicalization, authoritative source identity, typed source failures, safe
worker markers, transient materialization, asset/cleanup boundaries, and the
activity lock wherever they remain true. Mark any retained `REFERENCE_V1`
routing label as internal-only and never as a result contract.

Replace the conflicting active individual-result section with the frozen V2
contract above. It must state the exact six-key `overallStyle`, the exact
scene/stage keys, scene ownership and duration rules, one Gemini call, and
V1 rejection. It must not claim that `reference-individual.v1` is a current
canonical result or that V1 repair/fallback is supported. Historical cleanup
receipts may remain explicitly historical, not as a V2 compatibility promise.
Keep the separately approved `reference-common.v1` and prompt/metadata
contracts only with their V2 input/admission rule; do not silently preserve a
common path that consumes legacy individual results.

### `src/platform/benchmark/engines/gemini_direct_engine.py`

Preserve the current-main generic benchmark path, source URL/platform
selection, authoritative activity/source identity propagation, typed source
failure mapping, safe diagnostics/marker fields, transient-source cleanup, and
thumbnail behavior when these are outside the V2 result boundary.

For the Reference path, use the candidate's `build_reference_analysis_prompt`
with the normalized source duration, the candidate response schema, and the
candidate `build_reference_analysis_result(..., duration_sec=...)` validator.
Return `reference_analysis.v2`, the single canonical duration, and
`reference_application_attempt=1`. A source-materialization retry remains a
source concern only; there is exactly one Gemini generation call. Remove the
active V1 repair loop, repair prompt selection, V1 result logging, and any
generation retry/backfill. A validation failure is terminal and may emit the
existing safe diagnostic/marker once, but it must not trigger another model
call or a V1 fallback.

### `src/platform/benchmark/prompts/reference_analysis_prompt.py`

Retain the candidate scene-first prompt builder and response schema as the
single active Reference prompt. Its duration suffix must use the canonical
scale-three decimal and require scenes to start at zero, end at the exact
duration, and be contiguous without gaps or overlaps.

Preserve current-main grounded-language and Korean narrative instructions as
constraints on the V2 fields; they must not introduce keys, V1 version
strings, repair instructions, or a second generation path. The schema must
remain closed (`additionalProperties: false`) at every V2 object boundary and
must encode the exact root, scene, stage, style, and six-field overall-style
sets above. Legacy repair prompt tables may not be imported by the active V2
engine.

### `src/platform/reference_intelligence/contracts.py`

Combine current-main UUID/source identity, metadata, activity-envelope,
platform/materialization, typed-failure, size-limit, and safe-diagnostic
behavior with the candidate V2 canonical validator. Preserve diagnostics as
observability data, but remove their ability to select a retry or repair.

The V2 validator must reject unknown keys and enforce the exact closed shape,
scene coverage, ordered contiguous stages, resolved transcript/scene IDs,
closed style observations, six-string overall style, authoritative duration,
and the current-main Korean narrative constraint on video summary text, stage
name/content summary, and overall-style text. It returns only the canonical V2
result and never adds envelope identity fields. A V1 payload must fail before
persistence or downstream common/report admission.

The existing common transport may keep its `reference-common.v1` label, but
its completed individual inputs must be V2 canonical results. Reuse the
existing grouping/output surface by reading V2 `frameworkStages` and their
closed fields directly; do not add a V1 adapter, dual reader, or compatibility
alias. Preserve unrelated prompt request/response and cleanup receipt
validators unless they directly admit a legacy individual analysis result.

### `tests/test_reference_analysis_single_call.py`

Retain and migrate the current-main tests for source/platform selection,
authoritative source identity, Korean/grounded validation, safe diagnostic
content, and cleanup behavior when they remain applicable to V2. Retain the
candidate tests for canonical duration, exact scene/stage/style keys, scene
coverage, V1 rejection, no local secondary analysis, one Gemini call, and no
implicit generation retry.

Update fixtures and assertions to the exact V2 payload; do not delete tests.
Replace only assertions whose required behavior is forbidden by this design:
second-generation repair, V1 schema acceptance, V1 fallback, or a retry marker
that implies another Gemini call. The test must assert one generation call and
terminal failure for invalid V2 output.

### `tests/test_reference_intelligence.py`

Retain current-main metadata tests, including YouTube metadata-only duration
resolution, Instagram/TikTok materialized duration and limit enforcement,
platform canonicalization, authoritative source ID, activity/run identity,
safe failure mapping, and thumbnail forwarding. Retain the candidate V2 tests
for top-level duration, exact closed shape, scene/stage ownership, style
evidence references, duration overflow, and V1 rejection.

Update common-analysis fixtures and assertions to feed completed V2 results
while preserving the approved `reference-common.v1` transport. No test may
silently accept `reference-individual.v1`, invoke a V1 adapter, or re-analyze
media. Keep all test resources and test files; convert contradictory payloads
in place.

## Verification gates after implementation

These gates are reserved for the later implementation phase and must not be
run as evidence for this design-only task:

1. The merge worktree has no conflict markers or unmerged paths; only the six
   listed files were semantically resolved.
2. `git diff --check` passes.
3. `./venv/bin/python scripts/check_agent_docs.py` passes.
4. `./venv/bin/python scripts/check_runtime_contracts.py` passes.
5. `./venv/bin/python -m unittest discover -s tests` passes.
6. The focused single-call and reference-intelligence suites pass, including
   the V2 closed-shape, duration, linkage, one-call, and V1-rejection cases.
7. The approved forbidden-legacy scans pass with no V1 compatibility path.
8. The non-publishing `linux/amd64` image build passes and records only a local
   digest; it must not publish or deploy.

After the merge, prove losslessness with:

```text
git merge-base --is-ancestor 52359643abbeadf757a9589d46a8d24b8790b3c1 HEAD
git merge-base --is-ancestor 8d05be343896db054072a93a29b41af59b0237ca HEAD
git log --left-right --cherry-pick --oneline 52359643abbeadf757a9589d46a8d24b8790b3c1...HEAD
git diff --name-status 52359643abbeadf757a9589d46a8d24b8790b3c1 HEAD
```

The final local merge must have two parents, and the diff/name-status evidence
must account for every non-conflict candidate change without dropped commits.

## Deployment, rollback, and stop boundaries

This design authorizes no push, protected-main merge, image publish, deploy,
traffic enablement, rollback, deletion, V1 drain, or production mutation. The
merge commit remains local until a separate authorization.

If a later approved deployment uses the existing deployment helpers, their
existing readiness and fail-closed rollback markers remain the evidence
boundary. No new deployment abstraction is introduced here. Any unresolved
semantic conflict, changed frozen key/version, failed gate, unproven ancestor,
unexpected parent count, or dirty/unmerged path is a hard stop; do not infer a
fallback or continue to promotion.

## Risks and unanswered blockers

- The current-main V1 result builders and V1 repair diagnostics overlap the
  candidate V2 validator. The implementation must retain history and
  compatible metadata behavior without leaving an active V1 result path.
- The current-main Korean narrative constraint is intentionally carried into
  the V2 text fields without changing frozen keys, transport, or retry/failure
  behavior; focused tests must prove this migration.
- Common-analysis code currently names legacy individual-result fields; its
  direct V2 field mapping must be verified without adding an adapter.
- Existing merge conflicts remain unresolved by design. No merged-main gate is
  green until the user reviews this spec and separately authorizes the
  implementation phase.

The sole current blocker is user review of this written design. No product
conflict resolution has been performed.
