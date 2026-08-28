# Reference V3 validation field-family repair: implementation plan

## Scope, authority, and non-goals

This AI-repository-only plan implements the approved design
[`2026-08-29-reference-validation-repair-design.md`](../specs/2026-08-29-reference-validation-repair-design.md),
created at `ee810253717a4f576d3e74406641e18db7e6ac90` and provenance-corrected
at `5d2237d05116fa60c95ae8cb327d81768069a51f`. It changes neither the
AI↔Backend/Frontend contract nor Common V3, and it does not change a prompt's
semantic analysis requirements, reports, scenes, evidence text, database,
deployment, or another repository.

It adds no full-result regeneration, legacy result-version fallback, generic
retry framework, fourth repair call, automatic repair for parse/transport/
source/infrastructure failures, or raw response/video-content logging.  A
repair is a bounded, typed Gemini request for one field family only.

The implementation work must begin only after the prerequisites in section 2
are recorded in the task cache.  Each implementation step is test first and
has its own atomic commit; do not combine unrelated worktree changes.

## 1. Current code path and exact ownership

| Responsibility | Current file and symbol | Planned responsibility |
| --- | --- | --- |
| Closed result fields, canonical validation, diagnostics | `src/platform/reference_intelligence/contracts.py`: `ReferenceIntelligenceContractError`, `_contract_error`, `_reference_validation_boundary`, `_strict_range`, `_canonical_transcript_segments`, `_canonical_scenes`, `_canonical_video_evidence`, `build_reference_analysis_result` | Preserve the selected baseline predicates; make every reachable error carry safe path/rule/type metadata; expose a deterministic structural-versus-semantic classification usable by the engine. |
| Gemini request, parsed response boundary, terminal mapping | `src/platform/benchmark/engines/gemini_direct_engine.py`: `GeminiDirectBenchmarkAnalysisEngine._run_reference_single_call`, `_parse_response_payload`, `_parse_response_text` | Run initial full validation, then at most three typed field-family repairs; merge only the permitted family and revalidate the complete result after every merge. |
| Initial structured-output contract/prompt | `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`: `REFERENCE_ANALYSIS_RESPONSE_SCHEMA`, `build_reference_analysis_prompt` | Keep the initial V3 schema/prompt unchanged. Add separate closed repair schemas and a repair prompt builder only if they can return exactly one declared family. |
| Engine/contract matrix | `tests/test_reference_analysis_single_call.py`: `_payload`, `_prepared`, `ReferenceAnalysisContractTest` | Add real engine-boundary call-count, field-family merge, terminal, and warning-success tests. |
| Canonical helper coverage | `tests/test_reference_intelligence.py` | Add unit cases for typed classification and structural/semantic policy without provider mocking. |
| Operational documentation | `docs/architecture/workflow-lifecycle.md`, `docs/product/failure-surfaces.md`, and the applicable `docs/quality/*.md` file discovered by `rg -l 'reference.*analysis|Gemini' docs/quality` | Describe the bounded three-round validation repair and the safe terminal/warning distinction; do not document a generic retry. |

## 2. Required pre-implementation evidence and fail-stop

Run these read-only commands in a clean AI implementation worktree and save
their outputs in the task cache before changing runtime code:

```bash
git show -s --format='commit=%H%nauthor=%aI%nparents=%P%nsubject=%s' 58309fa8895e81c44b48f5ac140d814b5277863c
git show 58309fa8895e81c44b48f5ac140d814b5277863c:src/platform/reference_intelligence/contracts.py
git show 58309fa8895e81c44b48f5ac140d814b5277863c:tests/fixtures/reference-analysis-common-insights-20260827/basic-v3-completed.json
git diff --find-renames 58309fa8895e81c44b48f5ac140d814b5277863c..HEAD -- src/platform/reference_intelligence/contracts.py src/platform/benchmark/engines/gemini_direct_engine.py tests/test_reference_analysis_single_call.py
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence
```

Expected: the test command is green before implementation and the diff gives a
line-level provenance record for every rule in section 3.  Candidate
`58309fa` is time-correlated main history only, not locally proven image
provenance: the successful persisted V3 schema/fixture behavior is normative.
Also verify the already-frozen Common bundle before touching any AI
parser/serializer:

```bash
cd tests/fixtures/reference-analysis-common-insights-20260828
shasum -a 256 -c SHA256SUMS
test "$(shasum -a 256 SHA256SUMS | awk '{print $1}')" = "$(tr -d '\n' < BUNDLE_DIGEST)"
```

Expected: every checksum is `OK` and the final-LF `SHA256SUMS` digest equals
`BUNDLE_DIGEST`; otherwise fail-stop and resync with Backend before source
edits.

### Provenance rule

Do not use `b2aede79ed81dfc797f99bb3855e9d012a6dc629`: it is a V2 commit.
Do not claim an exact production-image SHA from local Git.  Use the successful
persisted V3 fixture/schema behavior frozen in the design as the execution
baseline; `58309fa8895e81c44b48f5ac140d814b5277863c` is the audited,
time-correlated source candidate and supplies the source-level mapping.

