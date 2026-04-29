# Generation Context Compaction and Model Routing Plan

작성일: 2026-04-28  
상태: Completed  
대상 repo: `bukae-ai`  
관련 영역: generation LLM quality loop, grounded facts, prompt budgeting, model routing, observability

## 1. 배경

최근 Temporal worker 로그에서 generation 단계의 LLM 호출이 아래처럼 관측되었다.

```text
[GeminiClient] gemini-2.5-flash 추론 시작 ... prompt=unknown route=quality prompt_length=113134 schema_keys=filming_guide,script_markdown,polish_summary
[GeminiClient] gemini-2.5-flash 추론 시작 ... prompt=unknown route=quality prompt_length=112697 schema_keys=filming_guide,script_markdown,polish_summary
[GeminiClient] gemini-2.5-pro 추론 시작 ... prompt=unknown route=review prompt_length=113601 schema_keys=approved,verdict,...
```

`prompt_length`는 줄 수가 아니라 문자 수다. Google의 token guide에 따르면 Gemini 모델에서 토큰은 대략 4자 정도로 볼 수 있으므로, 113k characters는 매우 거칠게 약 28k tokens 전후의 입력으로 추정할 수 있다. 한국어/JSON/기호가 섞인 실제 토큰 수는 `count_tokens` 또는 `usage_metadata.prompt_token_count`로 측정해야 한다.

공식 문서 참고:

- Gemini token counting: https://ai.google.dev/gemini-api/docs/tokens
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing?hl=ko
- Context caching: https://ai.google.dev/gemini-api/docs/caching/
- Grounding with Google Search: https://ai.google.dev/gemini-api/docs/google-search

## 2. 현재 코드 기준 확인된 사실

### 2.1 모델 라우팅

현재 `src/utils/settings.py`의 기본 라우팅은 다음과 같다.

```python
gemini_fast_model_name = "gemini-3.1-flash-lite-preview"
gemini_quality_model_name = "gemini-2.5-flash"
gemini_review_model_name = "gemini-2.5-pro"
planning_llm_review_route = "fast"
```

즉 현재 호출 의미는 다음과 같다.

| route | 기본 모델 | 현재 용도 |
| --- | --- | --- |
| `fast` | `gemini-3.1-flash-lite-preview` | PT1/PT2 질문 생성, 슬롯 판정, 단순 critic, rewriter |
| `quality` | `gemini-2.5-flash` | planning creative stages, generation polish |
| `review` | `gemini-2.5-pro` | final reviewer, 일부 deep dive/review |

### 2.2 generation prompt가 `unknown`으로 찍히는 이유

`src/platform/planning/planning_llm_engine.py`는 `llm_client.generate_json_structured_async(..., prompt_name=prompt_name)`을 넘긴다. 반면 `src/platform/generation/generation_llm_engine.py`의 `_generate_json()`은 `prompt_name`을 인자로 받지만 `llm_client` 호출에 전달하지 않는다.

현재:

```python
return await llm_client.generate_json_structured_async(
    system_instruction=system_instruction,
    prompt=prompt,
    schema=schema,
    route=route,
    temperature=...,
)
```

개선:

```python
return await llm_client.generate_json_structured_async(
    system_instruction=system_instruction,
    prompt=prompt,
    schema=schema,
    route=route,
    temperature=...,
    prompt_name=prompt_name,
)
```

이 변경은 비용 자체를 줄이지 않지만, 어떤 프롬프트가 prompt_length를 크게 만드는지 즉시 관측 가능하게 한다.

### 2.3 planning은 예산기가 있고 generation은 없다

planning 쪽에는 `src/platform/prompt_budgeting.py`가 이미 존재한다. `planning_reference_forensics_prompt`, `planning_blueprint_prompt`, `planning_execution_polish_prompt` 등은 섹션별 budget으로 `reference_dimension_cards_dump`, `deep_dive_dump`, `blueprint_dump` 등을 줄인다.

반면 generation 쪽은 `src/platform/generation/generation_llm_engine.py`에서 `_json_dump()`가 사실상 `sanitize_for_llm` 후 전체 JSON dump를 수행한다. 이 때문에 아래 입력이 각 polish/review/repair 프롬프트에 반복된다.

- `generation_strategy_context`
- `validation_context`
- `filming_guide`
- `script_markdown`
- `review` 또는 `corrective_actions`

