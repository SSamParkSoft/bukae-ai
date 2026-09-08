# Prompt Engineering Guidelines

Owner: `bukae-ai`
Role: 프롬프트 작성/리뷰 기준 문서
Status: Active for retained readiness/planner/generation; historical for retired PT1/PT2

> 2026-09-08: PT1/PT2 질문 엔진·prompt는 제거됐다. 이 문서의 질문 생성/selector 관련 절은 과거 품질 기록이며 현재 실행 지침이 아니다. readiness, template planner와 generation에 대한 지침은 유지한다.

## 목적

이 문서는 `bukae-ai`의 PT1 질문 생성, PT2 대화 질문, slot readiness 평가, 최종 기획/촬영가이드/스크립트 생성 프롬프트를 작성하거나 수정할 때 참고하는 기준이다.

프롬프트는 단순히 "더 자세히 명령하는 문서"가 아니라, 모델이 긴 컨텍스트 안에서도 같은 판단 순서와 출력 품질을 유지하도록 만드는 실행 계약이다.

현재 active prompt bundle과 legacy 제거 기준은 `quality/prompt-registry.md`를 함께 본다.

## Reference ideation v1: 아이디어 제안과 상세 제작의 구분

2026-09-07 사용자 합의. `src/platform/reference_ideation/runtime.py`의 신규 ideation 결과는 두 레퍼런스의 연결에서 발견되는 의외성과 새로운 기획 가능성을 보여주는 아이디어 제안이다. 촬영 기획서나 완성 대본이 아니다. 기존 PT2/최종 촬영가이드의 상세 제작 기준을 이 경로에 그대로 적용하지 않는다.

- 주제×표현2개, 공통 프레임워크의 새 소재 적용1개, 공통 원리의 새 포맷 창안1개와 기존 JSON 계약을 유지한다.
- `direction`은 발상을 한 문장으로 제시하고, `hookExample`은 영상 첫 대사 한 문장만 쓴다. 장면·소품·진행자 동작 묘사를 후킹에 붙이지 않는다.
- 설명은 새로운 연결과 도출 논리가 이해되는 만큼 작성한다. 예시는 대표 사례이며 촬영 순서·화면 배치·라운드별 상세 계획까지 요구하지 않는다.
- 원문에서 확인한 사실과 새 제안은 구분한다. 문장 수·창의성 등 의미 품질은 LLM 지시와 실제 결과 검토로 다루며 Python 정규식 분류를 추가하지 않는다.
- prompt 회귀는 지시 유지 여부를 확인할 뿐, 실제 모델 출력 품질 개선의 증거는 아니다. 유료 호출 결과 평가는 별도로 수행한다.

## 참고 출처

### OpenAI Prompt Engineering Best Practices

Source: https://help.openai.com/en/articles/6654000-prompt-engineering-guide

핵심 요지:

- 지시는 프롬프트 앞부분에 두고, 컨텍스트와 명확히 분리한다.
- 원하는 결과의 맥락, 형식, 길이, 스타일, 제약을 구체적으로 설명한다.
- 출력 형식은 말로만 설명하지 말고 예시로 보여준다.
- 모호한 표현을 줄이고 수치/형식 기준을 준다.
- "하지 말라"만 쓰기보다 "대신 무엇을 하라"를 함께 쓴다.

우리 시스템 적용:

- `system_instruction`에는 역할과 철학을 둔다.
- `prompt_template`에는 입력 블록, 판단 순서, 슬롯별 정책, 출력 계약을 분리한다.
- 카테고리별로 질문 축, readiness 기준, follow-up 기준이 달라지는 prompt는 `src/agent/prompts/planning/categories/<category_slug>/`에 둔다.
- 공용 prompt는 `shared`에 두되 특정 카테고리 전용 가정이 들어가면 category prompt로 분리한다.
- 호출부는 category prompt registry를 통해 `category + purpose -> prompt_name`으로 선택한다. 파일 위치만 나누고 호출부 문자열을 하드코딩하지 않는다.
- 금지어 목록만 두지 말고 허용되는 질문 방향과 대체 질문 형태를 같이 둔다.

### OpenAI Custom GPT Instruction Guidelines

Source: https://help.openai.com/en/articles/9358033

핵심 요지:

- 복잡한 지시는 작은 단계로 나눈다.
- 조건별로 `Trigger -> Instruction` 형태를 쓰면 누락과 병합이 줄어든다.
- 중요한 제약은 반복해서 강조할 수 있다.
- 작업 후 자기검사를 넣어 세부 지시를 놓치지 않게 한다.
- 용어와 기대 결과를 명확히 정의하고 예시로 고정한다.

