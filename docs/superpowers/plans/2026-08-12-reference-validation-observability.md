# Reference V1 validation observability implementation plan

## Purpose and approval boundary

Implement one secret-safe, ID-bound Reference V1 result-validation event and
conditionally collect it through Backend Alloy's local Docker discovery. This
plan implements neither API nor Supabase changes and never persists/logs raw
payload values, URLs, transcripts, Gemini responses, or exception messages.
No production or monitoring deployment occurs until a separate user execution
approval authorizes it.

## Evidence and frozen cross-repository contract

| Decision | Evidence |
| --- | --- |
| AI terminal validation boundary is the `build_reference_analysis_result(...)` failure path in `_run_reference_single_call`. | `/Users/phw/bukae-ai/.bukae-memory/ram/reference-validation-observability-20260812/advisor-context.md` — `## 현재 구조`, `## 관련 symbol` |
| AI structured workflow envelope is `log_benchmark_workflow`; the new event is an additional line before the existing terminal marker. | `/Users/phw/bukae-ai/.bukae-memory/ram/reference-validation-observability-20260812/advisor-context.md` — `## 계약` |
| Backend owns Alloy discovery/relabel, its lifecycle, Loki smoke, and Grafana dashboard; it applies only if its exact Docker socket sees the worker. | `/Users/phw/bukae-backend/.bukae-memory/ram/reference-validation-observability-20260812/advisor-context.md` — `## 현재 구조`, `## 관련 symbol`, `## 계약` |
| The API-EC2 Docker collector has `host_role=api` and `source=docker`; it does not replace GPU file-tail/tunnel collection. | `/Users/phw/bukae-backend/.bukae-memory/ram/reference-validation-observability-20260812/advisor-context.md` — `## 계약`, `## 위험` |

## Stable event contract

The AI worker emits exactly one `benchmark_step=reference_result_validation_failed`
event only when the terminal exception is a safely classified
`ReferenceIntelligenceContractError` from `build_reference_analysis_result`.
It contains:

| Field | Type and allowed values |
| --- | --- |
| `reference_analysis_id` | Existing UUID value from `BenchmarkAnalysisEngineContext`; no new Loki label. |
| `reference_application_attempt` | Integer `1` or `2`. |
| `validation_path`, `validation_rule`, `expected_category` | The complete fixed mapping table below is authoritative; no other emitted tuple is allowed. |
| `actual_type` | `NULL`, `OBJECT`, `ARRAY`, `STRING`, `NUMBER`, `BOOLEAN`, `OTHER`; `bool` is `BOOLEAN`, and finite or non-finite float is `NUMBER`. |
| `actual_count` | Omitted unless relevant; integer clamped to `0..1000`. |

`src/platform/reference_intelligence/contracts.py` must extend
`ReferenceIntelligenceContractError` with an optional immutable typed
diagnostic and attach it at each Reference V1 validation failure site. The
engine reads that object only; it must not parse, copy, or log
`str(exception)`, inspect the payload, or duplicate validation rules.
Unknown/unmapped contract errors retain only the existing
`reference_generation_failed` event with
`reference_inner_reason=RESULT_VALIDATION`.

## Complete Reference V1 validation-site mapping

`contracts.py` creates the following diagnostic only at these current
`build_reference_analysis_result` sites and helper calls. `actual_type` is the
safe intrinsic type of the rejected value (`bool` is `BOOLEAN`, including when
Python would otherwise treat it as numeric; non-finite floats are `NUMBER`).
`actual_count` is omitted except for `exact_count_3`, `array`, and `max_bytes`:
it is respectively the collection length, collection length where the failure
is cardinality-relevant, or canonical byte length, then clamped to `0..1000`.

