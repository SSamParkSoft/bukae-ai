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

## benchmark source 제한

- `benchmark_source_too_long`
  - source: `benchmark`
  - retryable: `false`
  - summary: `영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다.`
  - suggestedAction: `1분 30초 이하의 레퍼런스 영상 URL로 다시 시도해 주세요.`
  - 기준: 레퍼런스 원본 길이가 90초를 초과하면 Gemini 분석 전에 실패 처리한다.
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
