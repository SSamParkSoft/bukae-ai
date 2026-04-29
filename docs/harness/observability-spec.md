# Observability Spec

## 문서 목적

- 하네스가 어떤 식별자와 상태 키를 추적해야 end-to-end 문제를 진단할 수 있는지 정의한다.

## 필수 correlation key

- `projectId`
- `benchmarkSubmissionId`
- `planningSessionId`
- `briefVersionId`
- `generationRequestId`

## 단계별 필수 observable

- benchmark
  - `analysisStatus`
  - `hookSummary`
  - `benchmarkProfile`
  - `benchmarkDna`
  - `latency_trace`
- planning
  - `planningStatus`
  - `candidateAngles`
  - `decisionCards`
  - `clarifyingQuestions`
  - `canonicalSlotState`
  - `readyForApproval`
  - `planning_surface`
  - `evaluation_trace`
  - `latency_trace`
- generation
  - `generationStatus`
  - `guidePreview`
  - `scriptPreview`
  - `generationQualityReview`
  - `variantBundle`
  - `qa_surface`
  - `evaluation_trace`
  - `latency_trace`

## generation LLM observability

generation LLM 호출은 prompt별 비용과 context 압축 효과를 추적할 수 있어야 한다.

- prompt identity
  - `prompt_name`
  - `route`
  - `model`
  - `schema_keys`
- prompt size
  - `prompt_chars`
  - `system_instruction_chars`
  - `prompt_tokens`
  - `total_tokens`
- output / reasoning tokens
  - `output_tokens`
  - `thoughts_tokens`
- cache and billing
  - `cached_tokens`
  - `billable_input_tokens`
  - `billable_output_tokens`
  - `cache_hit_ratio`
  - `estimated_cost_usd`
- generation compaction
  - `source_context_chars`
  - `compact_context_chars`
  - `compression_ratio`
  - `grounded_fact_count`
  - `benchmark_total_cuts`
  - `story_pattern_count`

`prompt_name=unknown`은 운영 진단 실패로 본다. 모든 generation prompt 호출은 `generation_polish_prompt`, `generation_hook_polish_prompt`, `output_reviewer_prompt`처럼 실제 prompt name을 남겨야 한다.

`cached_tokens`와 `cache_hit_ratio`는 implicit caching 관측값으로 사용한다. 명시적 context caching 도입 여부는 compaction 적용 후 실제 hit ratio, p95 latency, estimated cost를 보고 결정한다.

## latency_trace 표준

- 모든 단계는 공통 `latency_trace` shape를 사용한다.
- 필수 필드
  - `trace_version`
  - `stage`
  - `source`
  - `observed_at`
  - `total_latency_ms`
  - `segment_count`
  - `segments`
- `segments[]`는 최소 1개 이상이어야 하며, 기본 fallback은 `end_to_end` 1개 세그먼트다.
- planning은 `planning_artifacts.latency_trace`와 `planning_surface.latency_trace`를 함께 유지한다.
- generation은 `guide_preview.latency_trace`와 `guide_preview.qa_surface.latency_trace`를 함께 유지한다.
- benchmark는 `analysisRawPayload.latency_trace`와 `evaluationTrace.latencyTrace`를 함께 유지한다.

## failure observability

- `failure.source`
- `failure.category`
- `failure.retryable`
- `failure.suggestedAction`
- `lastErrorCode`
- `lastErrorMessage`

## business exception alert observability

- Backend Controller 레벨 `BusinessException`은 frontend가 화면에서 놓치기 쉬운 4xx 상태 전이 오류를 운영자가 바로 볼 수 있도록 warning alert를 보낸다.
- Slack alert context 필수 항목
  - `TraceId`
  - `User`
  - `API`
  - `Status`
  - `Error Code`
  - `Client IP`
  - `Why`
  - `Request Payload`
- `Request Payload`는 backend에서 body가 캐싱된 경우에만 포함되며, 민감 필드 마스킹과 길이 제한을 적용한다.
- Discord alert는 아직 도입하지 않는다. 도입 시 Discord embed 제한(`field.value` 1024자, 전체 embed 6000자)을 기준으로 별도 formatter를 둔다.

## tracing 규칙

- 같은 단계의 로그, persistence payload, API surface는 같은 source 값을 공유해야 한다.
- revision loop는 `planningSessionId`와 `briefVersionId`의 변화를 함께 추적해야 한다.
