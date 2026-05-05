# Gemini Direct Benchmark Engine Migration Plan

Status: active
Created at: 2026-05-05
Owner: bukae-ai
Scope: benchmark analysis runtime, frontend DTO compatibility

## 1. 배경

현재 benchmark 분석은 정량 분석 엔진을 중심으로 동작한다.

```text
source URL
  -> download / transcode
  -> frame extraction
  -> OCR / STT / VAD
  -> CLIP / YOLO / frame bank
  -> benchmark breakdown
  -> normalized_analysis_tabs
  -> deep dive analysis
  -> planning
```

이 구조는 정밀한 내부 분석에는 강하지만, 현재 베타 경험에서 필요한 핵심 가치는 다음에 더 가깝다.

- 레퍼런스 영상의 초반 훅
- 스토리 전개 구조
- CTA 유무와 행동 유도 방식
- 자막, 말투, 편집, 연출 포인트
- 사용자 상품홍보 기획으로 옮길 질문 축

서버 테스트 결과 Gemini direct video 분석은 같은 정보를 약 12초 내외로 생성했고, CTA도 `implicit_closing`으로 잡아냈다.
따라서 베타 기본 분석 경로는 Gemini direct video 분석으로 전환하고, 기존 정량 엔진은 legacy/precision mode로 격리한다.

## 2. 목표

### 2.1 제품 목표

- 분석 시간을 기존 수 분 단위에서 10~30초대로 줄인다.
- 프론트 분석 탭에서 사용자가 이해할 수 있는 자연어 분석 품질을 높인다.
- PT1 질문 생성에 들어가는 레퍼런스 분석 요약을 더 직접적이고 짧게 만든다.
- CTA 추출 누락 문제를 줄인다.

### 2.2 기술 목표

- 프론트/백엔드 DTO 계약은 깨지지 않아야 한다.
- `normalized_analysis_tabs` 구조는 유지한다.
- `benchmarkProfile`, `benchmarkDna`, `riskReport`, `analysisRawPayload` key는 유지한다.
- 기존 정량 분석 엔진은 삭제하지 않고 legacy engine으로 이동 또는 감싼다.
- Gemini 응답은 그대로 쓰지 않고 DTO 정규화 레이어를 거친다.

## 3. 비목표

- 이번 작업에서 프론트 DTO를 변경하지 않는다.
- 기존 정량 엔진을 물리적으로 전부 삭제하지 않는다.
- low-quality fallback으로 성공 처리하지 않는다.
- Gemini 실패 시 규칙 기반 대체 분석을 만들지 않는다.
- 정량 컷/자막/OCR 지표를 Gemini 결과에서 억지로 추정하지 않는다.

## 4. 유지해야 하는 외부 계약

프론트는 현재 `/benchmark-analysis` 응답에서 아래 구조를 사용한다.

```text
normalized_analysis_tabs.thumbnail
normalized_analysis_tabs.hook
normalized_analysis_tabs.structure
benchmarkProfile
benchmarkDna
riskReport
analysisRawPayload
```

핵심 필드:

```text
thumbnail.imageUrl
thumbnail.mainText
thumbnail.ctrGrade
thumbnail.coreAnalysis
thumbnail.evidence

hook.coreCard.hookRange
hook.coreCard.openingType
hook.coreCard.emotionTrigger
hook.coreCard.pacing
hook.insightBox.visualHook
hook.insightBox.firstSentence
hook.coreAnalysis
hook.evidence

structure.overview
structure.scenes
structure.targetAudience
structure.targetAudienceKeywords
structure.editingDirections
structure.trendContext
structure.ctaStrategy
```

추가로 AI 내부에서는 다음 필드를 계속 읽는다.

```text
analysisRawPayload.normalized_analysis_tabs
analysisRawPayload.benchmark_breakdown 또는 호환 가능한 compact breakdown
analysisRawPayload.generation_validation_context
benchmarkProfile.profile_summary
benchmarkProfile.hook_summary
benchmarkProfile.content_category
benchmarkDna.hook_model
benchmarkDna.cta_style
```

## 5. 목표 아키텍처

```text
src/platform/benchmark/
  benchmark_runtime.py
  engine_resolver.py
  engines/
    base.py
    gemini_direct_engine.py
    legacy_quant_engine.py
  normalizers/
    gemini_frontend_analysis.py
  prompts/
    gemini_direct_analysis_prompt.py
```

### 5.1 Runtime 역할

`benchmark_runtime.py`는 engine 선택과 persistence payload 조립만 담당한다.

```text
context
  -> resolve_benchmark_analysis_engine()
  -> engine.analyze(context)
  -> existing result envelope
```

### 5.2 Gemini Direct Engine 역할

`gemini_direct_engine.py`는 다음만 담당한다.

- source URL을 Gemini video input으로 전달한다.
- structured JSON으로 분석 결과를 받는다.
- 응답이 비었거나 schema parsing에 실패하면 실패 처리한다.
- 규칙 기반 대체 결과를 만들지 않는다.

### 5.3 Normalizer 역할

`gemini_frontend_analysis.py`는 Gemini 결과를 기존 DTO로 정규화한다.

정규화 예:

```text
빠름 / 빠른 템포 / fast -> fast
중간 / 보통 / balanced -> medium
느림 / slow -> slow

00:00-00:01 -> 0~1초
0-2초 -> 0~2초

implicit_closing -> 직접적인 CTA 없이 마지막 문장으로 따라 하기/공감 행동을 유도합니다.
```

