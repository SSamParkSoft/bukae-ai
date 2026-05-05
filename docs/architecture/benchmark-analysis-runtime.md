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
- `analysis_evidence_summary`
- `benchmark_breakdown`
- `scene_pacing_metrics`
- `skeleton_data`
- `generation_validation_context`
- `gemini_direct_frontend_analysis`
- `token_probe`
- `benchmark_stage_timings`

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
- `editingAnalysis`
- `subtitleAnalysis`
- `audioNarrationAnalysis`
- `editingDirections`
- `targetAudience`
- `viralPoints`
- `viralPointCards`
- `trendContext`
- `ctaStrategy`
- `ctaAnalysis`
- `scenes`
- `pacingMetrics`

`pacingMetrics`는 direct engine이 기존 UI 호환을 위해 계산해 넣는다.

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

이 정책은 저품질 분석을 사용자에게 정상 결과처럼 보여주지 않기 위한 것이다.

## Progress

현재 benchmark runtime은 direct 분석 기준으로 2단계 progress를 낸다.

1. `gemini_direct_analysis`
   - `percent=15`
   - `stageLabel=Gemini가 레퍼런스 영상을 분석하고 있습니다.`
2. `completed`
   - `percent=100`
   - `stageLabel=벤치마크 분석이 완료되었습니다.`

## 운영 설정

```env
BENCHMARK_ANALYSIS_ENGINE=gemini_direct
BENCHMARK_DEEP_DIVE_MODEL_NAME=gemini-3-flash-preview
GEMINI_REQUEST_TIMEOUT_SECONDS=600
INSTAGRAM_COOKIES_FILE=/home/bukae/bukae-ai/instagram_cookies.txt
TIKTOK_COOKIES_FILE=/home/bukae/bukae-ai/tiktok_cookies.txt
```

`BENCHMARK_ANALYSIS_ENGINE`은 현재 `gemini_direct`만 지원한다. 다른 값을 넣으면 worker가 명시적으로 실패한다.
