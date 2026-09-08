# Failure Surfaces

## 유지 source와 의미

- reference: 일반 레퍼런스 분석과 typed source failure.
- intake/planning: reference-template 입력과 finalize. 옛 질문 엔진은 실행하지 않는다.
- generation: guide/script/template 산출물 생성과 검수.

## 구조와 실패 정책

LLM 구조/계약 실패를 저품질 대체 문구로 성공 처리하지 않는다. 공용 timeout/cancel/retry 및 Backend persistence acknowledgement를 유지한다. generationRequestId/preparationId/planning attemptId의 정합성을 보존한다.

옛 project benchmark, PT1/PT2, brief 승인/수정 실행은 제거했다. 해당 요청은 거부되며 새 AI 작업을 예약하지 않는다. SlotReadinessEvaluationError와 PlanningPersistenceResultError는 retained template finalize가 사용하므로 보존한다. 과거에 planning_pt1_failed로 분류하던 readiness 오류의 category 문자열은 이번 정리에서 임의 변경하지 않는다.

Reference source acquisition에서 사용하는 benchmark 이름의 예외는 이름만으로 제거하지 않는다. maximum duration 180초 및 typed source 오류 계약도 그대로다. 옛 benchmark submission callback/credit acknowledgement 실행은 제거하며 Backend DB/정산 로직은 바꾸지 않는다.

## Social external URI delivery

- 활성화된 Instagram/TikTok URI 입력은 Gemini `FileData`를 primary로 사용한다. 첫 URI generation failure가 retryable일 때만 source를 한 번 refresh하고, refreshed URI도 retryable failure일 때만 bounded local download와 Gemini Files fallback을 한 번 사용한다.
- acquisition, URI 후보 구성, parse, canonical validation, prompt/schema 오류와 non-retryable provider failure는 refresh/fallback 없이 기존 benchmark/reference failure surface로 종료한다. Files fallback 자체도 저품질 성공으로 바꾸지 않으며 실패하면 명시적 failure를 반환한다.
- TikTok KVS record는 각 direct URI attempt의 `finally`에서 best-effort cleanup한다. Files fallback은 upload 후 로컬 파일을 제거하고 provider File을 `finally`에서 삭제한다. cleanup 실패는 원래 분석 결과나 failure를 덮어쓰지 않는다.
- URI, KVS record handle, Apify token과 provider payload는 user-facing failure, persistence payload, runtime log, 운영 알림에 포함하지 않는다.

## Reference V1 typed failures

- Temporal `ApplicationError.type`는 `REFERENCE_ANALYSIS_FAILURE`다.
- Parsed Reference V3 canonical validation만 닫힌 field-family replacement로 최대 세 번 보정한다. 매 병합 뒤 전체 V3 validator를 다시 실행하며, 원문 값, Gemini payload, URL, transcript, exception message는 기록하지 않는다. 세 번 뒤에도 Korean narrative quality만 남으면 safe path/rule warning을 남기고 persistable V3 result를 반환한다. 필수 key/JSON shape/primitive type/finite value/transport failure는 warning 성공으로 바꾸지 않고 terminal이다.
- details schema는 `reference-analysis-error.v1`이며 `code`는 `METADATA_UNAVAILABLE`, `DURATION_EXCEEDED`, `SOURCE_UNAVAILABLE` 중 하나다. details에는 `referenceAnalysisId`, `sourceId`, `durationSec`, `maxDurationSec`, `retryable`이 함께 있어야 한다.
- `METADATA_UNAVAILABLE`와 `DURATION_EXCEEDED`는 non-retryable이며 authorization 전 zero credit 경로다. Reference V1의 최대 영상 길이는 180초다.
- 실제 provider/source 장애만 `SOURCE_UNAVAILABLE`로 분류하고 `retryable=true`, caller 최대 3회로 제한한다. Instagram Reels/TikTok의 정상적인 transient local materialization은 이 failure가 아니다.
- malformed/unknown typed failure details의 `INTERNAL` 분류와 authorization 이후 exactly-once credit release/refund는 Backend가 담당한다.
  - YouTube/direct URL은 `yt-dlp` metadata로 길이를 확인하고, Instagram/TikTok 다운로드 파일은 `ffprobe`로 확인한다.

## 운영 알림 규칙

- Backend Controller 레벨 `BusinessException`은 사용자에게는 표준 `ErrorResponse`로 반환하되, 운영자에게는 warning alert를 보낸다.
- 현재 구현은 `SlackWebhookService.sendWarningAlert`를 사용한다. Discord webhook은 추후 별도 formatter와 field length 제한 정책을 둔 뒤 도입한다.
- 알림 context에는 최소 아래 항목을 포함한다.
  - `TraceId`
  - `User`
  - `API` (`METHOD path?query`)
  - `Status`
  - `Error Code`
  - `Client IP`
  - `Why`
  - `Request Payload`
- payload는 가능한 경우 request body snippet을 포함하되, token/password/secret/apiKey 계열 필드는 마스킹하고 길이를 제한한다.
- Slack/외부 알림 실패는 원래 API 응답을 실패시키지 않는다.