우리 시스템 적용:

- PT2 프롬프트에는 `작업 원칙`, `묻는 정보의 범위`, `슬롯별 질문 방식`, `문장 작성 규칙`, `출력 전 검사`를 분리한다.
- "사용자가 촬영 소재를 이미 답함 -> 연출/구도/감정 표현을 묻지 않음"처럼 조건별 행동을 명령으로 둔다.
- 출력 직전 체크리스트를 프롬프트에 포함한다.

### Anthropic Clear and Direct Prompting

Source: https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/be-clear-and-direct

핵심 요지:

- 모델을 맥락 없는 새 직원처럼 보고, 목표와 업무 맥락을 명확히 설명한다.
- 결과가 어디에 쓰이는지, 대상 사용자가 누구인지, 성공한 결과가 무엇인지 알려준다.
- 여러 작업은 순서 있는 단계로 제공한다.

우리 시스템 적용:

- PT2 질문 생성기는 "사용자에게 기획을 시키는 도구"가 아니라 "사용자가 가진 사실만 짧게 받아 AI가 기획으로 완성하는 도구"라고 명시한다.
- 사용자는 광고 기획자, 카피라이터, 촬영 감독이 아니라는 역할 경계를 시스템 지시에 둔다.
- 성공 기준은 "사용자가 답하기 쉬운 사실 질문 1개"다.

### Anthropic XML/Tag Prompt Structuring

Source: https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/use-xml-tags

핵심 요지:

- 지시, 컨텍스트, 예시, 출력 형식을 태그나 명확한 구획으로 나누면 혼동이 줄어든다.
- 같은 태그명을 일관되게 쓰고, 태그 이름을 지시문에서 참조한다.
- 예시와 지시가 섞이지 않도록 구조를 둔다.

우리 시스템 적용:

- YAML 프롬프트에서도 아래처럼 명확한 구획을 쓴다.
  - `[작업 원칙]`
  - `[묻는 정보의 범위]`
  - `[슬롯별 질문 방식]`
  - `[좋은/나쁜 예시]`
  - `[출력 전 검사]`
  - `[출력]`
- 큰 입력 블록은 `selected_gap`, `slot_readiness`, `recent_pt2_messages`처럼 의미가 드러나는 이름으로 분리한다.

### Anthropic Long Context Tips

Source: https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/long-context-tips

핵심 요지:

- 긴 컨텍스트에서는 문서/입력과 질문/지시의 위치와 구조가 중요하다.
- 문서와 메타데이터를 태그로 감싸면 모델이 정보를 더 잘 구분한다.
- 필요한 경우 답변 전에 관련 근거를 먼저 찾게 하면 노이즈를 줄일 수 있다.

우리 시스템 적용:

- raw benchmark payload 전체를 질문 프롬프트에 넣지 않는다.
- PT1/PT2에는 compact context와 최근 메시지만 넣는다.
- 필요한 입력은 "최근 답변", "현재 슬롯 값", "부족 슬롯", "벤치마크 요약"처럼 짧고 의미 단위로 분리한다.

### Google Vertex AI Prompt Design Strategies

Source: https://cloud.google.com/vertex-ai/generative-ai/docs/learn/prompts/prompt-design-strategies

핵심 요지:

- 프롬프트 성능은 내용과 구조 모두의 영향을 받는다.
- 목표, 컨텍스트, 예시, 출력 형식, 시스템 지시를 포함할 수 있다.
- 프롬프트는 테스트 기반으로 반복 개선해야 한다.
- 성공 기준과 평가 방법을 먼저 정해야 한다.

우리 시스템 적용:

- 프롬프트 변경은 테스트 fixture 또는 실제 실패 로그를 기준으로 한다.
- PT2 질문 품질은 "반복 질문 여부", "사용자에게 기획을 떠넘기지 않는지", "한 슬롯 한 사실만 묻는지"로 평가한다.
- 프롬프트만 수정하지 말고 selector, readiness evaluator, surface contract와 함께 검증한다.
- Slot readiness의 `reason`, `follow_up_goal`, `reference_insight`, `reference_application`, `reason_why_asked`
  계열 설명 필드는 운영 안정성을 위해 240자까지 허용한다. UI 선택지 설명(`option.description`)은 짧게 스캔되어야 하므로 80자 제한을 유지한다.

## Bukae 프롬프트 작성 원칙

### 0. 사용자 노출 문장은 쉽게 읽히는 전문가 톤으로 쓴다