## 3. 목표

### 3.1 비용 목표

- generation quality loop의 평균 prompt input characters를 110k대에서 15k~30k대로 낮춘다.
- 동일한 대형 컨텍스트가 global polish, hook polish, proof polish, CTA polish, director polish, reviewer, repair에 반복 투입되는 구조를 제거한다.
- Pro 사용은 최종 품질 판단 또는 최종 스크립트 확정에 집중한다.

### 3.2 지연 시간 목표

- generation LLM loop의 1회 총 소요 시간을 현재 2~3분대에서 45~90초대로 낮춘다.
- `gemini-2.5-flash` 5회 반복 호출 중 일부를 deterministic edit 또는 targeted compact prompt로 대체한다.

### 3.3 품질 목표

- grounded web facts는 축약 과정에서 손실하지 않는다.
- 사용자 입력 슬롯, product fact sheet, CTA, benchmark validation context는 deterministic validator에서 항상 참조 가능해야 한다.
- 최종 스크립트는 benchmark cut count, CTA, claim safety, shootability를 계속 만족해야 한다.

## 4. 공식 가격 기준 요약

2026-04-28 확인 기준, Gemini Developer API 유료 표준 가격은 다음과 같다.

| 모델 | 입력 가격 / 1M tokens | 출력 가격 / 1M tokens | 판단 |
| --- | ---: | ---: | --- |
| Gemini 3.1 Flash-Lite preview | $0.25 | $1.50 | 질문 생성, 슬롯 평가, 단순 요약에 적합 |
| Gemini 2.5 Flash | $0.30 | $2.50 | 중간 품질 creative/structured output에 적합 |
| Gemini 2.5 Pro | $1.25 | $10.00 | 최종 스크립트/검수/복잡한 판단에 적합 |
| Gemini 3.1 Pro preview | $2.00 | $12.00 | 더 비싸고 preview라 운영 기본값으로는 신중 |

Google Search Grounding 가격과 정책은 모델 세대별로 다르다.

- Gemini 3 계열은 검색 query 단위 과금이다.
- Gemini 2.5 이하 계열은 grounding prompt 단위 과금이다.
- Google Search Grounding은 실시간 웹 정보와 citations/grounding metadata를 제공한다.

따라서 grounded 결과는 반복 호출에서 매번 재검색하지 말고, 한 번 수집한 결과를 `grounded_fact_pack`으로 고정한 뒤 downstream prompt에 전달해야 한다.

## 5. 핵심 판단

### 5.1 모델 교체만으로는 부족하다

현재 11만 character prompt를 여러 번 반복하는 구조에서는 `quality`를 2.5 Flash에서 3.1 Flash-Lite로 내려도 지연과 안정성 문제가 크게 남는다. 입력 단가 차이는 크지 않지만, 대형 JSON을 매번 읽히는 비용과 응답 지연이 누적된다.

우선순위는 다음이다.

1. generation prompt 이름 로깅 수정
2. generation context pack 도입
3. grounded facts 보존 구조 도입
4. generation 전용 prompt budget 적용
5. 모델 route 재조정

### 5.2 Pro는 최종 단계에만 집중한다

Pro를 모든 generation polish에 쓰면 품질은 오를 수 있으나 비용과 지연이 과해진다. Pro는 다음 중 하나로 제한한다.

- 최종 output reviewer
- 최종 script + filming guide 확정 생성 1회
- grounded facts 기반 claim safety 최종 검수

## 6. 정보 우선순위 체계

compact 과정에서 소스별 우선순위를 명시한다.

| 우선순위 | 소스 | 처리 원칙 |
| ---: | --- | --- |
| 1 | Grounded web facts | 절대 보존. 출처, 검색 시각, confidence, claim boundary 포함 |
| 2 | 사용자 직접 입력 | 절대 보존. product_name, features, target, pain, proof, CTA |
| 3 | benchmark validation context | 절대 보존. total_cuts, cps, silence_ratio, face, risk constraints |
| 4 | product fact sheet | 핵심 claim과 금지 claim 보존 |
| 5 | benchmark compact | scene role, hook/proof/CTA 구조만 축약 |
| 6 | planning artifacts | winning angle, storyboard, script blueprint 중심 축약 |
| 7 | raw analysis/deep dive | downstream에는 summary만 전달 |
| 8 | LLM-generated prose | 필요한 경우만 요약 전달 |