URL 기반 override:

```text
metadata.platform_type -> YOUTUBE / INSTAGRAM / TIKTOK
metadata.source_url -> original source URL
normalized_source_url -> original source URL
```

## 6. 기존 정량 엔진 처리

기존 분석 로직은 `legacy_quant_engine.py`로 감싼다.

단기 구현에서는 대규모 파일 이동보다 안전한 wrapper를 우선한다.

```text
legacy_quant_engine.analyze()
  -> current heavy benchmark runtime path
```

이후 안정화되면 아래 코드를 legacy 디렉터리로 물리 이동한다.

- frame bank
- OCR/STT/VAD
- CLIP/YOLO 분석
- scene capture
- benchmark breakdown builder
- deep dive enrichment

## 7. 설정

새 환경변수:

```env
BENCHMARK_ANALYSIS_ENGINE=gemini_direct
```

허용값:

```text
gemini_direct
legacy_quant
```

초기 기본값은 안전하게 `legacy_quant`로 둘 수 있다.
서버 베타 테스트 환경에서는 `gemini_direct`로 전환한다.
전환 검증 후 기본값을 `gemini_direct`로 바꾼다.

## 8. Gemini Direct Payload 설계

Gemini에게 요청하는 원본 분석 schema는 프론트 DTO 자체와 1:1로 완전히 맞추지 않는다.
모델이 값 형식을 흔들 수 있기 때문이다.

권장 내부 schema:

```text
summary
video_type
hook
story_segments
cta_analysis
editing_analysis
viral_mechanisms
target_audience
transfer_rules
risk_notes
```

그 후 normalizer가 기존 DTO를 만든다.

## 9. Progress 단순화

프론트 `analysisProgress` shape는 유지한다.

Gemini direct mode stage:

```text
queued
preparing_reference
analyzing_reference_with_gemini
normalizing_analysis
completed
```

기존 14단계 progress는 legacy mode에서만 유지한다.

## 10. 테스트 전략

### 10.1 Unit

추가:

```text
tests/test_gemini_direct_analysis_normalizer.py
tests/test_benchmark_engine_resolver.py
```

검증:

- pacing이 `fast | medium | slow`로 정규화된다.
- hookRange가 `0~N초` 형식으로 정규화된다.
- ctaStrategy는 사용자 설명 문장으로 변환된다.
- ctaAnalysis.type은 허용 enum만 통과한다.
- source metadata platform은 URL 기준으로 override된다.
- editingDirections는 최소 4개 축을 가진다.
- normalized_analysis_tabs 구조가 프론트 schema와 호환된다.

### 10.2 Smoke

YouTube URL:

```text
https://www.youtube.com/shorts/ayRk_P7BMnM
```

검증:

- 분석 완료 30초 이내
- CTA 추출
- PT1 질문 생성 가능
- `/benchmark-analysis` response shape 유지

### 10.3 Regression

기존 legacy path:

- `BENCHMARK_ANALYSIS_ENGINE=legacy_quant`에서 기존 benchmark runtime 테스트 통과
- 기존 planning/generation 테스트 통과

## 11. 구현 순서

1. Gemini direct probe script 결과를 production normalizer로 분리한다.
2. `engines/base.py`와 result dataclass를 추가한다.
3. `normalizers/gemini_frontend_analysis.py`를 추가한다.
4. `engines/gemini_direct_engine.py`를 추가한다.
5. `engine_resolver.py`와 settings/env를 추가한다.
6. `benchmark_runtime.py`에서 engine 선택 seam을 만든다.
7. 기존 heavy path는 `legacy_quant`로 보존한다.
8. unit test를 작성한다.
9. 서버 smoke test를 수행한다.
10. 성공 후 베타 env에서 `BENCHMARK_ANALYSIS_ENGINE=gemini_direct`로 전환한다.

## 12. 수용 기준

- 프론트 DTO shape 변화 없음.
- Gemini direct mode에서 YouTube benchmark 분석이 30초 내 완료된다.
- `normalized_analysis_tabs.structure.ctaAnalysis`가 생성된다.
- `normalized_analysis_tabs.structure.ctaStrategy`는 사용자에게 보여줄 수 있는 설명 문장이다.
- `hook.coreCard.pacing`은 `fast | medium | slow` 중 하나다.
- `hook.coreCard.hookRange`는 기존 프론트 parser가 읽을 수 있는 `0~N초` 형식이다.
- PT1 질문 생성에서 Gemini direct 분석 결과를 읽을 수 있다.
- legacy quant mode는 env로 다시 실행 가능하다.

## 13. 리스크

- Gemini URL direct input이 플랫폼별로 항상 안정적이지 않을 수 있다.
- Instagram/TikTok은 URL direct보다 upload mode가 필요할 수 있다.
- 정량 분석 지표가 사라지면 내부 품질 평가 자료가 줄어든다.
- Gemini가 출력 형식을 흔들면 normalizer와 schema validation이 실패할 수 있다.

대응:

- 실패 시 fallback 성공 처리하지 않고 분석 실패로 반환한다.
- `legacy_quant` mode를 유지한다.
- normalizer unit test를 강하게 둔다.
- URL direct와 upload mode를 engine 내부 option으로 분리한다.

