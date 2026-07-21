# Benchmark Analysis Runtime

이 문서는 현재 benchmark URL 분석 화면과 `analysisRawPayload.normalized_analysis_tabs`의 런타임 계약을 정리한다.

현재 기본 분석 엔진은 Gemini direct video analysis다. 기존 Ray actor, FrameBank, YOLO, OCR, CLIP, scene capture 기반 정량 분석 경로는 active runtime에서 제거했다.

소스 입력 방식은 플랫폼별로 다르다.

- YouTube: URL을 Gemini에 직접 전달한다.
- Instagram/TikTok: `gallery-dl`로 원본 영상을 임시 다운로드한 뒤 Gemini Files API에 업로드하고, 업로드된 file URI를 Gemini 분석에 전달한다.

## 사용자 흐름

```mermaid
flowchart TD
    A["Benchmark URL 입력"] --> B["Gemini direct video analysis"]
    B --> C["structured JSON 응답"]
    C --> D["Gemini frontend normalizer"]
    D --> E["normalized_analysis_tabs"]
    E --> F["backend persistence"]
    F --> G["analysis page / planning PT1"]
```

## Runtime 경계

핵심 파일:

- `src/platform/benchmark/benchmark_runtime.py`
  - Temporal activity가 호출하는 benchmark runtime entrypoint
  - fixture 요청을 제외하면 항상 Gemini direct engine을 호출한다.
- `src/platform/benchmark/engines/gemini_direct_engine.py`
  - YouTube는 Gemini에 원본 URL과 structured prompt를 전달한다.
  - Instagram/TikTok은 로컬 임시 파일을 Gemini Files API에 업로드한 뒤 file URI와 structured prompt를 전달한다.
  - JSON schema 기반 응답을 받는다.
- `src/platform/benchmark/source_materializer.py`
  - 플랫폼별 입력 소스를 Gemini가 읽을 수 있는 형태로 준비한다.
  - Instagram/TikTok 다운로드 실패는 분석 실패로 처리한다.
- `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`
  - 프론트/기획에 필요한 benchmark 분석 JSON schema와 한국어 분석 지시를 정의한다.
