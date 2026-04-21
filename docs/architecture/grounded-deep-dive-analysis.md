# Grounded Deep Dive Analysis Spec

## 목적

현재 benchmark analysis는 실제 영상 내부 근거는 어느 정도 확보하고 있지만, `Analysis Summary`와 `Benchmark Deep Dive`가 사용자 기대 수준의 "딥다이브 분석"까지는 도달하지 못하고 있다.

핵심 원인은 두 가지다.

1. 활성 `project` 경로의 상위 분석 요약이 fallback 성격이 강해서 장문 설명 밀도가 낮다.
2. 숏폼의 최신 트렌드, 카피 패턴, 포맷 열기, 카테고리 문법은 매우 빠르게 변하기 때문에 영상 내부 근거만으로는 "왜 지금 먹히는가"를 충분히 설명하기 어렵다.

이 문서의 목표는 `Gemini 2.5 Pro + Google Search Grounding`을 활용해, 영상 내부 근거와 최신 웹 맥락을 결합한 진짜 딥다이브 분석 결과를 생성하는 전체 시스템 설계를 정의하는 것이다.

---

## 2026-04-16 구현 상태 스냅샷

이 문서는 현재 기준으로는 "앞으로 만들 기능 제안서"가 아니라, 이미 들어간 구현과 아직 남은 hardening 범위를 함께 설명하는 문서다.

### 현재 구현된 범위

- `benchmark_deep_dive_schema.py`, `benchmark_grounding_queries.py`, `benchmark_deep_dive_engine.py`, `benchmark_deep_dive_prompt.yaml`가 추가되어 있다.
- `benchmark_runtime.py`가 benchmark 결과 조립 시 `deep_dive_analysis`를 생성해 `analysisRawPayload`에 저장한다.
- deep dive 입력에는 `benchmark_breakdown`, OCR `text_events`, object timeline, CLIP frame evidence/scene summaries, grounding query/context가 함께 반영된다.
- planning runtime bridge와 planning LLM prompts가 `deep_dive_analysis`를 읽어 다음 단계에서 재사용한다.
- benchmark fixture path도 `deep_dive_analysis`를 포함한 payload를 유지한다.

### 현재 확인된 범위

- 실 benchmark 1회가 Temporal 경로에서 성공적으로 완료되며 `deep_dive_analysis`가 persistence까지 연결되는 것을 확인했다.
- `api-server`는 `analysisRawPayload`를 그대로 `/benchmark-analysis` 응답에 노출하는 구조다.
- benchmark AI activity 완료 로그, persistence 완료 로그, benchmark-analysis 조회 로그에 deep dive 존재 여부와 주요 key 요약이 남도록 보강됐다.

### 아직 남은 범위

- agent-test 화면에서 장문 deep dive 우선 렌더링이 실제 운영 QA 기준으로 충분히 검증되지는 않았다.
- grounding source citation UI와 partial failure 시 화면 정책은 더 명확히 닫아야 한다.
- 캐싱/timeout/refresh 정책은 설계돼 있지만, 운영 기준선과 회귀 테스트는 더 보강할 필요가 있다.

---

## 핵심 원칙

### 1. 영상 내부 근거와 웹 기반 트렌드 근거를 분리한다

분석 문장은 반드시 아래 두 층으로 나뉘어야 한다.

1. `Intrinsic evidence`
   - 컷
   - 자막 OCR
   - STT 대사
   - scene evidence
   - voice / pacing / text rhythm / benchmark breakdown

2. `Grounded trend context`
   - 최근 숏폼 포맷
   - 최신 카테고리별 후킹 패턴
   - 최근 CTA / 카피 / 편집 트렌드
   - 실제 웹 문서 기반 설명과 출처

이 둘을 섞어서 바로 쓰면 출처 경계가 흐려진다. 따라서 결과 payload에서도 분리 저장해야 한다.

### 2. Grounding은 필수지만, 영상 해석을 대체하면 안 된다

Grounding은 "현재 왜 먹히는지"를 설명하는 용도다.
영상 자체에서 확인되지 않은 장면, 카피, 분위기를 Grounding이 대신 상상하면 안 된다.

### 3. Free-form 장문 출력보다 structured output을 우선한다

최종 UI에 보이는 텍스트는 길어도 되지만, 내부적으로는 반드시 JSON schema 기반 구조화 출력을 강제해야 한다.
그래야:

