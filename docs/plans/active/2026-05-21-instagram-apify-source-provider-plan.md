# Instagram Apify Source Provider Implementation Plan

Status: deployed to GPU worker / production source resolution observed / token rotation and observation pending
Created at: 2026-05-21
Owner: bukae-ai
Related incident: `bukae-backend/docs/plans/active/2026-05-21-benchmark-cookie-auth-incident-plan.md`

## 1. 배경

현재 Instagram 벤치마크 분석은 `source_materializer.py`에서 `gallery-dl` 또는 `yt-dlp`를 실행하고,
필요하면 `instagram_cookies_file`을 붙여 원본 영상을 로컬 파일로 만든다.

최근 운영 로그에서 Instagram 분석이 다음 단계에서 실패했다.

```text
stage=source_materialization
BenchmarkSourceAuthenticationError:
Instagram cookies file does not contain sessionid
failure_category=benchmark_source_auth_required
retryable=false
```

이 실패는 Gemini 분석, Temporal 실행, Supabase 업로드, 프론트 polling 문제가 아니다. Instagram 쿠키 파일이
로그인 세션을 담고 있지 않아 원본 다운로드 전 preflight에서 막힌 것이다.

Apify `apify/instagram-reel-scraper` smoke 결과:

- direct Reel URL 입력 성공
- dataset item 1건 반환
- `videoUrl` 반환
- `videoUrl`을 GPU 서버에서 `curl -L`로 실제 MP4 다운로드 성공
- 검증 파일:
  - size: 약 4.7 MB
  - duration: 약 25.94초
  - video: h264, 720x1280
  - audio: aac

따라서 Instagram은 쿠키 기반 local downloader를 기본 경로로 유지하기보다 Apify provider로 대체한다.

## 2. 결정

Instagram URL의 source materialization 기본 provider를 Apify로 전환한다.

```text
Instagram URL
  -> Apify Instagram Reel Scraper
  -> dataset item에서 videoUrl 추출
  -> videoUrl 즉시 다운로드
  -> 로컬 source.mp4 생성
  -> ffprobe duration 검증
  -> Supabase source video upload
  -> Gemini inline_data 분석 경로 재사용
```

TikTok은 현행 구조를 유지한다.

```text
TikTok URL
  -> no-cookie local downloader
  -> 실패 시 cookie retry
```

YouTube도 현행 구조를 유지한다.

## 3. 목표

### 제품 목표

- Instagram 벤치마크 분석에서 운영자 쿠키 교체 의존도를 제거한다.
- 사용자가 Instagram Reel/Post URL을 제출했을 때 쿠키 상태와 무관하게 분석 성공률을 높인다.
- 원본 영상 Supabase 업로드와 프론트 source video payload 계약은 유지한다.
- 기존 Gemini direct 분석 품질과 분석 결과 DTO를 바꾸지 않는다.

### 기술 목표

- `prepare_benchmark_source()`의 외부 반환 계약 `PreparedBenchmarkSource`를 유지한다.
- Instagram만 Apify provider를 사용하고, TikTok/YouTube는 기존 경로를 깨지 않는다.
- Apify token, 요청 비용, provider latency, 실패 원인을 관측 가능하게 남긴다.
- Apify 실패는 기존 실패 분류 체계에서 source acquisition 실패로 명확히 분류한다.
- `videoUrl`은 임시 URL로 간주하고 반드시 즉시 로컬 다운로드한다.

## 4. 비목표

- 프론트 수정은 하지 않는다.
- Gemini 분석 prompt/schema는 바꾸지 않는다.
- Apify `includeDownloadedVideo=true`는 1차 구현에서 사용하지 않는다.
- Instagram 자동 로그인, 서버 브라우저 쿠키 export, 계정 비밀번호 저장은 구현하지 않는다.
- TikTok을 Apify로 전환하지 않는다.
- Apify 결과의 caption/transcript로 기존 Gemini 분석을 대체하지 않는다.

## 5. 현재 코드 경계

핵심 경로:

```text
GeminiDirectBenchmarkAnalysisEngine._analyze_sync()
  -> prepare_benchmark_source()
    -> _prepare_benchmark_source_unlimited()
      -> _download_local_video_source()
      -> _find_downloaded_video()
      -> _probe_local_video_duration_sec()
  -> create_benchmark_source_video_asset()
  -> create_benchmark_thumbnail_asset()
  -> Gemini inline_data input
```

