# Failure Surfaces

## source -> 사용자 의미

- `benchmark`, `reference`, `category`
  - URL 입력 및 멀티모달 분석 단계 surface
- `intake`
  - 고정 입력 수집 단계 surface
- `planning`
  - 대화형 기획 보조와 꼬리질문 단계 surface
- `generation`
  - 산출물 생성 및 검수 단계 surface

## 구조 복구 규칙

- LLM 분석/기획/생성 결과가 필수 구조를 만족하지 못하면 저품질 대체 문구로 성공 처리하지 않는다.
- 구조 복구는 JSON shape, 필수 필드, failure source, retryability 정리에 한정한다.
- CTA, 영상 구조, 바이럴 포인트, PT1/PT2 질문, 최종 기획안, 촬영가이드 같은 의미 판단은 LLM schema/evaluator가 담당한다.
- LLM 재시도 후에도 의미 산출물이 부족하면 해당 단계 failure surface를 반환한다.

## UX 규칙

- retryable failure는 같은 단계에서 다시 시도할 수 있어야 한다.
- non-retryable failure는 이유와 필요한 조치가 명확해야 한다.
- 로그, persistence payload, frontend banner가 같은 source/category를 사용해야 한다.
- PT1 질문 생성은 intake 제출 직후 실행되더라도 실패 source를 `planning`으로 기록한다.
- retryable LLM failure는 workflow를 즉시 fail-close하지 않고 다음 retry signal을 받을 수 있어야 한다.
- benchmark failure는 queued signal의 정확한 `benchmarkSubmissionId`를 root와 nested persistence payload에
  포함해야 한다. Backend acknowledgement가 `FAILED` projection과 credit settlement를 확인하기 전에는
  failure persistence 성공으로 표시하지 않는다. 잘못된 ack는 재시도 가능한 persistence 경로로 남긴다.

## Retry 계약

- planning retry는 backend의 `POST /api/v1/projects/{projectId}/planning/retry`가 최신 intake context를 재사용한다.
- generation retry는 backend의 `POST /api/v1/projects/{projectId}/generations`가 새 generation request를 만든다.
- AI worker는 retryable failure를 저품질 fallback 성공으로 바꾸지 않는다.
- planning retry signal은 Spring이 발급한 `normalizedPayload.__retryAttemptId`를 포함한다.
- AI worker는 planning result/failure persistence payload에 `attemptId`를 그대로 전달한다.
- Spring은 `attemptId`가 현재 planning active attempt와 다르면 stale callback으로 무시한다.
- generation은 `generationRequestId`가 attempt fence이며, Spring이 현재 active request가 아닌 완료/실패 callback을 무시한다.
- prompt/schema 계약 오류는 `llm_contract_failed` 또는 stage별 contract category로 분류해 운영자가 원인을 추적할 수 있게 한다.

## benchmark source 제한

- `benchmark_source_too_long`
  - source: `benchmark`
  - retryable: `false`
  - summary: `영상이 3분을 초과했습니다. 3분 이하 영상만 분석할 수 있습니다.`
  - suggestedAction: `3분 이하의 레퍼런스 영상 URL로 다시 시도해 주세요.`
  - 기준: 레퍼런스 원본 길이가 180초를 초과하면 Gemini 분석 전에 실패 처리한다.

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