1. 필드별 fallback이 가능하고
2. UI가 부분 렌더링 가능하며
3. 이후 planning / generation에서 재사용 가능하고
4. 테스트가 가능하다

---

## 목표 결과물

사용자가 Analysis 페이지에서 보게 될 결과는 단순 요약이 아니라 아래 수준이어야 한다.

1. `영상 분석 결과`
   - 첫 3초 훅이 왜 강한지
   - 실제 자막/대사/씬 근거가 무엇인지
   - 이 영상이 어떤 감정과 기대를 유발하는지

2. `벤치마크 딥다이브`
   - 스토리 구조
   - 편집 스타일
   - 비주얼 톤
   - 타겟층
   - 바이럴 포인트
   - 반복 요소
   - 최근 트렌드와의 연결

3. `씬 단위 편집 포인트`
   - scene role
   - evidence
   - why it works
   - transfer note

4. `트렌드 맥락`
   - 최신 포맷과의 연결
   - 최근 숏폼 카피/구성 관습과의 관계
   - grounded source citation

---

## 전체 아키텍처

### Pass 1. Intrinsic Video Analysis

현재 pipeline이 이미 수행하고 있는 분석을 유지 및 강화한다.

입력:

- 다운로드된 benchmark video
- cuts
- transcript segments
- OCR text events
- voice metrics
- pacing metrics
- text rhythm metrics
- content classification

출력:

- `benchmarkProfile`
- `benchmarkDna`
- `riskReport`
- `benchmark_breakdown`
- `scene_evidence`

역할:

- 영상 안에서 실제로 확인된 사실만 추출
- 웹 검색 없이 수행

### Pass 2. Grounded Trend Overlay

`Gemini 2.5 Pro`에 `Google Search Grounding`을 붙여, 최신 숏폼 맥락을 분석한다.

입력:

- `benchmark_breakdown.overview`
- `benchmark_breakdown.scenes`
- `scene_evidence`
- `benchmarkProfile`
- `content_classification`
- 대표 transcript excerpt
- 대표 OCR excerpt
- source platform
- optional: source URL metadata

출력:

- `trend_overlay`
- `grounding_queries`
- `grounding_sources`
- `grounded_claims`

역할:

- 최신 트렌드 맥락 설명
- 유사 포맷과의 관계 설명
- 최근 숏폼 문법과의 연결

### Pass 3. Final Deep Dive Synthesis

Pass 1과 Pass 2를 합쳐 사용자용 장문 딥다이브를 생성한다.

입력:

- intrinsic evidence
- grounded trend overlay

출력:

- `deep_dive_analysis`
- UI-friendly long-form fields

역할:

- 영상 내부 사실과 최신 웹 맥락을 구분해서 서술
- planning / generation이 재사용할 수 있는 고밀도 분석 surface 제공

---

## 권장 실행 위치

### `bukae-ai`

주 변경 위치:

1. [`/Users/sehyeon/bukae/bukae-ai/src/platform/benchmark_runtime.py`](/Users/sehyeon/bukae/bukae-ai/src/platform/benchmark_runtime.py)
2. [`/Users/sehyeon/bukae/bukae-ai/src/agent/llm_client.py`](/Users/sehyeon/bukae/bukae-ai/src/agent/llm_client.py)
3. 신규 모듈:
   - `src/platform/benchmark_deep_dive_engine.py`
   - `src/platform/benchmark_grounding_queries.py`
   - `src/platform/benchmark_deep_dive_schema.py`
   - `src/agent/prompts/benchmark_deep_dive_prompt.yaml`

### `api-server`

주 변경 위치:

1. [`/Users/sehyeon/bukae/bukae-backend/api-server/src/main/java/com/java/bukae/project/dto/response/BenchmarkAnalysisResponse.java`](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/java/com/java/bukae/project/dto/response/BenchmarkAnalysisResponse.java)
2. 필요 시 entity / projection 계층
3. [`/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test-modern-ui.js`](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test-modern-ui.js)

---

## 데이터 계약

## `analysisRawPayload` 확장안

기존:

- `content_classification`
- `analysis_evidence_summary`
- `benchmark_breakdown`
- `generation_validation_context`
- `skeleton_data`

추가:

```json
{
  "deep_dive_analysis": {
    "schema_version": "2026.04.deep-dive.v1",
    "intrinsic_analysis": {
      "analysis_summary_long": "",
      "hook_breakdown": "",
      "plot_breakdown": "",
      "editing_breakdown": "",
      "audience_and_viral_breakdown": "",
      "scene_narratives": []
    },
    "trend_overlay": {
      "trend_summary": "",
      "format_context": "",
      "hook_trend_context": "",
      "editing_trend_context": "",
      "cta_trend_context": "",
      "audience_trend_context": ""
    },
    "grounding": {
      "queries": [],
      "sources": [],
      "grounded_claims": []
    },
    "final_deep_dive": {
      "analysis_summary_long": "",
      "benchmark_deep_dive_long": "",
      "applied_takeaways": []
    }
  }
}
```

---

## Deep Dive JSON Schema

`Gemini 2.5 Pro` structured output으로 아래 스키마를 강제한다.

### Top-level

```json
{
  "type": "object",
  "properties": {
    "intrinsic_analysis": {
      "type": "object"
    },
    "trend_overlay": {
      "type": "object"
    },
    "grounding": {
      "type": "object"
    },
    "final_deep_dive": {
      "type": "object"
    }
  },
  "required": [
    "intrinsic_analysis",
    "trend_overlay",
    "grounding",
    "final_deep_dive"
  ]
}
```

### `intrinsic_analysis`

필수 필드:

- `analysis_summary_long`
- `hook_breakdown`
- `plot_breakdown`
- `editing_breakdown`
- `audience_and_viral_breakdown`
- `scene_narratives`

`scene_narratives[]` 각 item:

- `scene_number`
- `scene_role`
- `time_range`
- `scene_summary`
- `why_it_works`
- `transfer_note`
- `quoted_ocr`
- `quoted_transcript`

### `trend_overlay`

필수 필드:

- `trend_summary`
- `format_context`
- `hook_trend_context`
- `editing_trend_context`
- `cta_trend_context`
- `audience_trend_context`

이 필드는 반드시 "영상 자체 사실"이 아니라 "최신 웹 맥락"만 서술한다.

### `grounding`

필수 필드:

- `queries`
- `sources`
- `grounded_claims`

`sources[]`:

- `title`
- `url`
- `publisher`
- `published_at`
- `reason_used`

`grounded_claims[]`:

- `claim`
- `source_urls`
- `confidence_note`

### `final_deep_dive`

필수 필드:

- `analysis_summary_long`
- `benchmark_deep_dive_long`
- `applied_takeaways`

이 필드가 UI에 우선적으로 노출된다.

---

## Grounding Query 전략

Grounding 품질은 query 설계에 크게 좌우된다.
따라서 프롬프트 안에서 모델이 임의로 검색만 하게 두지 말고, query seed를 먼저 생성하는 단계를 둔다.

### Query Seed 생성 입력

- source platform
- detected content type
- benchmark profile
- hook summary
- story structure
- target audience guess
- recurring OCR/transcript phrases

### Query 예시

1. `"2026 short-form luxury car owner storytelling hook trend"`
2. `"YouTube Shorts self-made success storytelling trend 2026"`
3. `"short-form premium car delivery reaction format trend"`
4. `"short-form CTA part 2 follow-up retention tactic"`
5. `"Korean shorts 20s aspiration success content trend"`

### Query 생성 규칙

1. broad trend query 1개
2. category-specific query 1개
3. hook-specific query 1개
4. editing / CTA query 1개
5. audience / meme context query 1개

최대 5개를 권장한다.

---

## 프롬프트 설계 원칙

### 절대 규칙

1. 영상 내부 근거와 웹 기반 해석을 구분해서 써라.
2. scene evidence가 없는 내용은 intrinsic section에 넣지 마라.
3. grounded claim에는 source URL이 반드시 있어야 한다.
4. 유행 일반론 대신, 이 benchmark의 구체적 장면과 연결해서 설명하라.
5. planning / generation에 바로 재사용 가능한 수준으로 구체적으로 써라.

### 프롬프트 구성

#### System Instruction

- 당신은 숏폼 benchmark를 해체하는 senior creative strategist다.
- 영상 내부 근거와 웹 기반 트렌드 근거를 엄격히 분리해서 분석한다.
- 최종 목표는 "왜 이 영상이 지금 먹히는지"와 "우리 영상에 어떤 구조만 가져와야 하는지"를 설명하는 것이다.