기존 Instagram local downloader는 아래 provider command를 사용한다.

```text
gallery-dl --dest <work_dir> --filename source.{extension} [--cookies <file>] <url>
yt-dlp --no-playlist --paths <work_dir> --output source.%(ext)s [--cookies <file>] <url>
```

변경 후 Instagram에서는 `_download_local_video_source()` 진입 초기에 Apify provider를 사용한다.

## 6. 설정 추가

`src/utils/settings.py`에 추가한다.

```python
apify_token: str = ""
instagram_source_provider: str = "apify"
apify_instagram_actor_id: str = "apify/instagram-reel-scraper"
apify_instagram_max_total_charge_usd: float = 0.05
apify_instagram_timeout_seconds: float = 120.0
apify_instagram_download_timeout_seconds: float = 180.0
apify_instagram_include_transcript: bool = False
apify_instagram_include_downloaded_video: bool = False
```

Provider policy:

| Setting | Meaning |
| --- | --- |
| `instagram_source_provider=apify` | Instagram은 Apify만 사용한다. |
| `instagram_source_provider=local` | 운영상 긴급 rollback용으로 기존 local downloader를 사용한다. |
| `instagram_source_provider=apify,local` | Apify 실패 시 local downloader fallback을 허용한다. 1차 운영 기본값으로는 권장하지 않는다. |

기본값은 `apify`로 둔다. 단, token이 없으면 명시적으로 실패시키거나 local fallback을 허용할지 결정해야 한다.

권장:

```text
production: instagram_source_provider=apify
local/dev: instagram_source_provider=local
```

이를 위해 default는 안전한 개발 호환성을 고려해 `local`로 두고, GPU production `.env`에서 `apify`로 설정하는 방안도 가능하다. 최종 구현 시 현재 운영 의도를 반영해 결정한다.

## 7. 신규 모듈 설계

새 파일:

```text
src/platform/benchmark/apify_instagram_source.py
```

주요 API:

```python
class ApifyInstagramSourceError(BenchmarkSourceDownloaderError):
    pass

class ApifyInstagramAuthError(ApifyInstagramSourceError):
    pass

class ApifyInstagramBudgetExceededError(ApifyInstagramSourceError):
    pass

class ApifyInstagramTimeoutError(ApifyInstagramSourceError):
    pass

def download_instagram_source_with_apify(
    *,
    source_url: str,
    output_dir: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> Path:
    ...
```

역할:

1. Apify token 확인
2. Actor 입력 payload 생성
3. Apify API 호출
4. dataset item 검증
5. `downloadedVideo` 또는 `videoUrl` 선택
6. 선택 URL을 로컬 `source.mp4`로 다운로드
7. 다운로드 결과 파일 반환

## 8. Apify 호출 방식

1차 구현은 동기 호출을 사용한다.

```http
POST /v2/acts/apify~instagram-reel-scraper/run-sync-get-dataset-items
```

Query:

```text
token=<APIFY_TOKEN>
maxItems=1
maxTotalChargeUsd=<settings.apify_instagram_max_total_charge_usd>
clean=true
```

Body:

```json
{
  "username": ["<instagram reel/post url>"],
  "resultsLimit": 1,
  "includeTranscript": false,
  "includeSharesCount": false,
  "includeDownloadedVideo": false
}
```

동기 호출을 먼저 쓰는 이유:

- 현재 direct Reel URL 1건 smoke에서 충분히 빠르게 성공했다.
- 구현량이 작다.
- Temporal activity timeout 600초 안에서 관리 가능하다.
- 장애 시 source materialization 단계에서 명확히 실패시킬 수 있다.

단, 향후 대량 처리나 latency가 불안정해지면 비동기 run/polling으로 전환한다.

## 9. 다운로드 URL 선택 정책

우선순위:

1. `downloadedVideo`
2. `videoUrl`

1차 구현에서는 `includeDownloadedVideo=false`이므로 보통 `videoUrl`을 사용한다.

검증 규칙:

- URL이 비어 있으면 실패
- URL scheme은 `http` 또는 `https`
- URL은 로그에 전체 출력하지 않는다. 도메인과 presence 정도만 남긴다.
- `curl` 대신 Python `requests.get(stream=True)` 사용을 권장한다.
- `Content-Type`이 `video/*`가 아니어도 Instagram CDN은 헤더가 흔들릴 수 있으므로 파일 signature/ffprobe 검증을 최종 기준으로 삼는다.

## 10. 로컬 파일 생성 정책

저장 위치:

```text
<settings.temp_dir>/benchmark_sources/<project_id>/<benchmark_submission_id>/source.mp4
```

기존 `_source_work_dir()`를 그대로 사용한다.

다운로드 구현:

- `requests.get(url, stream=True, timeout=(10, download_timeout))`
- User-Agent: `Mozilla/5.0 ...`
- redirect 허용
- 최대 파일 크기 guard 추가 검토
- 임시 파일 `source.mp4.part`로 다운로드 후 성공 시 rename
- 실패 시 `.part` 삭제

최종 검증은 기존 `_probe_local_video_duration_sec()`와 `_validate_video_duration()`이 담당한다.

## 11. 실패 분류

Apify provider 실패는 기존 source failure 체계에 들어가야 한다.

권장 mapping:

| Case | Exception | Failure category expectation |
| --- | --- | --- |
| `APIFY_TOKEN` 없음 | `BenchmarkSourceAuthenticationError` 또는 dedicated auth error | `benchmark_source_auth_required` 또는 새 `benchmark_source_provider_auth_failed` |
| 401/403 | provider auth error | provider auth failure |
| 402/payment required | provider billing error | 새 `benchmark_source_provider_billing_required` 권장 |
| 429/rate limited | `BenchmarkSourceRateLimitedError` | `benchmark_source_rate_limited` |
| Apify timeout | `BenchmarkSourceDownloadTimeoutError` | `benchmark_source_download_timeout` |
| no items / no videoUrl | `BenchmarkSourceDownloaderError` | `benchmark_source_download_failed` |
| downloaded file too long | existing `BenchmarkSourceDurationExceededError` | existing duration failure |

1차 구현에서 backend failure category 추가까지 동시에 하기 부담스럽다면, Python 예외 메시지에 provider code를 명확히 넣고 기존 category로 분류한다.

다만 운영 가시성 기준으로는 아래 신규 category를 backend와 dashboard에 추가하는 것이 좋다.

```text
benchmark_source_provider_auth_failed
benchmark_source_provider_billing_required
benchmark_source_provider_no_video_url
```

## 12. 관측성

로그는 token, videoUrl 전체, cookie 값, Apify raw payload 전체를 남기지 않는다.

성공 로그:

```text
[ApifyInstagramSource] source resolved
project_id=<id>
benchmark_submission_id=<id>
actor_id=apify/instagram-reel-scraper
items=1
selected_url_field=videoUrl
short_code=<shortCode>
owner_username=<ownerUsername>
video_duration=<duration>
download_size_bytes=<size>
elapsed_ms=<ms>
```

실패 로그:

```text
[ApifyInstagramSource] source resolution failed
project_id=<id>
benchmark_submission_id=<id>
http_status=<status>
error_type=<apify_error_type>
retryable=<bool>
elapsed_ms=<ms>
```

Metrics 후보:

- `bukae_benchmark_source_provider_attempt_total{platform="INSTAGRAM",provider="apify",result=...}`
- `bukae_benchmark_source_provider_latency_ms{platform="INSTAGRAM",provider="apify"}`
- `bukae_benchmark_source_provider_download_bytes{platform="INSTAGRAM",provider="apify"}`
- `bukae_benchmark_source_provider_cost_cap_usd{platform="INSTAGRAM",provider="apify"}`

1차 구현에서는 로그 + 기존 activity duration/failure metric만으로 시작하고, dashboard 후속 작업으로 metric을 추가해도 된다.

## 13. 보안

