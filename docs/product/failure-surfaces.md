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

## fallback 규칙

- OCR 실패 시 visual + audio 중심 분석으로 전환한다.
- STT 실패 시 OCR + visual 중심 분석으로 전환한다.
- OCR/STT가 모두 약하면 비언어적 구조 분석 중심으로 질문 전략을 바꾼다.
- fallback은 분석 축소가 아니라 질문 전략 변경으로 이어져야 한다.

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
