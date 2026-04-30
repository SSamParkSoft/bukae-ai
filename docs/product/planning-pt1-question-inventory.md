# Planning Pt.1 Question Inventory

Owner: `bukae-ai`
Role: planning runtime 질문 생성 기준 문서

이 문서는 AI worker가 PT1 질문을 생성/보정할 때 따르는 레퍼런스 구조 기반 질문 인벤토리다.  
프론트/API가 렌더링해야 하는 카드 DTO shape는 `bukae-backend/docs/product/planning-pt1-question-inventory.md`를 함께 본다.

## 목적

이 문서는 `bukae-ai` planning runtime이 `AI 기획 pt.1` 질문 카드를 생성할 때 따라야 하는 표준 질문 인벤토리다.

이 문서는 카테고리별 고정 질문폼을 정의하지 않는다. PT1 질문의 기준은 레퍼런스 영상에서 분석된 바이럴 구조이며, 카테고리는 그 구조를 상품홍보 결과물로 변환하는 보정값이다.

이 문서는 아래를 정의한다.

- 레퍼런스 질문 축
- 상품홍보 canonical 실행 슬롯
- 축과 슬롯의 매핑
- 각 슬롯의 질문 문구 방향
- 대표 선택지 초안
- 질문을 묻는 이유
- pt.2에서 추가 보강해야 하는 포인트

## 기본 규칙

- MVP에서는 `PRODUCT_PROMOTION` 질문 카드만 우선 구현한다.
- pt.1 질문 생성은 `PRODUCT_PROMOTION` 기준표, intake fixed inputs, benchmark compact context를 사용한 LLM 1회 호출을 목표로 한다.
- 질문은 레퍼런스의 hook/story/message/reaction/CTA/proof 구조를 먼저 설명하고, 그 구조를 사용자 상품홍보에 어떻게 적용할지 묻는다.
- 전체 benchmark raw payload를 질문 prompt에 넣지 않는다.
- LLM 실패 / timeout 시 낮은 품질의 rule-based fallback 질문으로 대체하지 않고 planning activity를 실패 처리한다.
- 단, LLM이 정상 JSON을 반환했지만 target slot 일부를 누락한 경우에는 누락 slot만 fallback 질문으로 보강한다.
  - fallback은 질문 surface 복구 전용이며 readiness/slot score를 규칙으로 올리지 않는다.
  - fallback 질문은 `source=fallback`으로 남긴다.
- pt.1에서는 후보 기획안 생성, blueprint 생성, critic bundle, repair loop를 실행하지 않는다.
- 질문 수는 기본 5개, 최대 6개를 목표로 하며, `PRODUCT_PROMOTION` canonical 8개 필드 중 생성 차단 정보가 부족한 항목을 우선 노출한다.
- 질문은 선택지 우선이다.
- `직접 입력`은 항상 보조 수단으로 열어둘 수 있다.
- `idea_maturity`는 직접 묻지 않고 `coreMaterial`과 초기 응답 구체성으로 내부 추론한다.
- 이미 intake나 existing fact sheet에 있는 값은 다시 묻지 않는다.

## 레퍼런스 질문 축

- `product_fact`
  - 상품명, 모델명, 핵심 기능, 차별점, 보여줄 근거
- `hook`
  - 초반 3초에서 시선을 멈추게 할 문제, 변화, 반전, 강한 결과
- `story`
  - 결과 먼저, 문제 후 해결, 전후 비교, 과정 축적 같은 전개 방식
- `message`
  - 영상이 끝난 뒤 제품에 대해 남길 핵심 인식
- `reaction`
  - 신뢰, 공감, 구매 욕구, 댓글, 저장/공유 등 원하는 시청자 반응
- `cta`
  - 상세페이지, 구매, 문의, 댓글, 저장/공유 등 마지막 행동
- `proof`
  - 실제 사용 장면, 데모, 전후 비교, 리뷰, 수치 근거

## 상품홍보 canonical 슬롯

### 상품 홍보형

- `core_subject`
- `target_audience`
- `viewer_problem`
- `main_benefit`
- `proof_source`
- `cta_goal`
- `benchmark_transfer_intent`
- `production_constraints`

축과 슬롯 매핑:

- `product_fact -> core_subject`
- `hook -> viewer_problem`
- `story -> benchmark_transfer_intent`
- `message -> main_benefit`
- `reaction -> target_audience`
- `cta -> cta_goal`
- `proof -> proof_source`

## 질문 생성 원칙

- 레퍼런스 구조 축과 상품홍보 canonical 슬롯을 매핑해 빈 슬롯만 남긴다.
- 상품 식별이 약하면 `product_fact/core_subject` form을 우선한다.
- 그 외에는 hook, story, message, reaction, CTA, proof 중 부족한 축을 우선한다.
- `questionAxis`, `referenceInsight`, `referenceApplication`을 질문 카드에 보존한다.
- 기본 5장, 필요 시 최대 6장까지 확장한다.

## pt.2 인터뷰 모드

- `lead`
  - 아이디어가 거의 없고 AI 제안 주도가 필요
- `refine`
  - 아이디어는 있으나 구조화가 덜 됨
- `validate`
  - 이미 구체적이라 검증과 수렴이 필요

## 상세 참조

구체 질문 문구, 선택지 초안, 질문 이유, pt.2 보강 포인트는 backend 저장소의 아래 문서를 표준 원본으로 본다.

- [planning-pt1-question-inventory.md](/Users/sehyeon/bukae/bukae-backend/docs/product/planning-pt1-question-inventory.md)