| Current failure site(s) | `validation_path` | `validation_rule` | `expected_category` | `actual_count` |
| --- | --- | --- | --- | --- |
| root object | `reference_result` | `object` | `OBJECT` | omit |
| `schemaVersion` | `schema_version` | `version` | `VERSION` | omit |
| `videoSummary` object | `video_summary` | `object` | `OBJECT` | omit |
| `videoSummary.content`; `videoSummary.flow` | `video_summary_content`; `video_summary_flow` | `nonempty_text` | `NONEMPTY_TEXT` | omit |
| `videoSummary.threeLineSummary` non-array | `summary_three_lines` | `array` | `ARRAY` | omit |
| `videoSummary.threeLineSummary` count/nonblank members | `summary_three_lines` | `exact_count_3` | `EXACT_COUNT_3` | list length if list |
| `transcriptSegments` non-array | `transcript_segments` | `array` | `ARRAY` | omit |
| `transcriptSegments[i]` object | `transcript_item` | `object` | `OBJECT` | omit |
| transcript `id` nonempty; duplicate | `transcript_id` | `nonempty_text`; `unique_id` | `NONEMPTY_TEXT`; `UNIQUE_ID` | omit |
| transcript `startSec`; `endSec` finite | `transcript_start`; `transcript_end` | `finite_number` | `FINITE_NUMBER` | omit |
| transcript start/order or end-before-start | `transcript_time_order` | `ordered_range` | `ORDERED_RANGE` | omit |
| `frameworkStages` non-array; empty | `framework_stages` | `array`; `nonempty` | `ARRAY`; `NONEMPTY_TEXT` | list length if list |
| `frameworkStages[i]` object | `framework_stage` | `object` | `OBJECT` | omit |
| stage `id` nonempty; duplicate | `framework_stage_id` | `nonempty_text`; `unique_id` | `NONEMPTY_TEXT`; `UNIQUE_ID` | omit |
| stage `name`; `role`; `contentSummary` | `framework_stage_name`; `framework_stage_role`; `framework_stage_content_summary` | `nonempty_text` | `NONEMPTY_TEXT` | omit |
| stage `startSec`; `endSec` finite | `framework_stage_start`; `framework_stage_end` | `finite_number` | `FINITE_NUMBER` | omit |
| stage start/order or end-before-start | `framework_stage_time_order` | `ordered_range` | `ORDERED_RANGE` | omit |
| `transcriptSegmentIds` non-array; non-string item | `framework_stage_segment_ids` | `array`; `string_item` | `ARRAY`; `STRING` | omit |
| unknown transcript segment ID | `framework_stage_segment_reference` | `known_reference` | `KNOWN_REFERENCE` | omit |
| stage `style` object | `framework_stage_style` | `object` | `OBJECT` | omit |
| each style field `camera`, `composition`, `editing`, `caption`, `bgm`, `soundEffects`, `emotion` non-array | `style_camera`; `style_composition`; `style_editing`; `style_caption`; `style_bgm`; `style_sound_effects`; `style_emotion` | `array` | `ARRAY` | omit |
| each style observation object | `style_observation` | `object` | `OBJECT` | omit |
| observation `startSec`; `endSec` finite | `style_observation_start`; `style_observation_end` | `finite_number` | `FINITE_NUMBER` | omit |
| observation `description`; `role` | `style_observation_description`; `style_observation_role` | `nonempty_text` | `NONEMPTY_TEXT` | omit |
| observation `intensity` missing/nontext; enum | `style_observation_intensity` | `nonempty_text`; `style_intensity` | `NONEMPTY_TEXT`; `STYLE_INTENSITY` | omit |
| `overallStyle` object | `overall_style` | `object` | `OBJECT` | omit |
| `overallStyle.summary`, `visualTone`, `editingRhythm`, `captionStrategy`, `soundStrategy`, `emotionalArc` | `overall_style_summary`; `overall_style_visual_tone`; `overall_style_editing_rhythm`; `overall_style_caption_strategy`; `overall_style_sound_strategy`; `overall_style_emotional_arc` | `nonempty_text` | `NONEMPTY_TEXT` | omit |
| `exportPrompt` | `export_prompt` | `nonempty_text` | `NONEMPTY_TEXT` | omit |
| `referenceAnalysisId`; `sourceId` nontext or invalid UUID | `reference_analysis_id`; `source_id` | `nonempty_text`; `uuid` | `NONEMPTY_TEXT`; `UUID` | omit |
| final canonical result size | `result_size` | `max_bytes` | `MAX_BYTES` | canonical byte length |

