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

## tracing 규칙

- 같은 단계의 로그, persistence payload, API surface는 같은 source 값을 공유해야 한다.
- revision loop는 `planningSessionId`와 `briefVersionId`의 변화를 함께 추적해야 한다.