- `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
  - Gemini 응답을 기존 프론트 DTO shape으로 정규화한다.
  - 누락된 필수 분석 항목은 fallback으로 채우지 않고 실패시킨다.
  - scene validation은 전체 timeline coverage, chronological order, internal gap, overlap, finite time range만 fatal로 둔다.
  - scene duration은 10초 목표(권장 7~13초)와 scene count/dense 신호를 `quality_issues`로 별도 반환하며, 이 신호만으로 분석을 실패시키지 않는다.
  - 분석문이 일반론인지, 전문적인지, 근거가 충분한지는 문자열 규칙으로 판정하지 않는다. 이 품질 판단은 prompt와 LLM 출력 계약에서 다룬다.

## Payload 계약

top-level benchmark result는 기존 backend contract를 유지한다.

```json
{
  "analysisVersion": "gemini_direct_frontend_analysis.v1",
  "videoTypeGuess": "레시피 숏폼",
  "hookSummary": "초반 완성 비주얼로 식욕을 자극합니다.",
  "editPace": "fast",
  "subtitleStyleSummary": "짧은 조리 지시형 자막",
  "narrationStyleSummary": "화면 행동을 따라가는 빠른 설명형 내레이션",
  "persuasionStructureSummary": "훅 > 데모 > 결과 > CTA",
  "targetAudienceGuess": "간편 레시피를 찾는 사용자",
  "adaptableElements": [],
  "doNotCopyElements": [],
  "benchmarkProfile": {},
  "benchmarkDna": {},
  "riskReport": {},
  "analysisRawPayload": {}
}
```

`analysisRawPayload`의 주요 키:

- `normalized_analysis_tabs`
- `source_asset`
- `benchmark_assets`
- `analysis_evidence_summary`
- `benchmark_breakdown`
- `scene_pacing_metrics`
- `skeleton_data`
- `generation_validation_context`
- `token_probe`
- `benchmark_stage_timings`

`analysisRawPayload`는 더 이상 Gemini 원본 응답 전체를 중복 저장하지 않는다. 프론트 분석 화면은
`normalized_analysis_tabs`를 기준으로 렌더링하고, planning/generation은
`analysis_evidence_summary`, `benchmark_breakdown`, `scene_pacing_metrics`,
`generation_validation_context`만 참조한다.

source materializer가 로컬 원본 파일을 만든 경로에서는 engine이 temp cleanup 전에 원본 영상을
Supabase project prefix에 업로드한다. 이 경우 아래 asset 필드가 함께 채워진다.

- `normalized_analysis_tabs.source.video.status`
- `normalized_analysis_tabs.source.video.public_url`
- `normalized_analysis_tabs.source.video.storage_key`
- `normalized_analysis_tabs.source.video.content_type`
- `source_asset`
- `benchmark_assets.source_video`

YouTube direct URL 경로는 로컬 원본 파일이 없으므로 `source_asset`과
`benchmark_assets.source_video`가 비어 있거나 없을 수 있다.

아래 중복/레거시 키는 direct runtime raw payload에서 제거한다.

- `gemini_direct_frontend_analysis`
- `source_metadata`
- `content_classification`
- `benchmark_profile`
- `benchmark_dna`
- `risk_report`
- `skeleton_data.normalized_analysis_tabs`
- `skeleton_data.analysis_evidence_summary`
- `skeleton_data.scene_pacing_metrics`

## 분석 탭 구성

현재 분석 화면은 3개 탭을 기준으로 한다.

1. 썸네일 분석
2. 훅 분석
3. 영상 구조 분석

댓글 반응 분석은 현재 화면에서 제외한다. 공식/안정 수집 경로가 확정될 때까지 댓글 탭, 댓글 교차검증 문구, 댓글 감성/전환/요청 패턴 지표를 노출하지 않는다.

## `thumbnail`

Gemini가 영상과 URL metadata를 기반으로 썸네일/첫 프레임 성격을 분석한다.

주요 필드:

- `mainText`
- `textRatio`
- `layoutComposition`
- `ctrGrade`
- `colors`
- `facePresence`
- `numberEmphasis`
- `emotionTrigger`
- `coreAnalysis`
- `evidence`
- `visualElements`

원칙:

- 실제 CTR 데이터 없이 `ctrGrade`를 확정 성과처럼 표현하지 않는다.
- 사용자 노출 문자열은 한국어로 정리한다.
- 영어 enum이 들어오면 normalizer에서 알려진 표시값만 한국어로 보정한다.

## `hook`

훅 탭은 첫 1~3초의 시선 고정 방식, 감정 자극, 첫 문장/첫 자막, 페이싱을 보여준다.

주요 필드:

- `coreCard.hookRange`
- `coreCard.openingType`
- `coreCard.emotionTrigger`
- `coreCard.pacing`
- `insightBox.viewerPositioning`
- `insightBox.visualHook`
- `insightBox.firstSentence`
- `coreAnalysis`
- `evidence`

## `structure`

영상 구조 분석은 영어 enum이나 내부 metric을 그대로 노출하지 않고, 사용자가 이해할 수 있는 한글 기획 언어로 보여준다.

주요 필드:

- `overview`
- `directorComment`
- `storyStructure`
- `storySegments`
- `editingPoints`
- `editingDirections`
- `targetAudience`
- `viralPoints`
- `viralPointCards`
- `trendContext`
- `ctaStrategy`
- `scenes`
- `pacingMetrics`

`pacingMetrics`는 direct engine이 기존 UI 호환을 위해 계산해 넣는다.

### Scene timeline quality and repair

분석 scene은 10초 안팎을 목표로 하지만 영상의 의미 경계와 전체 coverage를 우선한다. 서버는
0초부터 source duration까지의 coverage, 순서, 내부 gap/overlap, 유한한 시간값을 fatal 검증으로
확인하고, 권장 길이(7~13초)·scene 수·dense scene은 품질 신호로만 기록한다. fatal 또는 품질
신호가 있으면 Gemini 보정을 최대 1회 요청하며, 보정 뒤 fatal 오류가 없으면 품질 신호가 남아도
결과를 수용한다.

`editingAnalysis`, `subtitleAnalysis`, `audioNarrationAnalysis`, `ctaAnalysis` 같은 hidden detail object는 더 이상 필수 분석 계약이 아니다. 해당 관찰은 `editingDirections`, `viralPointCards.summary`, `ctaStrategy`, `directorComment`처럼 이미 화면에 보이는 필드로 흡수한다.

```json
{
  "avgCutDurationSec": 1.0,
  "cutDensityPer10Sec": 10.0,
  "cutCount": 13,
  "durationSec": 13.0,
  "basis": "story_segments"
}
```

계산 기준:

- Gemini가 `storySegments[].sceneCount`를 제공하면 그 합계를 컷 수로 사용한다.
- 없으면 `structure.scenes.length`를 컷 수로 사용한다.
- `durationSec / cutCount`로 평균 컷 길이를 계산한다.

### Visible analysis writing guide

Gemini direct 분석은 프론트에 보이는 필드 안에서 충분히 구체적이어야 한다. 별도 hidden detail object를 늘리지 않는다.

문체는 BUKAE 분석 리포트 톤을 따른다.

- 짧고 명확하지만 가볍지 않게 쓴다.
- 전문적이지만 어려운 말로 숨지 않는다.
- 사용자가 다음 기획에서 무엇을 해야 하는지 남긴다.
- `호기심 유발`, `몰입감 향상`, `신뢰감 확보`, `구매 욕구 자극` 같은 추상 효과어는 단독으로 쓰지 않는다.
- 추상 효과어를 쓰는 경우 같은 문장 또는 다음 문장에 실제 화면 근거를 붙인다.

사용자 노출 분석문은 가능한 한 아래 순서를 따른다.

1. 실제 관찰: 자막, 화면 행동, 구도, 색, 소리, 컷, 마지막 문구
2. 작동 원리: 왜 시청 지속, 저장, 공유, 댓글, 구매, 방문, 팔로우, 따라 하기 행동을 만드는지
3. 구조 역할: 훅, 증명, payoff, CTA, 정리 중 어떤 역할인지
4. 전이 규칙: 다음 기획에서 무엇을 가져가고 무엇을 그대로 복제하면 안 되는지

`scene_role`은 카테고리별 hard-coding이 아니라 장면의 실제 역할로 판단한다.

- `problem_setup`: 실제 불편, 갈등, 오해, 결핍, 위험, 한계가 명확한 경우에만 사용
- `proof_or_demo`: 제품/방법/레시피/주장/스토리를 화면 행동이나 근거로 보여주는 장면
- `payoff`: 기대가 결과, 반전, 만족, 완성, 변화, 성취로 회수되는 장면
- `cta`: 저장, 공유, 댓글, 구매, 방문, 팔로우, 문의, 따라 하기 등 구체 행동을 직접 또는 강하게 암시하는 장면

단순 중간 단계, 방법 설명, 재료/구성품 투입, 제품 사용, 정보 나열, 시연 장면은 `problem_setup`으로 보지 않는다.

`directorComment`는 일반 총평이 아니라 planning으로 넘어가는 핵심 브리지다.

- 3문장 이상이어야 한다.
- 영상의 핵심 작동 방식, 다음 기획에 가져갈 구조, 그대로 복제하면 안 되는 요소를 포함해야 한다.
- `다음 기획`, `새 콘텐츠`, `적용`, `복제`, `바꿔야 한다` 같은 전이 언어가 있어야 한다.

숫자 정합성은 보수적으로 처리한다.

- `storySegments[].sceneCount`가 실제 컷 수로 확인된 경우에만 `평균 컷 길이: n초` 문장을 노출한다.
- 컷 수를 확신하지 못하면 평균 컷 길이를 추정해서 쓰지 않는다.
- `structure.scenes.length`는 주요 전개 구간 수일 수 있으므로 사용자 노출 문장에서는 컷 수처럼 말하지 않는다.
- normalizer는 평균 컷 길이 문장이 `storySegments` 기반 계산과 충돌하면 실패시킨다.

정규화 단계의 hard fail은 DTO 구조, 필수 필드, 타입, scene 수, pacing 수치 정합성처럼 기계적으로 확인 가능한 계약 위반에만 사용한다.
`coreAnalysis`, `directorComment`, `trendContext`, `ctaStrategy` 같은 분석문 품질은 코드의 문구 목록이나 글자 수 기준으로 실패시키지 않는다.

## 씬 타임라인 확정 순서

benchmark scene의 권위 순서는 다음과 같다.

`OCR/narration extraction -> Gemini scene semantics -> Python timeline finalization -> fatal structural validation -> transcript resolution -> persistence`

`finalize_benchmark_scene_timeline`은 기존 scene API와 의미 필드를 보존하면서 첫 scene을 0초에 맞추고,
각 후속 scene의 관찰된 시작 시각을 경계로 사용하며 마지막 scene을 원본 duration에서 닫는다.
따라서 gap을 결정론적으로 연속 구간으로 닫되 scene 의미나 transcript ownership을 재할당하지 않는다.
유한한 값, 시간 순서, 전체 coverage, gap, overlap만 fatal이다. 10초 목표(권장 7~13초), scene count,
dense scene은 `quality_issues`로 남기며 이 사유만으로 결과를 실패시키지 않는다.

repair 응답도 동일 finalizer를 거친 뒤 검증한다. 기존 transcript extraction과
`resolve_scene_display_scripts_from_transcript_evidence`가 scene별 대본 소유권과 coverage를 계속 확정한다.

## 실패 처리

품질 산출물은 fallback 성공 처리하지 않는다.

- Gemini 응답이 비어 있으면 실패
- Instagram/TikTok 원본 다운로드가 실패하면 실패
- Gemini Files 업로드 또는 처리 대기가 실패하면 실패
- JSON 파싱 실패면 실패
- 필수 `normalized_analysis_tabs` 섹션이 없으면 실패
- CTA type이 지원 범위를 벗어나면 실패
- pacing 값이 지원 범위를 벗어나면 실패
- scene이 비어 있으면 실패
- evidence summary 필수 항목이 비어 있으면 실패
- `평균 컷 길이` 문장이 실제 컷 수 근거 없이 들어오거나 계산값과 충돌하면 실패

이 정책은 깨진 구조를 정상 결과처럼 저장하지 않기 위한 것이다. 문장 품질 개선은 Gemini prompt, schema, LLM review/repair 설계에서 처리한다.

## Progress

현재 benchmark runtime은 direct 분석 기준으로 세부 progress를 낸다. YouTube는 URL을 바로 전달하므로
파일 업로드/처리 단계가 빠르게 지나가거나 생략될 수 있고, Instagram/TikTok은 다운로드한 파일을
Gemini Files API에 업로드하므로 업로드/처리/정리 단계가 실제 시간에 반영된다.

## 운영 설정

```env
BENCHMARK_ANALYSIS_ENGINE=gemini_direct
BENCHMARK_ANALYSIS_MODEL_NAME=gemini-3.1-flash-lite
BENCHMARK_ANALYSIS_MAX_OUTPUT_TOKENS=16000
BENCHMARK_ANALYSIS_THINKING_LEVEL=low
BENCHMARK_ANALYSIS_THINKING_BUDGET=1024
GEMINI_REQUEST_TIMEOUT_SECONDS=600
BENCHMARK_LOCAL_DOWNLOAD_PROVIDERS=gallery-dl,yt-dlp
INSTAGRAM_COOKIES_FILE=/home/bukae/bukae-ai/instagram_cookies.txt
INSTAGRAM_COOKIES_MAX_AGE_HOURS=0
TIKTOK_COOKIES_FILE=/home/bukae/bukae-ai/tiktok_cookies.txt
TIKTOK_COOKIES_MAX_AGE_HOURS=0
```

`BENCHMARK_ANALYSIS_ENGINE`은 현재 `gemini_direct`만 지원한다. 다른 값을 넣으면 worker가 명시적으로 실패한다.
`BENCHMARK_ANALYSIS_THINKING_LEVEL`은 Gemini 3 계열의 thinking 수준을 제어한다. 허용값은
`minimal`, `low`, `medium`, `high`이며 기본값은 비용과 안정성을 우선한 `low`다.
`BENCHMARK_ANALYSIS_THINKING_BUDGET`은 Gemini 2.5 계열 fallback용 설정이다. 0 이하로 두면 thinking budget을
명시하지 않는다.
`BENCHMARK_LOCAL_DOWNLOAD_PROVIDERS`는 Instagram/TikTok URL 기반 다운로드 provider 순서다.
기본값은 `gallery-dl,yt-dlp`이며, 앞 provider가 실패하면 다음 provider를 시도한다.
`INSTAGRAM_COOKIES_MAX_AGE_HOURS`, `TIKTOK_COOKIES_MAX_AGE_HOURS`는 0이면 mtime 기반 stale 검사를 끈다.
운영에서 쿠키 교체 주기를 강제하고 싶으면 시간 단위 값을 넣는다.

Instagram/TikTok은 플랫폼 로그인 세션이 무효화되면 URL이 공개되어 있어도 원본 다운로드가 실패할 수 있다.
이 경우 worker는 `benchmark_source_auth_required`로 실패를 분류하고, 운영자는 쿠키 또는 전용 수집 계정 세션을 갱신해야 한다.
서버에서 직접 점검할 때는 아래 smoke를 사용한다.

```bash
python scripts/check_social_downloader_health.py --url "https://www.instagram.com/reel/..."
```

## Progress stage

`/benchmark-analysis` polling에 노출되는 `analysisProgress`는 아래 순서로 갱신된다.

1. `source_preparing` 5%: 레퍼런스 영상 소스 준비
2. `source_materialization` 15%: 원본 URL 또는 임시 다운로드 파일 준비
3. `gemini_file_upload` 30%: Instagram/TikTok 파일 업로드
4. `gemini_file_processing` 45%: Gemini Files API 처리 대기
5. `gemini_token_count` 55%: 입력 토큰 확인
6. `gemini_generate_content` 70%: 영상 구조, 후킹, CTA, 연출 포인트 분석
7. `gemini_file_cleanup` 85%: Gemini 임시 업로드 파일 삭제
8. `analysis_normalization` 90%: 프론트 표시용 DTO 정리
9. `completed` 100%: 분석 완료

YouTube direct URL 경로에서는 파일 업로드/처리/삭제 stage가 생략될 수 있다. Instagram/TikTok 경로에서는 다운로드와 Gemini Files API 단계 때문에 YouTube보다 오래 걸릴 수 있다.