Current normalization does **not** reject transcript text type (it normalizes
to empty), empty string segment-ID list items (it filters them), or style
observation time ordering/range. Those have no diagnostic and must not gain a
new rule in this task. Other `ReferenceIntelligenceContractError` callers
(metadata, common result, prompt, cleanup) always have `diagnostic=None`.

## Terminal emission matrix

| Case | New validation event | Existing terminal event |
| --- | --- | --- |
| Retryable typed validation, attempt 1 | 0 | 0 |
| Retryable typed validation, attempt 2 | 1 | 1 |
| Synthetic non-retryable typed validation, attempt 1 | 1 | 1 |
| `diagnostic=None` terminal validation | 0 | 1 |
| Non-validation generation/materialization failure | 0 | existing behavior only |

Event-emission failure follows the existing logging policy: it must neither
create an additional generation retry nor replace the original validation
exception/terminal error semantics.

## Repository checklist

### AI repository — `/Users/phw/bukae-ai`

- [PENDING] **Failing typed-metadata tests first** — extend `tests/test_reference_intelligence.py` with a table-driven fixture for every row in the complete mapping table, exercising the actual first raise site in `build_reference_analysis_result` or its called helpers. Assert each `ReferenceIntelligenceContractError.diagnostic` exactly equals the mapped tuple; scalar failures omit `actual_count`, cardinality/byte failures clamp it to `0..1000`, `bool` is `BOOLEAN`, non-finite float is `NUMBER`, and every metadata/common-result/prompt caller retains `diagnostic=None`.
- [PENDING] **Terminal event, attempt matrix, and no-leak tests** — extend `tests/test_reference_analysis_single_call.py::ReferenceAnalysisContractTest` with the terminal-emission matrix above: retryable typed failure attempt 1 emits no events and retries; attempt 2 emits exactly one new event then exactly one existing terminal event; synthetic non-retryable typed failure emits one of each on attempt 1; `diagnostic=None` emits no new event and one terminal event; non-validation failures keep their current event count. Simulate logging failure and assert it cannot add retries or replace the original terminal semantics. For every new event, assert payload sentinel text, exception-message sentinel text, URL, transcript text, raw payload, and exception fields are absent.
- [PENDING] **Minimum implementation** — in `src/platform/reference_intelligence/contracts.py`, define the immutable safe diagnostic value and create it at each Reference V1 validation failure site alongside `ReferenceIntelligenceContractError`; do not change validation rules or use exception-message parsing. In `src/platform/benchmark/engines/gemini_direct_engine.py::_run_reference_single_call`, preserve the two-attempt behavior; on terminal `RESULT_VALIDATION`, consume only `exc.diagnostic` when present and call `log_benchmark_workflow` once with `step="reference_result_validation_failed"`, then retain the unchanged `reference_generation_failed` marker and `ReferenceAnalysisGenerationError` behavior.
- [PENDING] **Logging-envelope verification** — extend `tests/test_logging_config.py::LoggingConfigTest` to serialize the new event through `BukaeJsonFormatter` and assert its fields stay top-level JSON primitives, with no payload or exception field.
- [PENDING] **AI local gates** — run:

  ```bash
  ./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence tests.test_logging_config
  ./venv/bin/python scripts/check_agent_docs.py
  git diff --check
  git diff --name-only
  ```

  Expected: all selected tests pass; documentation check passes; whitespace check is empty; changed-file allowlist is `src/platform/reference_intelligence/contracts.py`, `src/platform/benchmark/engines/gemini_direct_engine.py`, `tests/test_reference_intelligence.py`, `tests/test_reference_analysis_single_call.py`, and `tests/test_logging_config.py` plus any required AI operations documentation only if the event contract is documented there.
