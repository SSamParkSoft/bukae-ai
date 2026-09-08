# Category Question Matrix

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

Owner: `bukae-ai`
Role: planning runtime index

## 목적

이 문서는 planning runtime이 사용하는 category contract, prompt bundle entrypoint, current PT1 question-card slot/axis surface를 한곳에서 정리한다.

category 의미, required/priority slot, QA focus의 canonical source는 `src/domain/category_profiles.py`다.  
prompt 선택은 `src/agent/prompt_registry.py`, prompt bundle 파일 위치는 `src/agent/prompts/planning/categories/<prompt_variant>/`를 기준으로 본다.

## 현재 계약 요약

- PT1은 `부족 슬롯 질문 캔버스`다.
- 서버/AI는 프론트 8개 category를 canonical category로 그대로 보존한다.
- category 값이 있으면 다른 category로 fallback하지 않는다. 기본값 `PRODUCT_PROMOTION`은 category 정보가 비어 있을 때만 사용한다.
- 질문 수는 고정 4~6장 정책이 아니다. missing/priority slot을 기준으로 필요한 만큼 생성한다.
- 자유서술 분류, slot readiness, pt.2 micro rewrite는 모두 category별 prompt bundle을 통한 LLM-only 경로다.
- generation prompt는 아직 shared bundle을 쓰지만 `categoryProfile`과 normalized planning context를 함께 읽는다.

## 8-Category Contract

| Canonical category | Frontend key | Prompt variant | Required slots | QA focus |
| --- | --- | --- | --- | --- |
| `PRODUCT_PROMOTION` | `product-promo` | `product_promotion` | `core_subject`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal` | `proof`, `cta`, `originality` |
| `INFORMATION` | `information` | `information` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `clarity`, `structure`, `retention` |
| `REVIEW` | `review` | `review` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms`, `product_name` | `proof`, `tone`, `credibility` |
| `TUTORIAL` | `tutorial` | `tutorial` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `clarity`, `steps`, `failure_prevention` |
| `VLOG` | `vlog` | `daily_vlog` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `tone`, `story_flow`, `authenticity` |
| `SELF_NARRATIVE` | `self-narrative` | `self_narrative` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `persona`, `tone`, `message_clarity` |
| `CHALLENGE_MEME` | `challenge-meme` | `challenge_meme` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `hook`, `rhythm`, `novelty` |
| `INTERVIEW_TALK` | `interview-talk` | `interview_talk` | `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms` | `insight`, `flow`, `speaker_authenticity` |

상세 category wording과 follow-up 기준은 각 prompt bundle이 갖는다. 현재 별도 runtime 문서가 있는 category는 `PRODUCT_PROMOTION`이며, 다른 category의 상세 기준은 일단 prompt bundle과 category profile을 canonical로 본다.

## Runtime 공통 원칙

- PT1 질문 생성에는 benchmark compact context만 사용한다.
- 전체 benchmark raw payload를 PT1 prompt에 넣지 않는다.
- 직접 입력 텍스트는 category prompt registry가 선택한 `*_pt1_text_field_classifier_prompt`로 분류한다.
- 규칙 기반 분류 fallback은 사용하지 않는다.
- `source_prefill`은 `canonicalSlotState.source_prefill`과 planning artifacts에 보존한다.

## Current PT1 Slot / Axis Surface

현재 fast PT1 question-card DTO는 category bundle이 달라도 아래 shared slot/axis namespace를 쓴다.

현재 `slotKey`:

- `core_subject`
- `target_audience`
- `hook_point`
- `story_direction`
- `core_message`
- `target_reaction`
- `proof_source`
- `cta_goal`
- `production_constraints`

현재 `questionAxis`:

- `product_fact`
- `audience`
- `hook`
- `story`
- `message`
- `reaction`
- `cta`
- `proof`
- `production`

축 매핑:

- `product_fact -> core_subject`
- `audience -> target_audience`
- `hook -> hook_point`
- `story -> story_direction`
- `message -> core_message`
- `reaction -> target_reaction`
- `cta -> cta_goal`
- `proof -> proof_source`
- `production -> production_constraints`

주의:

- category profile의 `required_slots` / `priority_slots`와 PT1 question-card `slotKey`는 같은 레이어가 아니다.
- `planningArtifacts.slot_readiness`와 일부 bridge payload에는 호환성 키 `viewer_problem`, `main_benefit`, `benchmark_transfer_intent`가 여전히 나타날 수 있다.
- 위 호환성 키를 current PT1 question-card 주 슬롯 이름으로 다시 문서화하지 않는다.

## 질문 카드 Output Contract

- `questionId`
- `slotKey`
- `questionAxis`
- `title`
- `referenceInsight`
- `referenceApplication`
- `question`
- `responseType`
- `options`
- `allowCustom`
- `customPlaceholder`
- `fields`
- `submitLabel`
- `required`
- `reasonWhyAsked`
- `priority`
- `source`

## 유지보수 규칙

새 category를 추가하거나 바꿀 때는 아래를 먼저 맞춘다.

1. `src/domain/category_profiles.py`의 canonical category / label / frontend key / prompt variant
2. `src/agent/prompts/planning/categories/<prompt_variant>/`의 prompt quartet
3. `src/agent/prompt_registry.py` 등록
4. prompt layout / category profile test
5. 이 문서와 관련 runtime 문서
6. 필요하면 category 전용 상세 문서 추가

카테고리별 질문 문구와 sufficiency 기준을 이 문서에 장문으로 복제하지 않는다. 이 문서는 index와 contract 차이만 유지한다.