#### Context Block

- benchmark_profile dump
- benchmark_breakdown.overview dump
- benchmark_breakdown.scenes dump
- scene_evidence dump
- representative OCR / transcript snippets
- source URL / platform

#### Task Block

1. intrinsic analysis 작성
2. grounded trend overlay 작성
3. final deep dive synthesis 작성
4. 구조화 JSON으로만 응답

---

## `GeminiClient` 사용 방식

현재 [`/Users/sehyeon/bukae/bukae-ai/src/agent/llm_client.py`](/Users/sehyeon/bukae/bukae-ai/src/agent/llm_client.py)에는 다음 기능이 이미 있다.

1. `generate_json_structured_async()`
2. `generate_grounded_content_async()`
3. `generate_vision_analysis_async()`

여기서 권장 방식은 두 가지 중 하나다.

### 옵션 A. 새 메서드 추가

`generate_grounded_json_structured_async()`

장점:

- structured output + grounding을 한 번에 캡슐화 가능
- 향후 planning / generation에서도 재사용 가능

권장 시그니처:

```python
async def generate_grounded_json_structured_async(
    self,
    system_instruction: str,
    prompt: str,
    schema: Dict[str, Any],
    *,
    route: Literal["fast", "quality", "review"] | None = "quality",
    model_name: str | None = None,
    temperature: float | None = None,
) -> Dict[str, Any]:
    ...
```

config에 `tools=[types.Tool(google_search=types.GoogleSearch())]`를 함께 넣는다.

### 옵션 B. 2-stage call

1. `generate_grounded_content_async()`로 grounded notes 생성
2. `generate_json_structured_async()`로 grounded notes를 넣어 structured synthesis

장점:

- 현재 코드 변경량이 적다
- 디버깅이 쉽다

단점:

- API 호출 수 증가
- source mapping이 덜 깔끔할 수 있다

### 권장 선택

초기 구현은 `옵션 B`, 안정화 후 `옵션 A` 전환이 가장 현실적이다.

---

## Runtime 삽입 지점

삽입 위치는 [`/Users/sehyeon/bukae/bukae-ai/src/platform/benchmark_runtime.py`](/Users/sehyeon/bukae/bukae-ai/src/platform/benchmark_runtime.py)가 가장 적절하다.

### 권장 순서

1. 기존 intrinsic 분석 수행
2. `benchmark_breakdown` 생성
3. deep dive prompt context 조립
4. grounded deep dive 생성
5. `analysisRawPayload.deep_dive_analysis`에 저장
6. `result["analysisRawPayload"]`에 포함

의사 코드:

```python
benchmark_breakdown = build_benchmark_breakdown(...)

deep_dive_analysis = await build_grounded_deep_dive_analysis(
    source_url=source_url,
    platform_type=platform_type,
    benchmark_profile=benchmark_profile,
    benchmark_breakdown=benchmark_breakdown,
    content_classification=content_classification,
    transcript_segments=audio_ocr_results.get("transcript_segments", []),
    text_events=audio_ocr_results.get("text_events", []),
)

analysis_raw_payload = {
    ...
    "benchmark_breakdown": benchmark_breakdown,
    "deep_dive_analysis": deep_dive_analysis,
}
```

---

## UI 반영 전략

`agent-test`는 이제 문장을 조합하는 역할보다, backend가 저장한 장문 결과를 읽어오는 뷰어가 되어야 한다.

대상 파일:

- [`/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test-modern-ui.js`](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test-modern-ui.js)

### 우선 노출 규칙

1. `analysisRawPayload.deep_dive_analysis.final_deep_dive.analysis_summary_long`
2. `analysisRawPayload.deep_dive_analysis.final_deep_dive.benchmark_deep_dive_long`
3. 없으면 기존 scene-based synthesis fallback

### 추가 섹션

- `현재 트렌드 맥락`
- `Grounding source`

---

## 캐싱 / 비용 / 안정성

### 캐싱 필요성

Grounding은 비용과 latency가 있다.
동일 benchmark에 대해 매 polling마다 다시 생성하면 안 된다.

### 캐싱 기준

다음 조건이 같으면 deep dive 재생성 금지:

- `benchmarkSubmissionId`
- `analysisVersion`
- `sourceUrl`
- `promptVersion`