- [PENDING] **AI commit** — create one independent AI commit only after the local gates pass. Do not push, PR, deploy, or submit a production analysis without separate approval.

### Backend repository — `/Users/phw/bukae-backend`

- [PENDING] **Topology/relabel test first** — add `scripts/test_alloy_worker_observability_contract.sh`. It must assert that the Docker keep regex selects `bukae-ai-worker` exactly once; the relabel rules map it to `service=bukae-ai-worker` and `log_type=worker`; and the existing API/monitoring mappings plus `env`, `host_role`, `host`, and `source` remain. Command: `bash scripts/test_alloy_worker_observability_contract.sh`. Expected output: exactly `alloy worker observability contract: PASS` and exit `0`. The authorized monitoring-owner pre-apply proof is:

  ```bash
  socket_source="$(sudo docker inspect bukae-alloy-api --format '{{range .Mounts}}{{if eq .Destination "/var/run/docker.sock"}}{{.Source}}{{end}}{{end}}' 2>/dev/null)"
  worker_name="$(sudo docker ps --filter 'name=^/bukae-ai-worker$' --format '{{.Names}}' 2>/dev/null)"
  if [ "$socket_source" = /var/run/docker.sock ] && [ "$worker_name" = bukae-ai-worker ]; then
    printf 'ALLOY_AI_WORKER_SOCKET_PROOF=PASS\n'
  elif [ "$socket_source" != /var/run/docker.sock ]; then
    printf 'ALLOY_AI_WORKER_SOCKET_PROOF=BLOCKED reason=ALLOY_SOCKET_MOUNT_MISSING\n'
  else
    printf 'ALLOY_AI_WORKER_SOCKET_PROOF=BLOCKED reason=WORKER_NOT_VISIBLE\n'
  fi
  ```

  A BLOCKED result stops the monitoring deployment before config apply; it never affects API/AI rollout or claims GPU coverage. The source commit may be created as dormant mapping before this proof, but reload and active-coverage claims require PASS.
- [PENDING] **Minimum Alloy mapping** — edit `ops/monitoring/alloy/api.alloy::discovery.relabel "bukae_containers"`: extend the existing keep regex, map `container=bukae-ai-worker` to `service=bukae-ai-worker`, and map it to `log_type=worker`. Preserve existing `env=prod`, `host_role=api`, `host=api-ec2`, `source=docker`, container, and stream metadata.
- [PENDING] **Bounded query wrapper and dashboard tests** — add `ops/monitoring/smoke-check.sh::query_loki_worker_observability` immediately after `query_loki` and call it once after generic Loki queries. Its fixed query is `sum(count_over_time({service="bukae-ai-worker",host_role="api",source="docker",log_type="worker"}[5m]))`. Invoke `curl --max-time 5`; parse only `status == "success"`, `.data.resultType == "vector"`, one `.data.result`, a two-element `.value`, and `.value[1]` matching `^(0|[1-9][0-9]*)$` through `jq -er`. Parsed `>0` emits `AI_WORKER_LOG_OBSERVABILITY=PASS`; parsed `0` emits `AI_WORKER_LOG_OBSERVABILITY=BLOCKED reason=WORKER_LOG_STREAM_ABSENT`; curl timeout/nonzero emits `reason=LOKI_TRANSPORT`; non-success JSON, empty/multiple vector, wrong type, missing value, `NaN`, `Inf`, or nondecimal count emits `reason=LOKI_QUERY`. Every branch prints exactly one marker, warns, returns zero, never calls `fail`, and never increments global failures. The harness stubs `curl` for fixtures: nonzero, zero, empty vector, malformed JSON, non-success JSON, wrong result type, missing value, nondecimal count, and timeout; it asserts marker, zero return, and unchanged failures for every fixture. Add textbox variable `reference_analysis_id` with empty current/default and regex `^(?:|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$`. Empty/invalid input becomes a no-match body filter, never an all-worker scan. The worker panel LogQL is `{service="bukae-ai-worker",host_role="api",source="docker",log_type="worker"} | json | reference_analysis_id=~"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$" | reference_analysis_id=~"^${reference_analysis_id:regex}$"`. The new harness requires the variable fields and full expression, tests UUID/empty/invalid rendering, and rejects `reference_analysis_id`, `analysis_id`, `workflow_id`, `project_id`, `run_id`, `trace_id`, `user_id`, or `email` inside any selector braces.
- [PENDING] **Backend local gates** — run:

  ```bash
  bash scripts/test_alloy_worker_observability_contract.sh
  bash scripts/test_loki_readiness.sh
  jq -e 'type == "object" and (.panels | type == "array")' ops/monitoring/grafana/dashboards/bukae-failure-investigation.json >/dev/null && echo grafana-dashboard-json: PASS
  bash -n ops/monitoring/smoke-check.sh
  git diff --check
  ```

  Expected: the new harness prints its exact PASS line; Loki readiness passes; dashboard validation prints `grafana-dashboard-json: PASS`; shell and whitespace checks are clean. Runtime verification command after monitoring-only deployment: `/home/ubuntu/monitoring/smoke-check.sh`, which prints exactly one worker marker from the four fixed outcomes and cannot make the script fail API/AI rollout.
