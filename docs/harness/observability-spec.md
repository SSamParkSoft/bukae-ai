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
- planning
  - `planningStatus`
  - `candidateAngles`
  - `decisionCards`
  - `clarifyingQuestions`
  - `readyForApproval`
- generation
  - `generationStatus`
  - `guidePreview`
  - `scriptPreview`
  - `generationQualityReview`
  - `variantBundle`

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