## 7. 제안 아키텍처

### 7.1 신규 payload: `generation_context_pack`

generation LLM loop 시작 전에 한 번 생성한다.

```python
generation_context_pack = {
    "meta": {
        "project_id": "...",
        "generation_request_id": "...",
        "prompt_budget_version": "2026-04-generation-compact-v1",
        "source_context_chars": 113134,
        "final_pack_chars": 18000,
    },
    "grounded_fact_pack": {...},
    "user_intent_pack": {...},
    "benchmark_contract": {...},
    "benchmark_story_pattern": {...},
    "planning_contract": {...},
    "claim_safety_contract": {...},
    "generation_tasks": {...},
    "excluded_raw_context": {...},
}
```

### 7.2 `grounded_fact_pack`

grounded facts는 가장 높은 등급의 사실 정보로 분리한다.

```python
grounded_fact_pack = {
    "source_priority": "grounded_web",
    "retrieved_at": "2026-04-28T...",
    "queries": ["..."],
    "facts": [
        {
            "claim": "제품명/모델명/스펙",
            "status": "verified|unverified|conflicting",
            "source_url": "...",
            "source_title": "...",
            "evidence_snippet": "...",
            "usage_rule": "can_claim|soft_claim|do_not_claim"
        }
    ],
    "claim_boundaries": [
        "공식 출처가 없는 수치 성능은 단정하지 않는다.",
        "사용자가 입력한 차별점은 촬영 proof가 있을 때만 강하게 말한다."
    ]
}
```

규칙:

- grounded result를 요약하더라도 `source_url`, `claim`, `usage_rule`은 보존한다.
- 최종 script reviewer는 `grounded_fact_pack`을 기준으로 과장 claim을 검사한다.
- grounded가 실패했을 때는 `grounded_fact_pack.status = "unavailable"`로 두고 사용자 입력/benchmark에 기반한 표현으로 낮춘다.

### 7.3 `benchmark_contract`

validation에 필요한 숫자는 축약하지 않는다.

```python
benchmark_contract = {
    "total_cuts": 14,
    "target_duration_sec": 30,
    "cps": 4.5,
    "silence_ratio": 0.15,
    "face_appears_in_video": true,
    "required_cut_count_tolerance": 0,
    "must_preserve": [
        "recommended_cut_count must match benchmark total_cuts",
        "CTA appears in final segment",
        "proof scene appears before CTA"
    ]
}
```

### 7.4 `benchmark_story_pattern`

전체 `benchmark_breakdown.scenes`를 그대로 넣지 않고 대표 구조만 넣는다.

```python
benchmark_story_pattern = {
    "scene_count": 8,
    "dominant_structure": ["hook", "problem", "solution", "proof", "cta"],
    "representative_beats": [
        {"role": "hook", "timing": "0-3s", "visual": "...", "subtitle": "..."},
        {"role": "proof", "timing": "mid", "visual": "...", "subtitle": "..."},
        {"role": "cta", "timing": "last", "visual": "...", "subtitle": "..."}
    ],
    "borrow_rules": [...],
    "avoid_rules": [...]
}
```

### 7.5 `planning_contract`

planning artifacts 전체가 아니라 generation에 필요한 실행 계약만 전달한다.

```python
planning_contract = {
    "winning_angle": {...},
    "storyboard_rewrite_plan": [
        {
            "beat_id": "beat_01_hook",
            "spoken_intent": "...",
            "subtitle_intent": "...",
            "line_budget_chars": 20,
            "subtitle_budget_chars": 30
        }
    ],
    "script_blueprint": {
        "hook_line_candidates": [...],
        "beat_script_outline": [...],
        "cta_variants": [...]
    },
    "filming_guide_blueprint": {
        "must_capture_shots": [...],
        "proof_focus": "...",
        "editing_rules": [...]
    }
}
```

## 8. Prompt별 입력 설계

### 8.1 `generation_polish_prompt`

목적: deterministic 초안을 한 번 정리한다.

입력:

- `generation_context_pack`
- 현재 `filming_guide` compact
- 현재 `script_markdown`

목표 크기:

- 전체 prompt 18k~25k chars

### 8.2 `generation_hook_polish_prompt`

목적: hook 0~3초만 수정한다.

입력:

- `generation_context_pack.benchmark_story_pattern.hook`
- `generation_context_pack.user_intent_pack`
- script의 hook row 또는 첫 2~3 cuts
- filming guide의 hook 관련 shot만

출력:

- 전체 script 재출력 금지
- patch 또는 changed rows만 반환

목표 크기:

- 전체 prompt 6k~10k chars

### 8.3 `generation_proof_polish_prompt`

목적: proof 장면의 촬영 가능성과 claim safety 강화.

입력:

- `grounded_fact_pack`
- `claim_safety_contract`
- proof 관련 cut rows
- proof 관련 filming guide shots

출력:

- proof rows patch
- prohibited claim list

목표 크기:

- 전체 prompt 8k~12k chars

### 8.4 `generation_cta_polish_prompt`

목적: CTA clarity만 보강.

입력:

- user CTA goal
- final 2~3 cuts
- benchmark CTA pattern

목표 크기:

- 전체 prompt 5k~8k chars

### 8.5 `generation_director_polish_prompt`

목적: 촬영 가이드만 정리.

입력:

- compact filming guide
- must_capture_shots
- production constraints
- grounded claim boundaries

목표 크기:

- 전체 prompt 8k~12k chars

### 8.6 `output_reviewer_prompt`

목적: 최종 검수. Pro 사용 후보.

입력:

- `generation_context_pack`
- 최종 script
- 최종 filming guide compact
- validation_context 핵심 숫자

목표 크기:

- 전체 prompt 15k~25k chars

## 9. LLM compaction 정책

### 9.1 원칙

LLM compaction은 매 호출마다 하지 않는다. generation 시작 전에 한 번만 수행하거나, deterministic compact 결과가 여전히 큰 경우에만 사용한다.

권장 순서:

1. deterministic compaction
2. budgeted JSON dump
3. 필요 시 one-shot LLM compaction
4. compact 결과 저장 및 재사용

### 9.2 deterministic compaction 우선

먼저 코드로 보존/삭제/축약 기준을 명확히 둔다.

장점:

- 비용 없음
- 재현 가능
- Temporal retry에서도 안정적
- claim/validation 필드 누락 위험을 줄임

### 9.3 LLM compaction 사용 조건

아래 조건 중 하나일 때만 사용한다.

- deterministic compact 후에도 `generation_context_pack`이 25k chars를 초과
- deep_dive_analysis가 category별로 복잡해 대표 takeaways 추출이 어려움
- grounded web result가 여러 출처에서 충돌해 conflict summary가 필요

사용 모델:

- 기본: `fast` route, `gemini-3.1-flash-lite-preview`
- grounded conflict resolution 또는 high-risk claim: `review` route, `gemini-2.5-pro`

출력 schema:

```json
{
  "grounded_fact_pack": {},
  "benchmark_story_pattern": {},
  "planning_contract": {},
  "claim_safety_contract": {},
  "compression_notes": [],
  "dropped_context": []
}
```

## 10. Context caching 적용 판단

Gemini 공식 문서에 따르면 context caching은 반복되는 입력 토큰을 여러 요청에서 재사용할 때 유효하다. 2.5 이상 모델에는 implicit caching이 기본 활성화되어 있으며, cache hit 가능성을 높이려면 큰 공통 내용을 프롬프트 앞쪽에 두고 비슷한 prefix를 짧은 시간 안에 반복 요청하는 것이 유리하다.

적용 방안:

### 10.1 1차: implicit caching 친화적 prompt ordering

별도 API 구현 없이 바로 적용 가능하다.

- `generation_context_pack`을 모든 generation prompt의 앞쪽에 둔다.
- prompt별 instruction과 patch target은 뒤쪽에 둔다.
- 공통 prefix를 최대한 동일하게 유지한다.

### 10.2 2차: explicit caching 검토

explicit caching은 구현량이 늘어난다. 다음 조건에서만 적용한다.

- generation 한 번에 동일 대형 context를 4회 이상 반복 호출
- compact 후에도 공통 context가 20k tokens 이상
- TTL 5~15분 안에 polish/review/repair가 모두 끝나는 구조

주의:

- cached content는 모델별로 생성되므로 route가 섞이면 캐시 재사용성이 낮아진다.
- 현재는 compact로 prompt 자체를 줄이는 편이 먼저다.

## 11. 모델 라우팅 고도화안

### 11.1 권장 기본값

