# Reference V1 validation observability

## Approved behavior

When Reference V1 exhausts a `RESULT_VALIDATION` failure, the AI worker emits
exactly one `reference_result_validation_failed` structured log event. It is
an additional diagnostic event; the existing terminal
`reference_generation_failed` event and API failure behavior remain unchanged.

The event contains only:

- `reference_analysis_id`
- `reference_application_attempt`
- `validation_path`
- `validation_rule`
- `expected_category`
- `actual_type`
- optional bounded integer `actual_count`

The implementation maps validation failures to fixed allowlists. It never
copies an exception message, payload value, URL, transcript, Gemini response,
or other generated content into any event field.

The typed diagnostic is attached only at Reference V1 validation sites. A
retryable typed validation failure adds no diagnostic event on attempt 1 and
adds one diagnostic plus the existing terminal event on attempt 2. A terminal
error without typed metadata adds no new event. The implementation plan holds
the complete current-site mapping; no taxonomy is inferred in the engine.

## AI ownership and data flow

`src/platform/reference_intelligence/contracts.py` remains the sole source of
validation rules and diagnostic classification. It extends
`ReferenceIntelligenceContractError` with an optional immutable safe diagnostic
object produced by the Reference V1 validation branch that fails. The object
contains only the fixed fields below; validation helpers must attach it at the
failure site and must never derive it from an exception message or a raw
payload after the fact. Unclassified contract failures deliberately have no
diagnostic object.

- `validation_path`: `schema_version`, `summary_three_lines`,
  `transcript_segments`, `transcript_segment_id`, `transcript_time_order`,
  `framework_stages`, `framework_stage_id`, `framework_stage_time_order`,
  `framework_stage_segment_reference`, `stage_style`, `style_observation`,
  `overall_style`, `export_prompt`, `result_size`.
- `validation_rule`: `version`, `nonempty_text`, `array`, `exact_count_3`,
  `finite_number`, `unique_id`, `ordered_range`, `known_reference`,
  `style_intensity`, `max_bytes`.
- `expected_category`: `VERSION`, `NONEMPTY_TEXT`, `ARRAY`, `EXACT_COUNT_3`,
  `FINITE_NUMBER`, `UNIQUE_ID`, `ORDERED_RANGE`, `KNOWN_REFERENCE`,
  `STYLE_INTENSITY`, `MAX_BYTES`.
- `actual_type`: `NULL`, `OBJECT`, `ARRAY`, `STRING`, `NUMBER`, `BOOLEAN`,
  `OTHER`.

`src/platform/benchmark/engines/gemini_direct_engine.py` owns only event
emission inside `_run_reference_single_call`: after
`build_reference_analysis_result(...)` raises and before the existing terminal
`log_benchmark_workflow(... step="reference_generation_failed")` call, it
consumes the typed diagnostic object when present. It must not parse
`str(exception)`, inspect the raw result, or duplicate contract validation
rules. The event has no database, API, Supabase, or persistence contract
change.

`src/platform/benchmark/workflow_logging.py::log_benchmark_workflow` owns the
existing structured event envelope (`benchmark_workflow=true` and
`benchmark_step`). `src/utils/logging_config.py::BukaeJsonFormatter` preserves
the allowlisted extra fields as top-level JSON fields.

## Backend monitoring ownership and topology contract

Backend owns `ops/monitoring/alloy/api.alloy::discovery.relabel
"bukae_containers"`: it may add `bukae-ai-worker` to the Docker keep regex,
map that container to `service=bukae-ai-worker`, and map it to
`log_type=worker`. Its existing fixed labels are `env=prod`,
`host_role=api`, `host=api-ec2`, and `source=docker`.

This collector path is valid only when `bukae-ai-worker` is visible through the
exact Docker socket mounted by
`ops/monitoring/docker-compose.yml::services.alloy-api`. That monitoring
service, its effective-config reload/recreate, and its deployment are Backend
owned. It does not replace the separate GPU file-tail/tunnel path and makes no
claim that GPU worker collection is currently configured.

Backend also owns the bounded Loki smoke through
`ops/monitoring/smoke-check.sh::query_loki` and the dashboard query surface in
`ops/monitoring/grafana/dashboards/bukae-failure-investigation.json`. The
new `query_loki_worker_observability` wrapper sits immediately after
`query_loki`, runs once after generic Loki queries, and emits exactly one of:
`AI_WORKER_LOG_OBSERVABILITY=PASS`, or `AI_WORKER_LOG_OBSERVABILITY=BLOCKED`
with `reason=LOKI_TRANSPORT`, `LOKI_QUERY`, or `WORKER_LOG_STREAM_ABSENT`.
Every branch warns and returns zero without calling `fail` or incrementing
failures. The analysis ID is a log-body pipeline filter, never a Loki label;
the worker panel expression is
`{service="bukae-ai-worker",host_role="api",source="docker",log_type="worker"} | json | reference_analysis_id=~"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$" | reference_analysis_id=~"^${reference_analysis_id:regex}$"`.
The textbox default/current value is empty and its accepted form is empty or a
lowercase UUID; empty and invalid values yield no match, never a broad worker
log scan. Before a monitoring deployment, the monitoring owner proves the
Alloy container mounts the exact host Docker socket and that daemon sees the
exact running worker name. BLOCKED stops monitoring config application only.
Absent query results, Alloy readiness failure, or reload failure produces an
observability-blocked result only; it must not alter AI worker readiness, API
rollout, or either product's deployment outcome.

## Test and deployment contract

AI tests cover representative typed metadata emitted at the validation site,
the optional bounded count, no-diagnostic unknown fallback, and assertions that
payload text, exception messages, URLs, and Gemini content are absent. Backend
tests cover the Docker allowlist/relabel mapping, a bounded
`service=bukae-ai-worker` Loki count/query wrapper that distinguishes
transport/query failure from an empty result, and a Grafana analysis-ID
body-filter smoke. Deployment order is independent: the AI event can deploy
without the collector change, and the collector may deploy only through
Backend monitoring ownership. The combined verification is successful only
when a deliberately generated safe fixture produces one searchable event with
the fixed fields; it never requires a production reference submission.

## Failure handling

If AI cannot classify a contract error safely, it emits the existing terminal
event only; it must not log the exception message. If the backend collector
cannot see the worker's Docker daemon, it reports observability blocked and
retains the current GPU-path boundary rather than silently assigning
`host_role=gpu` or fabricating a file path.

## Self-review

The design has one AI log event and no behavioral retry, API, storage, or
payload change. All diagnostic values are allowlisted or bounded numeric
metadata. `service=bukae-ai-worker` is source-proven by the AI deploy helper;
`host_role=api`, `source=docker`, and collector lifecycle are Backend-owned
and conditional on same-daemon visibility. No placeholder or unowned
monitoring mutation remains in this design.