## 3. Baseline-to-current validation inventory

The following inventory is the mandatory mapping. It is based on the audited
candidate's `build_reference_analysis_result`, its successful V3 fixture, and
current V3 symbols; V2-only fields are not candidates for reintroduction.

| Family / baseline predicate | Current V3 location | Target disposition |
| --- | --- | --- |
| Root object, no unknown keys, exact version, caller UUIDs, canonical positive scale-three duration, size ceiling | `build_reference_analysis_result`, `_require_dict`, `_reject_unknown_keys`, `_require_uuid`, `require_canonical_duration_sec`, `_assert_size` | Persistence-structural: always reject malformed data; deterministic canonical numeric representation is required before success. |
| `videoSummary` closed keys; `content`, `flow`, and exactly three nonblank `threeLineSummary` strings | `build_reference_analysis_result`, `_require_korean_narrative` | Shape/count/type are structural. Korean/prose-quality failures are semantic and eligible for only the `videoSummary` repair family, then safe warning success only after round 3 if persistable. |
| `transcriptSegments[]` closed `{id,startSec,endSec,text}`; unique IDs, typed text, finite ordered in-duration ranges | `_canonical_transcript_segments`, `_strict_range` | Keys/types/finite values are structural. Ordered/range consistency is `transcriptSegments` repair eligible; the final structural representation must remain typed and bounded. |
| `scenes[]` closed scene fields; unique IDs; finite ranges; starts at zero, ends at duration, no gap/overlap | `_canonical_scenes`, `_strict_range`, `_strict_string_list` | Keys/types/finite values are structural. Timing/coverage consistency is `scenes` repair eligible; no clamping or fabricated scene is allowed. |
| Non-empty closed stages; unique/ordered IDs, ranges, known contiguous scene IDs, known transcript IDs, source-order ownership | `build_reference_analysis_result`, `_strict_range`, `_strict_string_list` | IDs/references/types are structural; ordering, contiguity, ownership, and stage bounds matching first/last scene are `frameworkStages` repair eligible. |
| Narrative fields are nonblank Korean text | `_require_korean_narrative` for summary, stage name/content/interpretation, and evidence observation | Semantic quality: repair the owning family; after three failed repairs retain a persistable typed string and emit only safe warning metadata. |
| V3 stage `integratedInterpretation` and non-empty closed provider `videoEvidence[]` `{startSec,endSec,observation}`; range lies within its stage/duration | `_canonical_video_evidence`, `build_reference_analysis_result` | Required key/type/non-empty array are structural. The successful V3 candidate overwrites `referenceAnalysisId`/`frameworkStageId` from the caller/enclosing stage, so untrusted provider linkage is normalized rather than rejected or repaired. Range consistency is `videoEvidence` repair eligible. Preserve the persisted V3 evidence fields exactly; do not restore V2 `style`, `overallStyle`, or `exportPrompt`. |
| V2-only stage `style`, root `overallStyle`, root `exportPrompt` | Present only in excluded `b2aede` V2 source | Explicitly excluded: current V3 contract removed them and this plan never restores or maps them. |

## 4. TDD implementation sequence

### Step 1 — freeze repair vocabulary and validator policy

1. In `tests/test_reference_intelligence.py`, write failing unit tests for a
   closed `ReferenceValidationDiagnostic` classification: `videoSummary`,
   `transcriptSegments`, `scenes`, `frameworkStages`, and `videoEvidence`.
   Assert every direct canonical raise receives nonempty safe
   `validation_path`, `validation_rule`, `expected_category`, and
   `actual_type`; assert no value/content appears in diagnostics.
2. Add failing tests that distinguish structural errors (unknown/missing key,
   object/array/primitive mismatch, non-finite value, nonrepresentable
   transport value) from semantic relationship/content errors.  Structural
   errors must never downgrade to warning success.
3. In `src/platform/reference_intelligence/contracts.py`, centralize only the
   existing error construction/classification needed to satisfy those tests.
   Retain the resolved baseline predicates; do not add keyword quality
   heuristics or an exception-wide retry abstraction.
4. Commit: `test(reference): classify V3 validation repair families`, then
   `fix(reference): label V3 validation policy`.

Expected focused result:

```bash
./venv/bin/python -m unittest tests.test_reference_intelligence
```

All existing and new tests pass; diagnostics contain no raw fixture sentinel.

### Step 2 — implement closed field-family repair payloads and merge

1. In `tests/test_reference_analysis_single_call.py`, add failing parser and
   merge tests for exactly these schemas: `videoSummary` replacement contains
   only `videoSummary`; transcript replacement contains only
   `transcriptSegments`; scene replacement contains only `scenes`; framework
   replacement contains only `frameworkStages`; evidence replacement contains
   only `frameworkStages` and must replace only `videoEvidence` at the named
   stage index.  Each schema uses `additionalProperties: false`, requires its
   stated key, and has no nullable substitute for required V3 fields.