```env
GEMINI_FAST_MODEL_NAME=gemini-3.1-flash-lite-preview
GEMINI_QUALITY_MODEL_NAME=gemini-2.5-flash
GEMINI_REVIEW_MODEL_NAME=gemini-2.5-pro
PLANNING_LLM_REVIEW_ROUTE=fast
GENERATION_LLM_ENABLED=true
```

### 11.2 단계별 추천

| 작업 | 추천 route | 이유 |
| --- | --- | --- |
| PT1 질문 생성 | `fast` | 구조화된 짧은 질문 생성 |
| PT2 gap selector | `fast` | 분류/충분성 판단 |
| slot readiness | `fast` | 저비용 반복 평가 |
| planning critic | `fast` | 현재 설정상 충분 |
| planning blueprint | `quality` | 창의적 구조 설계 |
| generation deterministic draft | no LLM | 재현성/속도 |
| generation global polish | `quality` | script/guide 개선 |
| generation targeted polish | `fast` 또는 `quality` | patch 범위가 작으면 fast 가능 |
| output reviewer | `review` | 최종 품질/claim 판단 |
| generation repair | `quality`, high-risk면 `review` | 실패 원인에 따라 승격 |
| grounded fact compaction | `fast` | 출처 보존형 구조화 |
| grounded claim final audit | `review` | 과장 claim 방지 |

### 11.3 자동 승격 정책

처음부터 Pro를 쓰지 않고, 아래 조건일 때만 승격한다.

- `claim_safety_report.risk_level in {"high", "critical"}`
- grounded facts에 conflict가 있음
- reviewer score 중 하나가 2 이하
- product category가 의료/금융/법률/안전 고위험군
- user provided product facts와 grounded facts가 불일치

## 12. 구현 계획

### Phase 0. 관측성 즉시 수정

파일:

- `src/platform/generation/generation_llm_engine.py`
- `src/agent/llm_client.py`

작업:

- generation `_generate_json()`에서 `prompt_name=prompt_name` 전달
- `usage_metadata`에서 가능한 경우 아래 필드 로그 추가
  - `prompt_token_count`
  - `candidates_token_count`
  - `thoughts_token_count`
  - `cached_content_token_count`
  - `total_token_count`
- prompt_length 로그에 `system_instruction_length` 추가
- generation 완료 로그에 `script_preview`는 유지하되 max 1,200 chars 제한

예상 로그:

```text
[GeminiClient] ... prompt=generation_polish_prompt route=quality prompt_chars=18322 prompt_tokens=4720 output_tokens=920 cached_tokens=0
```

완료 기준:

- generation prompt가 더 이상 `unknown`으로 찍히지 않음
- 프롬프트별 char/token 비용 추정 가능

### Phase 1. Generation prompt budgeting 도입

파일:

- `src/platform/generation/generation_prompt_budgeting.py`
- 또는 기존 `src/platform/prompt_budgeting.py` 확장

작업:

- generation prompt별 section budget 추가
- `_json_dump()`를 prompt/section aware dump로 교체
- 최소 섹션:
  - `generation_strategy_context_dump`
  - `validation_context_dump`
  - `filming_guide_dump`
  - `review_dump`
  - `script_dump`

권장 budget 초안:

```python
GENERATION_SECTION_CHAR_BUDGETS = {
    "generation_polish_prompt": {
        "generation_context_pack_dump": 12000,
        "filming_guide_dump": 5000,
        "script_dump": 7000,
    },
    "generation_hook_polish_prompt": {
        "generation_context_pack_dump": 5000,
        "target_script_dump": 3000,
        "target_guide_dump": 2500,
    },
    "output_reviewer_prompt": {
        "generation_context_pack_dump": 12000,
        "filming_guide_dump": 4500,
        "script_dump": 7000,
    },
}
```

완료 기준:

- generation prompt_length 평균 50% 이상 감소
- validation error 증가 없음

### Phase 2. `generation_context_pack` deterministic builder

신규 파일 후보:

- `src/platform/generation/generation_context_compactor.py`

함수:

```python
def build_generation_context_pack(
    *,
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
    filming_guide: dict[str, Any],
    script_markdown: str,
) -> dict[str, Any]:
    ...
```

세부 함수:

- `build_grounded_fact_pack(...)`
- `build_user_intent_pack(...)`
- `build_benchmark_contract(...)`
- `build_benchmark_story_pattern(...)`
- `build_planning_contract(...)`
- `build_claim_safety_contract(...)`
- `build_generation_task_contract(...)`

완료 기준:

- raw context와 compact context의 char 수가 로그에 모두 남음
- grounded facts와 validation 숫자가 누락되지 않음
- compact 결과가 Temporal retry에서 deterministic

### Phase 3. Targeted polish를 patch 기반으로 전환

현재 specialized polish는 전체 `filming_guide`와 전체 `script_markdown`을 입력하고 전체 결과를 다시 받는다. 이를 patch 기반으로 바꾼다.

신규 출력 schema 예시:

```json
{
  "script_patches": [
    {
      "target": "cut_id|timeline_range|row_index",
      "new_subtitle": "...",
      "new_narration": "...",
      "reason": "..."
    }
  ],
  "filming_guide_patches": [
    {
      "target": "must_capture_shots[0]",
      "new_value": "...",
      "reason": "..."
    }
  ],
  "polish_summary": "..."
}
```

적용 함수:

- `apply_script_patches(...)`
- `apply_filming_guide_patches(...)`

완료 기준:

- hook/proof/CTA/director polish prompt가 10k chars 이하
- patch 적용 후 `validate_generated_outputs()` 통과

### Phase 4. Grounded fact preservation and claim audit

파일:

- `src/platform/generation/generation_context_compactor.py`
- `src/platform/generation/generation_llm_engine.py`
- `src/agent/llm_client.py`

작업:

- grounded metadata를 `grounded_fact_pack`으로 구조화
- final reviewer prompt에 `grounded_fact_pack` 필수 포함
- deterministic claim guardrail에서 `usage_rule=do_not_claim` 위반 검사
- grounded facts가 없는 경우 script에 “공식/검증/최고/1위” 등 과장 표현 제한

완료 기준:

- grounded source가 있는 claim은 source URL과 함께 trace에 남음
- grounded source 없는 claim은 soft wording으로 낮아짐

### Phase 5. Model route policy 적용

신규 설정 후보:

```python
generation_polish_route: str = "quality"
generation_targeted_polish_route: str = "fast"
generation_review_route: str = "review"
generation_grounded_compact_route: str = "fast"
generation_high_risk_review_route: str = "review"
```

환경변수 후보:

```env
GENERATION_POLISH_ROUTE=quality
GENERATION_TARGETED_POLISH_ROUTE=fast
GENERATION_REVIEW_ROUTE=review
GENERATION_GROUNDED_COMPACT_ROUTE=fast
```

완료 기준:

- prompt별 route가 로그에 명확히 찍힘
- category/risk 기반 route 승격 가능

### Phase 6. Token/cost dashboard 로그

추가 로그:

```text
[GenerationCostTrace] prompt=generation_polish_prompt model=gemini-2.5-flash route=quality prompt_chars=18322 prompt_tokens=4720 output_tokens=920 estimated_cost_usd=0.0037
[GenerationContextCompact] raw_strategy_chars=74200 raw_validation_chars=4200 raw_guide_chars=11200 final_pack_chars=16400 compression_ratio=0.18 grounded_facts=7
```

집계:

- project_id
- generation_request_id
- prompt_name
- model
- route
- prompt_chars
- prompt_tokens
- output_tokens
- cached_tokens
- elapsed_ms
- estimated_cost_usd

완료 기준:

- 한 generation request의 총 estimated cost가 한 줄로 집계됨
- 가장 큰 prompt_name top N 확인 가능

## 13. 테스트 계획

### 13.1 Unit tests

추가 테스트 후보:

- `tests/platform/generation/test_generation_context_compactor.py`
- `tests/platform/generation/test_generation_prompt_budgeting.py`
- `tests/platform/generation/test_generation_llm_engine_prompt_names.py`

검증:

- compact pack이 필수 필드를 보존하는지
- grounded facts가 누락되지 않는지
- total_cuts/recommended_cut_count contract가 유지되는지
- section budget 초과 시 fallback summary가 생성되는지

### 13.2 Fixture regression

기존 product promotion fixture를 기준으로 다음을 비교한다.

- compact 전/후 final script line count
- `validate_generated_outputs` 통과 여부
- reviewer score
- prompt_chars 합계
- generation duration

### 13.3 Runtime smoke