### 재생성 조건

1. benchmark analysis가 새로 생성됨
2. prompt version이 올라감
3. 운영자가 강제 refresh 플래그를 줌

### timeout / fallback

Grounding 실패 시:

1. intrinsic analysis는 유지
2. `trend_overlay.status = "FAILED"`
3. final deep dive는 intrinsic-only fallback 생성

---

## 테스트 전략

### `bukae-ai`

1. schema validation test
2. prompt context build test
3. grounding query generation test
4. deep dive merge test
5. failure fallback test

대상 예상 파일:

- `tests/test_benchmark_deep_dive_engine.py`
- `tests/test_benchmark_grounding_queries.py`
- `tests/test_benchmark_runtime.py`

### `api-server`

1. `BenchmarkAnalysisResponse` deep dive payload 노출 테스트
2. agent-test page rendering fallback test

### `agent-test`

1. deep dive payload가 있을 때 장문 섹션 우선 렌더
2. deep dive payload가 없을 때 기존 fallback 렌더

---

## 단계별 도입 계획

### Phase 1. Backend Deep Dive Payload

상태: `[완료]`

목표:

- `bukae-ai`에서 `deep_dive_analysis` 생성
- `analysisRawPayload`에 저장

완료 기준:

- benchmark 결과에 `deep_dive_analysis` 존재
- 테스트 통과

### Phase 2. API Exposure

상태: `[완료]`

목표:

- `api-server`에서 payload 그대로 노출

완료 기준:

- `/benchmark-analysis` 응답에 deep dive 필드 존재

### Phase 3. UI Rendering

상태: `[부분 완료]`

목표:

- `agent-test`에서 장문 딥다이브 우선 렌더

현재 메모:

- 로그인/토큰 주입 UX는 개선됐지만, 장문 deep dive 노출이 실제 QA 시나리오에서 충분히 검증되었다고 보기는 이르다.
- 따라서 이 단계는 "기능 골격 존재"가 아니라 "실사용 기준 렌더/폴백 검증"까지 닫아야 완료로 본다.

완료 기준:

- Analysis Summary / Benchmark Deep Dive가 backend 장문 필드를 직접 사용

### Phase 4. Production Hardening

상태: `[진행 중]`

목표:

- timeout
- cache
- partial failure fallback
- source citation UI

---

## 리스크

### 1. Grounding이 트렌드 일반론으로 흘러갈 위험

대응:

- intrinsic / grounded section 분리
- scene evidence를 프롬프트에 강하게 넣기
- grounded claim마다 source URL 요구

### 2. 비용 증가

대응:

- benchmark 완료 시 1회만 생성
- 캐싱
- 실패 시 재시도 제한

### 3. 응답 시간 증가

대응:

- benchmark analysis 완료 직후 async 후처리 가능
- UI polling에서는 deep dive 존재 여부만 확인

### 4. source 품질 편차

대응:

- `grounding_sources`에 출처 메타 저장
- low-confidence claim은 final deep dive에 반영 비중 낮춤

---

## 최종 제안

이 기능은 "프런트 문장 개선"으로 끝낼 일이 아니다.
`bukae-ai` benchmark runtime 자체에 `Gemini 2.5 Pro + Grounding` 기반 deep dive 레이어를 추가해야 한다.

최종 방향은 다음 한 줄로 요약할 수 있다.

`Intrinsic video evidence + Grounded trend overlay + Structured deep dive synthesis`

이 구조로 가면:

1. 지금 영상 안에서 실제로 보이는 사실
2. 현재 웹에서 확인되는 최신 숏폼 맥락
3. 우리 콘텐츠에 옮길 수 있는 구조적 포인트

를 동시에 설명하는 진짜 benchmark deep dive가 가능해진다.

---

## 바로 다음 실행 항목

1. 실 benchmark 다건 기준으로 deep dive latency / failure / grounding 품질 로그를 축적한다.
2. `agent-test`에서 장문 deep dive 우선 렌더와 fallback 렌더를 시나리오별로 검증한다.
3. grounding source citation 노출 정책과 partial failure UI 정책을 닫는다.
4. 동일 benchmark 재조회 시 cache / refresh / timeout 동작을 운영 기준으로 정리한다.
5. deep dive 관련 테스트를 runtime / API / UI 축으로 다시 보강한다.