2. Add tests rejecting omitted family key, unknown repair key, a sibling root
   modification, a different stage ID/index, and a repair that changes a
   caller-owned `referenceAnalysisId`/`frameworkStageId` identity.
3. In `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`, add
   a named repair-schema/prompt builder for those five closed schemas.  The
   prompt carries only field family, safe path/rule/category, and authoritative
   duration where range-related; it requests one replacement, never a full
   V3 result.
4. In `src/platform/benchmark/engines/gemini_direct_engine.py`, add small
   private helpers local to the reference call for parsed repair extraction and
   restricted deep-copy merge.  Merge rejects any field outside the declared
   family before calling the canonical validator.
5. Commit: `test(reference): define closed V3 field repairs`, then
   `feat(reference): merge typed V3 field repairs`.

Expected focused result:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence
```

All repair schemas reject cross-family/unknown changes, and a successful
merge has the exact original five-key V3 root.

### Step 3 — bounded engine loop and terminal behavior

1. Add engine-boundary tests in `tests/test_reference_analysis_single_call.py`
   using the current mock client, `_payload()`, `_prepared()`, and
   `_run_reference_single_call`:
   - valid first response: exactly one `generate_content` call and unchanged
     canonical V3 result;
   - transcript index 9 range failure, evidence range-outside-stage failure,
     and stage/scene-bounds mismatch: first parsed result invalid, one matching
     family response, restricted merge, full canonical validation, valid final
     result; and a provider-supplied wrong evidence identity is overwritten by
     server-owned identifiers with no repair call;
   - each of the five families uses only its declared replacement schema;
   - parse/provider/source/infrastructure failure makes no repair call;
   - invalid second and third repair responses make exactly three repair calls
     after the initial call, never a fourth;
   - a post-round-three semantic residual produces safe warnings and success,
     while missing key/wrong type/nonfinite/unrepresentable/transport-invalid
     residue is terminal.
2. Implement the loop inside `_run_reference_single_call`: parse initial full
   response once, call `build_reference_analysis_result`, and only catch a
   classified parsed-result `ReferenceIntelligenceContractError`.  For rounds
   1–3 request one typed replacement, restricted-merge into the latest parsed
   object, and rerun the full canonical validator.  Keep
   `ReferenceAnalysisGenerationError` mapping for all excluded failures.
3. Implement warning success only at the final canonical-validation boundary:
   it may suppress classified semantic diagnostics after checking a
   deterministic persistability projection, but may not suppress malformed
   V3 shape/type/finite/transport failures.  Record warnings as safe
   path/rule/category metadata only; do not add them to the Backend V3 result
   unless the existing transport already has an approved warning field.
4. Commit: `test(reference): cover bounded V3 field repair`, then
   `feat(reference): repair invalid V3 field families`.

Expected focused result:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call
```

Every valid initial result stays one call.  The three known cross-field cases
become valid after a matching repair; unrepairable structural data is terminal
and non-validation failures retain one-call terminal behavior.

### Step 4 — documentation, regression review, and final gates

1. Update the three documentation locations from section 1 with the exact
   initial-call + at-most-three field-family-repair lifecycle, safe warning
   semantics, excluded failure classes, and no-full-result-regeneration rule.
2. Run `./venv/bin/python scripts/check_agent_docs.py`; correct only
   documentation defects it reports.
3. Run the focused suite, then the repository minimum gate, then inspect the
   final diff.  Commit documentation separately:
   `docs(reference): document bounded V3 validation repair`.

Required final commands and expected outcomes:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine
./venv/bin/python scripts/check_agent_docs.py
git diff --check
git diff --cached --check
git status --short
```

Expected: all named tests and documentation check pass; both whitespace checks
are silent; `git status --short` contains only intentional implementation
files and any known pre-existing untracked paths remain unstaged.  Finally
review `git diff <implementation-base>...HEAD --` to confirm no Common bundle,
backend/frontend, deployment, or unrelated worktree file changed.

## 5. Execution checklist

- [ ] Record candidate `58309fa`, its V3 fixture/schema output, and the fact
  that local Git cannot prove production-image provenance; do not use V2
  `b2aede` as a baseline.
- [ ] Verify the existing Common V3 fixture bundle version/schema/checksums/
  final-LF digest in cache; fail-stop and Peer-resync on mismatch.
- [ ] Land diagnostics/policy TDD commit pair.
- [ ] Land closed repair schema/restricted-merge TDD commit pair.
- [ ] Land bounded-loop TDD commit pair and prove the valid-first-call path
  remains exactly one Gemini call.
- [ ] Land lifecycle/failure/quality documentation commit.
- [ ] Run focused and final gates, whitespace review, and scope review.

## Blockers and verification prerequisites

No Main, Backend, Frontend, SQL, deployment, push, or merge action is a
prerequisite for this AI-only plan.  The only cross-repository safeguard is
the already-required local verification of the frozen Common V3 bundle before
any parser/serializer source edit.
