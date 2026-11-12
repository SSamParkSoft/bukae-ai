# Failure Surfaces

## Source access restriction (2026-10-15)

- `SOURCE_AGE_RESTRICTED`: explicit age-restricted provider response; frontend copy is “연령 제한이 있는 영상은 분석할 수 없습니다. 다른 영상 링크를 입력해 주세요.”
- `SOURCE_ACCESS_RESTRICTED`: restricted-page response without a confirmed age reason; frontend copy is “원본 플랫폼에서 접근이 제한된 영상입니다. 공개된 다른 영상 링크를 입력해 주세요.”
- Both codes are non-retryable, preserved through typed workflow failure and public projection. Frontend resources select copy by code; provider descriptions are not displayed. The restriction path stops before Gemini and does not retry or bypass the restriction via another source provider.
- Legacy failure protocol/settlement behavior remains unchanged; the exact additive code contract is documented in `docs/architecture/ai-backend-contracts.md`.

## 유지 source와 의미

- reference: 일반 레퍼런스 분석과 typed source failure.
- intake/planning: reference-template 입력과 finalize. 옛 질문 엔진은 실행하지 않는다.
- generation: guide/script/template 산출물 생성과 검수.

## 구조와 실패 정책

LLM 구조/계약 실패를 저품질 대체 문구로 성공 처리하지 않는다. 공용 timeout/cancel/retry 및 Backend persistence acknowledgement를 유지한다. generationRequestId/preparationId/planning attemptId의 정합성을 보존한다.

옛 project benchmark, PT1/PT2, brief 승인/수정 실행은 제거했다. 해당 요청은 거부되며 새 AI 작업을 예약하지 않는다. SlotReadinessEvaluationError와 PlanningPersistenceResultError는 retained template finalize가 사용하므로 보존한다. 과거에 planning_pt1_failed로 분류하던 readiness 오류의 category 문자열은 이번 정리에서 임의 변경하지 않는다.

Reference source acquisition에서 사용하는 benchmark 이름의 예외는 이름만으로 제거하지 않는다. maximum duration 180초 및 typed source 오류 계약도 그대로다. 옛 benchmark submission callback/credit acknowledgement 실행은 제거하며 Backend DB/정산 로직은 바꾸지 않는다.

## Social external URI delivery

- 활성화된 Instagram/TikTok URI 입력은 생성 전에 크기로 경로를 선택한다. 15,000,000바이트 이하는 원본 URI Direct, 초과 또는 정상 응답의 크기 미확인은 동일 URI 다운로드 후 Files API로 최초 분석한다. 두 경로 모두 applicationAttempt=1이며 Apify source refresh는 하지 않는다.
- HTTP 500과 영상 URI 접근 오류 문구를 포함한 모든 provider 오류는 입력 경로 전환을 일으키지 않는다. 크기 조회의 non-200/206, redirect/접근/타임아웃 실패는 기존 typed source failure로 처리한다. 정상 응답의 크기 헤더 누락·잘못된 값은 실패가 아니라 Files API 선택 조건이다. 공개 오류 코드·프론트 문구 개선은 별도 작업이다.
- CDN의 400/403/404 등 non-200, timeout, 잘못된 HTTPS URI/redirect, 빈 본문, HTML/JSON/HEIC/AVIF 등 지원 MP4 영상 brand/header가 아닌 응답, 허용 파일 크기 초과는 Google 업로드 전에 중단한다. `reference_files_source_failed`에 안전한 reason/http status만 기록하며 원본 게시물 삭제로 단정하지 않는다.
- Files 업로드 후 ACTIVE까지 최대 180초 기다린다. 전송 자리10개는 다운로드 전부터 업로드·로컬 삭제 확인까지 적용하고 준비 대기·분석은 자리 밖에서 수행한다. 자리 대기120초 초과, 디스크 공간·쓰기·로컬 정리 오류는 기존 실패 계약으로 종료하며 RAM/Direct fallback은 없다. FAILED/알 수 없는 상태/준비 시간 초과는 명시적 실패다. Files 재분석에도 최초 Apify duration(Instagram videoDuration, TikTok video.duration)을 그대로 사용하며 ffprobe로 재측정하지 않는다.
- TikTok 새 actor는 KVS record를 만들지 않는다. 기존 prepared source에 KVS handle이 있는 경우 전체 direct/Files 처리가 끝난 뒤 best-effort cleanup한다. 로컬 파일은 업로드 후 제거하며 오류 경로에서도 정리하고, provider File은 준비 대기/분석 실패 시에도 finally에서 삭제한다.
- URI, KVS record handle, Apify token과 provider payload는 user-facing failure, persistence payload, runtime log, 운영 알림에 포함하지 않는다.

## Reference V1 typed failures

- Temporal `ApplicationError.type`는 `REFERENCE_ANALYSIS_FAILURE`다.
- Parsed Reference V3 canonical validation만 닫힌 field-family replacement로 최대 세 번 보정한다. 매 병합 뒤 전체 V3 validator를 다시 실행하며, 원문 값, Gemini payload, URL, transcript, exception message는 기록하지 않는다. 세 번 뒤에도 기존 Korean narrative 검증을 통과하지 못하면 `KOREAN_NARRATIVE_REQUIRED`로 실패한다. 경고 성공으로 저장하지 않는다. 필수 key/JSON shape/primitive type/finite value/transport failure는 warning 성공으로 바꾸지 않고 terminal이다.
- details schema는 `reference-analysis-error.v1`이며 `code`는 `METADATA_UNAVAILABLE`, `DURATION_EXCEEDED`, `SOURCE_UNAVAILABLE` 중 하나다. details에는 `referenceAnalysisId`, `sourceId`, `durationSec`, `maxDurationSec`, `retryable`이 함께 있어야 한다.
- `METADATA_UNAVAILABLE`와 `DURATION_EXCEEDED`는 non-retryable이며 authorization 전 zero credit 경로다. Reference V1의 최대 영상 길이는 180초다.
- 실제 provider/source 장애만 `SOURCE_UNAVAILABLE`로 분류하고 `retryable=true`, caller 최대 3회로 제한한다. Instagram Reels/TikTok의 정상적인 transient local materialization은 이 failure가 아니다.
- malformed/unknown typed failure details의 `INTERNAL` 분류와 authorization 이후 exactly-once credit release/refund는 Backend가 담당한다.
  - 활성 external-URI Instagram/TikTok은 Apify duration을 사용하며 Files API 입력에서도 유지한다. external-URI가 비활성화된 별도 local materialization 경로의 ffprobe 동작은 유지한다.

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

## Typed generation failures (2026-11-12)

- Individual analysis and ideation preserve `KOREAN_NARRATIVE_REQUIRED` for the existing Korean validator and `MODEL_OUTPUT_INVALID` for provider JSON/shape/result-contract failure. Arbitrary `ValueError`, input errors and internal serializer bugs are not model-output errors.
- Structured status 429 remains `PROVIDER_RATE_LIMITED`; 408/5xx and typed provider timeout/transport failures become `PROVIDER_TEMPORARY_ERROR`. Exception messages never determine classification. Source acquisition codes and local storage failure behavior remain unchanged.
- All terminal generation failures have internal `retryable=false` and Temporal `non_retryable=true`. Backend public `errorContract=v2` may separately allow a user-requested new execution; this adds no automatic retry. Existing bounded empty-response and validation repair budgets remain unchanged.
- Provider messages are not included in the activity failure message or envelope. Ideation input validation precedes its output/provider failure boundary.
