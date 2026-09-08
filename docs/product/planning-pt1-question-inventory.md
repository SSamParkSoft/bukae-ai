# Planning Pt.1 Question Inventory

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

Owner: `bukae-ai`
Role: planning runtime 질문 생성 기준 문서

이 문서는 AI worker가 PT1 질문을 생성/보정할 때 따르는 current fast-question slot/axis inventory와 category prompt routing을 정리한다.  
프론트/API가 렌더링해야 하는 카드 DTO shape는 `bukae-backend/docs/product/planning-pt1-question-inventory.md`를 함께 본다.

## 목적

이 문서는 `bukae-ai` planning runtime이 `AI 기획 pt.1` 질문 카드를 생성할 때 따라야 하는 current inventory를 정리한다.

이 문서는 카테고리별 고정 질문폼을 정의하지 않는다. PT1 질문의 기준은 레퍼런스 구조이고, category bundle은 그 구조를 어떤 콘텐츠 의도로 변환할지 보정한다.

이 문서는 아래를 정의한다.

- 8-category routing contract
- current PT1 `slotKey` / `questionAxis`
- 축과 슬롯의 매핑
- category bundle별 PT1 / PT2 focus
- LLM 재시도와 readiness 관련 현재 제약

## Category Routing Contract

- canonical category:
  - `PRODUCT_PROMOTION`, `INFORMATION`, `REVIEW`, `TUTORIAL`, `VLOG`, `SELF_NARRATIVE`, `CHALLENGE_MEME`, `INTERVIEW_TALK`
- prompt variant:
  - `product_promotion`, `information`, `review`, `tutorial`, `daily_vlog`, `self_narrative`, `challenge_meme`, `interview_talk`
- prompt purpose:
  - `pt1_text_field_classifier`
  - `pt1_fast_question`
  - `pt1_missing_slot_repair`
  - `slot_readiness_evaluator`
  - `pt2_micro_question_rewrite`
- prompt bundle path:
  - `src/agent/prompts/planning/categories/<prompt_variant>/`

PT1 / PT2 focus는 category마다 다르다.

| Prompt variant | PT1 should collect | PT2 should clarify |
| --- | --- | --- |
| `product_promotion` | 홍보 대상, 타겟, 훅, 메시지, 증명 소재, CTA | 약한 proof, vague target, weak CTA, 실행 가능한 장면 |
| `information` | 주제, 대상 지식 수준, 핵심 주장, 구조, 근거, takeaway | 불명확한 claim, 근거 부족, 저장 가치 부족 |
| `tutorial` | 목표 결과, 준비물/조건, 단계, 실패 방지 포인트, 완료 근거 | 단계 누락, 제약 누락, before/after 부족 |
| `review` | 리뷰 대상, 사용 맥락, 평가 기준, 장단점, verdict, 근거 | 실사용 증거 부족, 기준 불명확, 추천 결론 약함 |
| `daily_vlog` | 하루/이벤트 테마, 감정선, 핵심 장면, 톤, 여운 | 이야기 축 약함, 순간 포인트 부족, 감정 payoff 약함 |
| `self_narrative` | 개인 premise, 갈등, 전환점, 교훈, resonance | episode 구체성 부족, transformation 불명확 |
| `challenge_meme` | 밈 문법, twist, 참여 장치, 리듬, payoff | trend grammar 불명확, twist 약함, 참여 action 부재 |
| `interview_talk` | 주제/게스트, 질문 arc, 핵심 발언, 인사이트, CTA | 질문 흐름 약함, quote moment 부족, takeaway 불명확 |

## Current PT1 Slot Inventory

현재 fast PT1 card가 surface하는 `slotKey`:

- `core_subject`
  - 현재 콘텐츠의 핵심 대상 / 주제 / 리뷰 대상 / 이야기 주체
- `target_audience`
  - 가장 먼저 설득하거나 공감시킬 시청자
- `hook_point`
  - 초반 2~3초에서 멈추게 할 포인트
- `story_direction`
  - 전개 순서와 구조 선택
- `core_message`
  - 영상 종료 후 남겨야 할 핵심 인식
- `target_reaction`
  - 저장, 공감, 신뢰, 구매 비교, 댓글 등 목표 반응
- `proof_source`
  - 화면으로 보여줄 수 있는 근거 / 시연 / 인용 / 장면
- `cta_goal`
  - 마지막 행동 목표
- `production_constraints`
  - 실제로 찍거나 제시할 수 있는 환경, 자료, 컷 제약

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

축과 슬롯 매핑:

- `product_fact -> core_subject`
- `audience -> target_audience`
- `hook -> hook_point`
- `story -> story_direction`
- `message -> core_message`
- `reaction -> target_reaction`
- `cta -> cta_goal`
- `proof -> proof_source`
- `production -> production_constraints`

## 현재 제약과 해석 규칙

- PT1 prompt는 benchmark compact context만 사용한다.
- category bundle은 wording과 sufficiency focus를 바꾸지만 DTO shape는 shared slot/axis namespace를 유지한다.
- 이미 intake나 existing fact sheet에 있는 값은 다시 묻지 않는다.
- 질문은 선택지 우선이다.
- `직접 입력`은 보조 수단으로만 둔다.
- `core_subject`가 generic하면 form 질문을 우선한다.
- pt.1에서는 blueprint / critic / repair / full brief generation을 실행하지 않는다.
- LLM 실패 / timeout 시 낮은 품질 질문으로 대체하지 않고 planning activity를 실패 처리한다.
- LLM이 정상 JSON을 반환했지만 target slot 일부를 누락한 경우에는 누락 slot만 LLM에 재요청한다.
- `PRODUCT_PROMOTION`은 전용 missing-slot repair prompt를 사용하고, non-product category는 shared category-aware repair prompt를 사용한다.
- 재시도 후에도 target slot 일부가 누락되면 질문 템플릿으로 보강하지 않고 planning activity를 실패 처리한다.
- readiness / bridge payload 일부는 호환성 키 `viewer_problem`, `main_benefit`, `benchmark_transfer_intent`를 유지한다.
  - 이 키들은 현재 PT1 card main slot 이름이 아니라 evaluation / bridge compatibility layer다.

## 상세 참조

구체 DTO shape와 API payload 예시는 backend 저장소 문서를 함께 본다.

- [planning-pt1-question-inventory.md](/Users/sehyeon/bukae/bukae-backend/docs/product/planning-pt1-question-inventory.md)