- [PENDING] **Backend commit** — create one independent Backend monitoring commit only after those gates pass. Do not reload/recreate Alloy or deploy monitoring without separate approval.

## Integration and deployment verification

1. After both independent commits are approved for delivery, deploy AI through its existing immutable worker CD only and deploy Backend monitoring through its monitoring-owner path. Do not use an AI/API deploy to reload Alloy.
2. Before declaring collection active, Backend verifies the topology precondition using its own collector Docker socket. If `bukae-ai-worker` is absent, record observability BLOCKED and stop the Loki/Grafana verification; do not substitute the GPU file-tail/tunnel path.
3. With the same-daemon precondition satisfied, Backend runs one bounded read-only Loki count/query scoped to `service=bukae-ai-worker`, then a Grafana smoke with a valid UUID analysis-ID body filter. The base formatter envelope (`timestamp`, `logger`, `level`, `message`, `benchmark_workflow`, `benchmark_step`) is expected separately from the diagnostic metadata: `reference_analysis_id`, `reference_application_attempt`, `validation_path`, `validation_rule`, `expected_category`, `actual_type`, and optional `actual_count`. Empty/invalid dashboard input must return no match, not scan the worker stream.
4. Verify worker container and metrics through existing AI readiness evidence independently. A missing Alloy event, collector reload failure, or Grafana query failure is an observability-only failure: it cannot hide worker readiness or trigger API/AI rollback.
5. AI owns the safe local fixture: `./venv/bin/python -m unittest tests.test_reference_intelligence tests.test_reference_analysis_single_call` must exercise the complete mapping table and terminal matrix, with expected attempt/event counts. Never create, replay, or duplicate a production Reference analysis as this plan's verification mechanism.

## Commit and approval sequence

1. AI TDD commit.
2. Backend monitoring TDD commit.
3. Obtain separate explicit user approval for each push/PR/merge and for every deployment/reload.
4. After approved deployments, run the bounded read-only integration verification above. No retry policy is introduced by this plan.

## Plan self-review

The two repositories have independent commits, tests, and deployment owners.
Every emitted AI diagnostic field has a fixed type and allowlist; unknown errors
produce no additional diagnostic rather than leaking exception text. The plan
preserves the conditional API-EC2 Docker topology, prohibits replacement of
the GPU collector, and contains no API, Supabase, payload, URL, transcript,
Gemini response, or secret handling change.
