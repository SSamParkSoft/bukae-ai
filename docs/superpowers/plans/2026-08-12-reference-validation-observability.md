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
| `validation_path` | `schema_version`, `summary_three_lines`, `transcript_segments`, `transcript_segment_id`, `transcript_time_order`, `framework_stages`, `framework_stage_id`, `framework_stage_time_order`, `framework_stage_segment_reference`, `stage_style`, `style_observation`, `overall_style`, `export_prompt`, `result_size`. |
| `validation_rule` | `version`, `nonempty_text`, `array`, `exact_count_3`, `finite_number`, `unique_id`, `ordered_range`, `known_reference`, `style_intensity`, `max_bytes`. |
| `expected_category` | `VERSION`, `NONEMPTY_TEXT`, `ARRAY`, `EXACT_COUNT_3`, `FINITE_NUMBER`, `UNIQUE_ID`, `ORDERED_RANGE`, `KNOWN_REFERENCE`, `STYLE_INTENSITY`, `MAX_BYTES`. |
| `actual_type` | `NULL`, `OBJECT`, `ARRAY`, `STRING`, `NUMBER`, `BOOLEAN`, `OTHER`. |
| `actual_count` | Omitted unless relevant; integer clamped to `0..1000`. |

`src/platform/reference_intelligence/contracts.py` must extend
`ReferenceIntelligenceContractError` with an optional immutable typed
diagnostic and attach it at each Reference V1 validation failure site. The
engine reads that object only; it must not parse, copy, or log
`str(exception)`, inspect the payload, or duplicate validation rules.
Unknown/unmapped contract errors retain only the existing
`reference_generation_failed` event with
`reference_inner_reason=RESULT_VALIDATION`.

## Repository checklist

### AI repository — `/Users/phw/bukae-ai`

- [PENDING] **Failing typed-metadata tests first** — extend `tests/test_reference_intelligence.py` with representative `build_reference_analysis_result` failures for schema version, three-line summary count, transcript array/type, framework unknown segment reference, style intensity, and size limit. Assert each raised `ReferenceIntelligenceContractError` has exactly the expected fixed diagnostic fields; scalar failures omit `actual_count`, array failures clamp it to `0..1000`, and an explicitly unclassified contract failure has no diagnostic.
- [PENDING] **Terminal event and no-leak tests** — extend `tests/test_reference_analysis_single_call.py::ReferenceAnalysisContractTest` with table-driven terminal failures using the typed contract diagnostics. Capture `log_benchmark_workflow`, require exactly one `reference_result_validation_failed` event before the existing terminal marker, and assert that payload sentinel text, exception-message sentinel text, URL, transcript text, raw payload, and exception fields are absent.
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

- [PENDING] **Topology/relabel test first** — add `scripts/test_alloy_worker_observability_contract.sh`. It must assert that the Docker keep regex selects `bukae-ai-worker` exactly once; the relabel rules map it to `service=bukae-ai-worker` and `log_type=worker`; and the existing API/monitoring mappings plus `env`, `host_role`, `host`, and `source` remain. Command: `bash scripts/test_alloy_worker_observability_contract.sh`. Expected output: exactly `alloy worker observability contract: PASS` and exit `0`. Runtime application remains conditional on proof that the exact API-EC2 Docker socket sees the worker; absence reports `OBSERVABILITY_BLOCKED:WORKER_NOT_VISIBLE`, never a GPU source or AI/API readiness failure.
- [PENDING] **Minimum Alloy mapping** — edit `ops/monitoring/alloy/api.alloy::discovery.relabel "bukae_containers"`: extend the existing keep regex, map `container=bukae-ai-worker` to `service=bukae-ai-worker`, and map it to `log_type=worker`. Preserve existing `env=prod`, `host_role=api`, `host=api-ec2`, `source=docker`, container, and stream metadata.
- [PENDING] **Bounded query wrapper and dashboard tests** — add `ops/monitoring/smoke-check.sh::query_loki_worker_observability` immediately after `query_loki` and call it once after generic Loki queries. Its fixed query is `sum(count_over_time({service="bukae-ai-worker",host_role="api",source="docker",log_type="worker"}[5m]))`. It emits exactly one marker: `AI_WORKER_LOG_OBSERVABILITY=PASS` for parsed nonzero; `AI_WORKER_LOG_OBSERVABILITY=BLOCKED reason=LOKI_TRANSPORT` for curl transport/timeout; `reason=LOKI_QUERY` for a non-success Loki JSON or unparsable count; or `reason=WORKER_LOG_STREAM_ABSENT` for parsed zero. Every branch warns and returns zero without calling `fail` or incrementing failures. Add Grafana textbox variable `reference_analysis_id` with default `.*` and worker-panel LogQL exactly `{service="bukae-ai-worker",host_role="api",source="docker",log_type="worker"} |~ "${reference_analysis_id:regex}"`. The new harness requires that full expression and rejects selector occurrences of `reference_analysis_id`, `analysis_id`, `workflow_id`, `project_id`, `run_id`, `trace_id`, `user_id`, and `email`.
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
3. With the same-daemon precondition satisfied, Backend runs one bounded read-only Loki count/query scoped to `service=bukae-ai-worker`, then a Grafana smoke with an analysis-ID log-body filter. Verify `benchmark_step=reference_result_validation_failed` and only the seven contract fields.
4. Verify worker container and metrics through existing AI readiness evidence independently. A missing Alloy event, collector reload failure, or Grafana query failure is an observability-only failure: it cannot hide worker readiness or trigger API/AI rollback.
5. Never create, replay, or duplicate a production Reference analysis as this plan's verification mechanism. Use a local safe fixture or an already-authorized, non-production validation fixture.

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