분석, 질문, 기획안, 촬영가이드처럼 사용자가 직접 읽는 문장은 아래 기준을 따른다.

- 짧고 명확하지만 가볍지 않게 쓴다.
- 전문적이지만 어려운 말로 숨지 않는다.
- "좋다", "효과적이다"에서 끝내지 않고, 어떤 화면/답변/근거 때문에 그런지 붙인다.
- 사용자가 다음 행동을 바로 이해할 수 있게 쓴다.

나쁜 방식:

```text
빠른 편집으로 몰입감을 높입니다.
```

좋은 방식:

```text
재료가 들어가는 순간마다 컷을 넘겨 조리 대기 시간을 줄입니다.
사용자는 핵심 행동만 보게 돼 끝까지 보기 쉽습니다.
```

### 1. 철학은 system instruction에 둔다

프롬프트의 최상위 역할과 제품 철학은 `system_instruction`에 둔다.

PT2 계열 프롬프트는 아래 철학을 반드시 공유한다.

- 사용자는 광고 기획자, 카피라이터, 촬영 감독이 아니다.
- 사용자가 가진 사실만 짧게 받고 AI가 기획으로 완성한다.
- 훅, 카피, 장면 순서, 촬영 구도, 감정 표현, 편집 리듬은 AI가 결정한다.
- PT2는 완벽한 전략 문서를 받아내는 단계가 아니라 최소 충분 단서를 확보하는 단계다.

### 2. 명령은 판단 순서로 쓴다

좋지 않은 방식:

```text
사용자에게 기획을 시키지 마세요. 질문을 잘 만드세요.
```

좋은 방식:

```text
1. selected_gap.slot을 확인한다.
2. recent_pt2_messages에서 이미 답한 사실을 찾는다.
3. 아직 비어 있는 정보가 사용자가 직접 알 수 있는 사실인지 판단한다.
4. AI가 결정할 수 있는 연출/카피/구도라면 묻지 않는다.
5. 한 슬롯, 한 사실, 한 문장 질문으로 바꾼다.
```

### 3. 금지보다 대체 행동을 같이 준다

좋지 않은 방식:

```text
촬영 구도를 묻지 마라.
```

좋은 방식:

```text
촬영 구도는 AI가 결정한다.
대신 사용자가 실제로 촬영 가능한 소재, 장소, 제품 고유 정보, CTA 목적지 중 하나만 묻는다.
```

### 4. 좋은 예시와 나쁜 예시를 함께 둔다

프롬프트가 자주 흔들리는 지점에는 few-shot 예시를 넣는다.

예:

```yaml
bad:
  question: "머리카락 청소 스트레스를 한 장면으로 묘사해 주세요."
  reason: "사용자에게 장면 기획과 감정 표현을 요구한다."

good:
  question: "머리카락 흡입 장면은 집에서 직접 촬영 가능한가요?"
  reason: "사용자만 아는 촬영 가능 사실을 묻는다."
```

### 5. 출력 전 검사를 둔다

질문 생성 프롬프트는 최종 출력 전에 아래 조건을 만족해야 한다.

- 사용자가 본인만 아는 사실을 묻는가?
- 이미 답한 내용을 다시 묻지 않는가?
- 기획자/카피라이터/촬영 감독의 일을 사용자에게 요구하지 않는가?
- 한 슬롯만 묻는가?
- 한 문장인가?
- UI에서 바로 보여줘도 어색하지 않은가?

### 6. 프롬프트만으로 해결하지 않는다

반복 질문, 종료 조건, blocking/weak 판단은 프롬프트만으로 고치지 않는다.

같이 봐야 할 코드:

- `src/platform/planning/slot_readiness.py`
- `src/platform/runtime_entrypoints.py`

프롬프트는 표현과 판단 보조를 담당하고, 종료 조건과 반복 억제는 selector/runtime에서 보장한다.

## PT2 질문 프롬프트 리뷰 체크리스트

- 질문이 사용자의 사실을 묻는가?
- 질문이 기획/카피/연출을 요구하지 않는가?
- 질문이 이미 확보한 증명 장면을 다시 캐묻지 않는가?
- `selected_gap.slot`을 바꾸지 않는가?
- 한 번에 하나의 슬롯만 채우는가?
- `reference_insight`가 벤치마크/숏폼 설득력과 연결되는가?
- `reason_why_asked`가 촬영가이드/스크립트 사용처를 설명하는가?
- 좋은/나쁜 예시가 최신 실패 로그를 반영하는가?