- `APIFY_TOKEN`은 `.env`, GitHub Actions secret, SSM Parameter Store 중 하나로 관리한다.
- 토큰은 로그에 절대 출력하지 않는다.
- 현재 채팅에 노출된 테스트 토큰은 운영 반영 전 rotate한다.
- Apify `videoUrl`은 서명 URL일 수 있으므로 raw URL 전체를 로그에 남기지 않는다.
- Apify raw dataset 전체를 persistence payload에 저장하지 않는다. 필요한 metadata만 token probe 또는 trace에 제한적으로 둔다.

## 14. 비용 제어

필수 guard:

```text
maxItems=1
maxTotalChargeUsd=0.05
includeDownloadedVideo=false
includeTranscript=false
includeSharesCount=false
```

이 설정은 direct Reel/Post URL 1건을 처리하는 베타 운영에 맞춘다.

비용이 실제로 안정화되면:

- provider별 평균 비용
- 성공률
- 실패 category
- video size
- Apify run latency

를 보고 `maxTotalChargeUsd`를 조정한다.

## 15. 구현 단계

### Phase 1. Provider 모듈 추가

- `src/platform/benchmark/apify_instagram_source.py` 생성
- Apify API request/response parser 구현
- `videoUrl` 다운로드 구현
- token/video URL masking helper 구현
- 단위 테스트 작성

### Phase 2. Source materializer 통합

- `_download_local_video_source()` 또는 그 앞 단계에서 Instagram provider routing 추가
- Instagram `apify` 경로에서는 cookie validation을 타지 않게 한다.
- TikTok cookie retry 경로는 유지한다.
- `PreparedBenchmarkSource` 반환 구조는 그대로 유지한다.

권장 의사 코드:

```python
if _is_instagram_source(source_url, platform_type):
    if _instagram_source_provider_policy().uses_apify:
        try:
            download_instagram_source_with_apify(...)
            return
        except BenchmarkSourceDownloaderError:
            if not policy.allows_local_fallback:
                raise
    if policy.allows_local:
        return _download_with_local_providers(...)
```

### Phase 3. 설정/배포

- `.env.example`에 Apify 관련 변수 추가
- GPU 서버 `.env`에 `APIFY_TOKEN`과 `INSTAGRAM_SOURCE_PROVIDER=apify` 설정
- 현재 노출된 테스트 token은 rotate 후 반영
- worker 재시작

### Phase 4. 검증

Local tests:

```bash
./venv/bin/python -m unittest tests.test_benchmark_source_materializer
./venv/bin/python -m unittest discover -s tests
```

