# BUKAE AI Development Completion Report

## 상태

현재 문서의 기준에서 필수 구현 항목은 모두 반영했다.  
`bukae-ai`는 이제 다음 구조로 동작한다.

- Stateless workflow + Spring snapshot resume
- Full analyzer / delta planner 분리
- Decision cards 기반 질문 흐름
- One-question interview policy
- Ambiguous answer confirmation flow
- Claim safety checker + 2차 세분화
- Product collector
  - `product_info_text`, `client_request`
  - `productInfoUrl` 메타/본문 수집
  - JSON-LD / 가격 / 스펙 / 리뷰 신호 추출
- Brief reviewer
- Shot strategist
- Generator + strengthened output reviewer
- Product facts -> shot strategy / generator / reviewer 연결
- Session memory / long-term memory / brand persona 기본 구조
- Conservative person identity hint
- Eval inventory scaffold

## 구현 결과

### Phase A. 대화 품질

상태: 완료

반영 내용:
- 질문 문구를 짧고 자연스럽게 정리
- `정보가 부족해요` 같은 직역투 축소
- 규칙 파서 + LLM fallback answer interpreter 정비
- `할인/혜택/핵심 USP/문제/근거/CTA` 구분 강화
- 짧고 모호한 답변은 confirmation step으로 한번 더 확인

주요 파일:
- `src/agent/nodes/interviewer_node.py`
- `src/agent/interview_slots.py`
- `src/agent/prompts/answer_interpreter_prompt.yaml`
- `src/agent/workflow.py`

### Phase B. Product collector

상태: 완료

반영 내용:
- 로컬 텍스트 기반 fact 추출
- `productInfoUrl` 페이지 수집
- title / og:title / description / visible text 수집
- JSON-LD Product / Offer / AggregateRating 파싱
- 가격 / 혜택 / 스펙 / 리뷰 신호 추출
- `product_facts`를 `filled_slots`, brief review, shot strategy, generator까지 연결

주요 파일:
- `src/agent/nodes/product_collector_node.py`
- `src/agent/workflow.py`
- `src/agent/nodes/brief_reviewer_node.py`
- `src/agent/nodes/shot_strategist_node.py`
- `src/agent/nodes/generator_node.py`

### Phase C. Reference-aware planning

상태: 완료

반영 내용:
- benchmark DNA를 `hook / pacing / proof_style / cta_style / risk_level` 중심으로 구조화
- brief review와 shot strategy에서 benchmark 문법을 직접 사용
- reference risk가 높을 때 보수적 purpose 질문 사용
- 도메인별 질문 전략 분기 강화

주요 파일:
- `src/agent/nodes/analyzer_node.py`
- `src/agent/nodes/interviewer_node.py`
- `src/agent/nodes/shot_strategist_node.py`
- `src/agent/nodes/brief_reviewer_node.py`

### Phase D. 신뢰성

상태: 완료

반영 내용:
- claim safety report를 `claim_type / risk_level / reviewer_instruction`까지 확장
- `impossible_function / exaggerated_marketing` 분기
- blocked / clarify claim이 generator와 reviewer까지 관통
- person identity hint 보수적 구현
  - OCR / gemini summary / transcript / user text 기반 힌트 추출
  - `status=none|medium|high`
  - `candidate_name`, `role`, `confidence`, `evidence`, `safe_phrase`
  - 이름 단정 대신 safe phrasing만 허용

주요 파일:
- `src/agent/nodes/claim_safety_node.py`
- `src/agent/nodes/person_identity_hint_node.py`
- `src/agent/workflow.py`
- `src/agent/prompts/generator_prompt.yaml`
- `src/agent/prompts/output_reviewer_prompt.yaml`
- `src/agent/prompts/shot_strategist_prompt.yaml`
- `src/agent/prompts/brief_reviewer_prompt.yaml`

### Phase E. 운영 검증 준비

상태: 준비 완료

반영 내용:
- live smoke 시나리오 정리
- acceptance 기준 고정
- eval inventory scaffold 유지

실행 체크리스트:
- 상품홍보: URL 있음
- 상품홍보: URL 없음
- 과장 claim 포함
- 브이로그형
- 정보형
- 공인/유명인 등장 benchmark

기록 항목:
- 질문 수
- 반복 질문 여부
- brief review 품질
- 최종 guide/script 품질
- reviewer reject 여부

acceptance 기준:
- 인터뷰는 보통 3~6턴 안에 수렴
- 같은 질문 반복률 최소화
- benchmark 문법이 결과물에 드러남
- product facts가 결과물에 반영됨
- claim safety와 reviewer가 잘 작동함

## 핵심 설계 결과

### 1. Question policy

- 한 번에 한 질문만 진행
- 왜 묻는지 짧게 설명
- 애매하면 확인 질문
- 이미 받은 사실은 다시 묻지 않음

### 2. Product-first planning

상품홍보는 아래 순서로 수렴한다.

1. 상품 정체성
2. 핵심 장점
3. 해결 문제
4. 신뢰 근거
5. CTA
6. 일반 촬영 설정
7. brief review
8. shot strategy
9. generator / reviewer

### 3. Safety policy

- 과장 claim은 바로 사실처럼 쓰지 않음
- 검증 안 된 표현은 clarify 또는 blocked 처리
- 공인/유명인 추정은 safe phrase만 허용
- 결과물 reviewer가 위험 표현을 다시 걸러냄

## 회귀 검증

로컬 회귀 기준 최종 확인:

```bash
./venv/bin/python -m unittest \
  tests.test_product_collector_node \
  tests.test_claim_safety_node \
  tests.test_person_identity_hint_node \
  tests.test_interview_slots \
  tests.test_interviewer_node \
  tests.test_analyzer_node \
  tests.test_brief_reviewer_node \
  tests.test_shot_strategist_node \
  tests.test_generator_node \
  tests.test_workflow
```

결과:
- `Ran 84 tests`
- `OK`

## 남은 선택 과제

필수 구현 항목은 끝났다.  
이후는 고도화 옵션이다.

- 특정 쇼핑몰별 parser를 더 세밀하게 추가
- 실제 운영 환경 live smoke 기록 자동화
- domain-specific persona preset 확장
- eval suite를 자동 점수화 스크립트로 확장