실제 Temporal workflow에서 확인할 로그:

```text
[GenerationContextCompact]
[GeminiClient] prompt=generation_polish_prompt
[GeminiClient] prompt=output_reviewer_prompt
[GenerationCostTrace]
generation AI activity 완료 ... script_preview=...
```

## 14. 위험과 대응

| 위험 | 설명 | 대응 |
| --- | --- | --- |
| grounded fact 손실 | compact 중 최신 웹 사실이 사라질 수 있음 | grounded_fact_pack은 별도 top-level로 보존 |
| script 품질 저하 | Lite로 과도하게 낮추면 창의성이 약해질 수 있음 | 최종 polish/reviewer는 quality/review 유지 |
| patch 적용 오류 | targeted polish가 script row를 잘못 수정할 수 있음 | patch 적용 후 deterministic validation |
| 캐싱 복잡도 증가 | explicit caching 구현/운영 부담 | 1차는 implicit caching 친화적 prompt ordering만 적용 |
| 비용 추정 부정확 | char 기반 추정은 토큰과 다름 | usage_metadata 기반 token logging 도입 |

## 15. 우선순위 체크리스트

### P0. 즉시

- [x] generation `_generate_json()`에 `prompt_name=prompt_name` 전달
- [x] generation prompt별 char/token/elapsed 로그 추가
- [x] generation 완료 script preview 길이 제한 확인

### P1. 1차 최적화

- [x] `generation_context_compactor.py` 추가
- [x] `generation_context_pack` deterministic builder 구현
- [x] grounded facts, user facts, benchmark contract 분리
- [x] generation prompt budget utility 적용

### P2. 2차 최적화

- [x] targeted polish prompts를 patch schema로 전환
- [x] patch apply 후 validation 추가
- [x] route 설정을 prompt별로 분리
- [x] fast/quality/review A/B 로그 비교

### P3. 운영 고도화

- [x] usage_metadata 기반 estimated cost 집계
- [x] implicit caching hit 여부 로그
- [x] explicit caching 적용 타당성 재평가
- [x] Notion/API 운영 문서에 모델 라우팅 정책 반영

### P3 결정 기록

명시적 context caching은 1차 적용에서 제외한다. 현재 우선순위는 compaction과 patch-only prompt로 반복 입력 자체를 줄이는 것이다. Gemini 2.5+의 implicit caching은 `cached_tokens`, `cache_hit_ratio`, `estimated_cost_usd` 로그로 관측한다.

명시적 caching은 아래 조건이 실제 로그로 확인될 때 재검토한다.

- compaction 이후에도 동일한 stable prefix가 prompt당 20k tokens 이상 남는다.
- 한 generation request 안에서 같은 prefix가 4회 이상 재사용된다.
- p95 latency 또는 estimated cost가 목표 범위를 벗어난다.
- grounded web facts, benchmark contract, planning contract가 TTL 동안 변경되지 않는다고 보장할 수 있다.

## 16. 기대 결과

성공 시 예상 변화:

| 항목 | 현재 | 목표 |
| --- | ---: | ---: |
| generation polish prompt | 110k+ chars | 15k~25k chars |
| targeted polish prompt | 110k+ chars | 5k~12k chars |
| reviewer prompt | 110k+ chars | 15k~25k chars |
| generation LLM loop | 2~3분+ | 45~90초 |
| `prompt=unknown` | 있음 | 없음 |
| grounded fact trace | 섞여 있음 | top-level 보존 |

## 17. 최종 권고

가장 안전한 진행 순서는 다음이다.

1. 먼저 관측성부터 고친다. `prompt=unknown`을 제거하고 token usage를 로그에 남긴다.
2. generation context를 deterministic하게 compact한다.
3. grounded facts를 별도 top-level fact pack으로 보존한다.
4. prompt별 budget을 적용한다.
5. targeted polish를 patch 기반으로 줄인다.
6. 마지막에 모델 route를 조정한다.

모델 라우팅만 먼저 바꾸면 비용은 조금 줄어도, 11만 character 반복 구조는 그대로 남는다. 반대로 compact를 먼저 적용하면 2.5 Flash 유지 상태에서도 비용, 지연, JSON 안정성이 동시에 좋아지고, 이후 Pro를 최종 스크립트/검수에만 쓰는 전략이 훨씬 현실적이 된다.