GPU smoke:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python -m unittest tests.test_benchmark_source_materializer'
```

Production smoke:

1. Instagram Reel URL 제출
2. worker log에서 Apify provider 성공 확인
3. `source_materialization` 이후 `gemini_token_count` / `gemini_generate_content`로 진행 확인
4. Supabase source video upload 완료 확인
5. 프론트 benchmark-analysis source video URL 표시 확인

## 16. 테스트 케이스

추가할 단위 테스트:

- Apify token 없을 때 명확히 실패
- Apify 402 응답이 billing/provider failure로 분류
- Apify 429 응답이 rate limited로 분류
- dataset item이 비어 있으면 실패
- item에 `videoUrl` 없으면 실패
- `downloadedVideo`가 있으면 `videoUrl`보다 우선
- `videoUrl` 다운로드 성공 시 `source.mp4` 생성
- 다운로드 중 timeout 발생 시 download timeout
- Instagram provider가 `apify`일 때 cookie file validation을 호출하지 않음
- `instagram_source_provider=local`이면 기존 gallery-dl/yt-dlp 경로 유지
- `instagram_source_provider=apify,local`이면 Apify 실패 후 local fallback 수행
- TikTok 기존 no-cookie -> cookie retry 테스트 유지

## 17. 운영 Rollback

즉시 rollback 방법:

```env
INSTAGRAM_SOURCE_PROVIDER=local
```

이후 worker restart.

Rollback 시 기대 동작:

- 기존 `gallery-dl/yt-dlp + instagram_cookies_file` 경로로 복귀
- 쿠키가 유효하지 않으면 다시 `benchmark_source_auth_required`가 발생할 수 있음

Rollback은 기능 복구라기보다 Apify 장애/비용 사고 시 임시 회피책이다.

## 18. 리스크

| Risk | Severity | Detail | Mitigation |
| --- | --- | --- | --- |
| Apify 장애 | High | Instagram 전체 분석이 provider에 의존한다. | `instagram_source_provider=apify,local` fallback 또는 `local` rollback 유지 |
| Apify 비용 증가 | High | 잘못된 profile URL이나 limit 누락 시 과금 확대 가능 | `maxItems=1`, URL validation, `maxTotalChargeUsd` 필수 |
| `videoUrl` 만료 | Medium | Apify CDN/Instagram CDN URL은 장기 보관용이 아니다. | 즉시 다운로드 후 Supabase 저장 |
| 응답 schema 변경 | Medium | Actor output field가 바뀔 수 있다. | parser를 defensive하게 작성하고 raw field presence test 추가 |
| Provider auth/token 문제 | Medium | token 누락/만료/결제 문제 발생 가능 | provider auth/billing failure category와 alert 추가 |
| 프론트 source asset 누락 | Medium | local file 생성 실패 시 Supabase upload도 없다. | 기존 `create_benchmark_source_video_asset()` 경로 재사용 |
| 중복 비용 | Low | 재시도마다 Apify run이 새로 과금될 수 있다. | Temporal retry 정책과 provider failure retryable 여부 조정 |

## 19. 완료 기준

- Instagram source materialization이 Apify provider로 동작한다.
- Instagram cookie file이 없어도 Instagram Reel benchmark smoke가 성공한다.
- 다운로드된 파일이 Supabase source video upload와 Gemini inline_data 분석 경로를 통과한다.
- TikTok/YouTube 테스트가 기존 동작을 유지한다.
- Apify token/video URL이 로그에 노출되지 않는다.
- 실패 시 provider 원인이 failure investigation 로그에서 구분된다.
- GPU production smoke 1건 이상 성공 후 24시간 동안 Instagram cookie missing failure가 재발하지 않는다.

## 20. Local Implementation Result

Implemented on 2026-05-21:

- Added `src/platform/benchmark/apify_instagram_source.py`.
- Added `INSTAGRAM_SOURCE_PROVIDER=apify` configuration and Apify runtime settings.
- Routed Instagram source materialization through Apify by default.
- Kept `INSTAGRAM_SOURCE_PROVIDER=local` rollback path.
- Kept `INSTAGRAM_SOURCE_PROVIDER=apify,local` fallback path.
- Preserved TikTok no-cookie then cookie retry behavior.
- Preserved YouTube direct/probe behavior.
- Added provider-specific failure categories:
  - `benchmark_source_provider_auth_failed`
  - `benchmark_source_provider_billing_required`
  - `benchmark_source_provider_response_invalid`
- Updated source-auth health so Instagram is not marked unhealthy when managed Apify provider is active.
- Updated persistence suggested actions for provider auth/billing/response failures.

Local validation:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_benchmark_source_materializer tests.test_failure_classification tests.test_source_auth_health tests.test_project_persistence_payloads
./venv/bin/python -m unittest discover -s tests
```

Results:

- agent docs check: pass
- targeted tests: `Ran 74 tests`, `OK`
- full tests: `Ran 425 tests`, `OK (skipped=5)`

## 21. GPU Deployment Result

Deployed on 2026-05-21:

- Copied the Apify provider implementation and related benchmark source materializer changes to the GPU worker host.
- Configured the worker to treat Instagram source auth as a managed provider instead of a cookie-file health dependency.
- Restarted the Temporal worker after deployment.
- Verified production logs showing successful Instagram source resolution:

```text
[ApifyInstagramSource] source resolved
actor_id=apify/instagram-reel-scraper
items=1
selected_url_field=videoUrl
download_size_bytes=<observed>
```

Observed runtime behavior:

- Instagram cookie-file validation is no longer required for Instagram source acquisition.
- Source video upload to Supabase completed after Apify download.
- Benchmark analysis continues through the Gemini inline input path.

Remaining active work:

- Rotate the Apify token that was exposed during manual smoke testing.
- Keep observing production Instagram Reel benchmark smoke results.
- Confirm no `benchmark_source_auth_required` failure recurs for Instagram cookie/session reasons.
- Confirm provider auth/billing/response failures are searchable in failure investigation logs.
- Move this plan to `docs/plans/completed` after token rotation and operational signoff.
