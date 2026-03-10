# BUKAE AI Agent Advancement TODO

## Goal
- `bukae-ai`를 단순 slot-filling 워크플로에서 `reference-driven creative strategist agent`로 고도화한다.
- 목표는 `질문을 많이 하는 agent`가 아니라 `레퍼런스를 해석하고, 필요한 것만 묻고, 촬영 가능한 결과물로 수렴시키는 agent`다.
- 현재 품질 체감 점수는 `7.4/10` 수준으로 본다.
- 이번 라운드 목표는 `8.5/10` 이상이다.

## Current Architecture
- 현재 엔트리포인트는 [`src/agent/workflow.py`](./src/agent/workflow.py) 다.
- 현재 흐름은 `analyzer -> interviewer -> brief reviewer -> generator -> output review` 성격의 고정 워크플로다.
- 상태는 [`src/agent/graph_state.py`](./src/agent/graph_state.py) 의 snapshot 기반 `AgentState`로 유지한다.
- 인터뷰 질문 결정은 [`src/agent/nodes/interviewer_node.py`](./src/agent/nodes/interviewer_node.py) 와 [`src/agent/interview_slots.py`](./src/agent/interview_slots.py) 가 담당한다.
- 기획 판단과 open decision 생성은 [`src/agent/nodes/analyzer_node.py`](./src/agent/nodes/analyzer_node.py) 가 담당한다.
- 최종 산출물 생성은 [`src/agent/nodes/generator_node.py`](./src/agent/nodes/generator_node.py) 와 관련 prompt yaml이 맡는다.

## Current Pain Points
- 도메인별 상품 상세 페이지 파서는 아직 얕다.
- 브랜드별 장기 메모리는 현재 `product_info`/snapshot 기반 주입까지만 구현됐다.
- QAQC 시나리오 셋과 회귀 스캐폴드는 들어갔지만 실제 live eval은 아직 돌리지 않았다.
- acceptance 항목 일부는 구현 완료지만 운영 로그 기준 정량 검증은 남아 있다.

## Target Architecture
- `Full Planner`
  - 최초 1회 실행
  - benchmark DNA, candidate angles, decision cards, initial brief 생성
- `Delta Planner`
  - resume 시마다 전체 재분석 대신 변경된 사실만 반영
  - 다음 질문 목적과 남은 불확실성만 갱신
- `Product Collector`
  - URL이 있으면 상품명, 가격, 핵심 기능, 인증, 후기 포인트를 구조화
- `Claim Safety Checker`
  - 과장/허위/유머성 claim을 분류
  - 실제 기능인지 콘셉트인지 다시 확인
- `Interviewer Policy Agent`
  - 한 번에 한 질문만 한다
  - 왜 묻는지 먼저 말한다
  - 모르면 agent가 제안한다
- `Brief Reviewer`
  - 내부 slot id가 아니라 사용자 친화적 기획 요약을 보여준다
- `Shot Strategist`
  - 훅, 컷 구조, visual rhythm, CTA 배치를 먼저 설계
- `Script Writer`
  - shot strategy 기반으로 촬영 가이드와 대본 작성
- `Output Reviewer`
  - benchmark fit, claim safety, shootability, CTA clarity, target fit 평가

## Design Principles
- 무조건 agent autonomy를 키우지 않는다.
- deterministic shell 안에서 필요한 부분만 agentic 하게 만든다.
- 한 번에 한 질문만 한다.
- 질문은 `왜 묻는지`와 `이 답이 어디에 쓰이는지`가 드러나야 한다.
- planner는 매 턴 full rerun 하지 않는다.
- generator는 `strategy -> script` 2단계로 분리한다.
- 모델 품질은 감으로 보지 않고 eval로 본다.

## State Model Changes
- [x] `AgentState`에 `decision_cards` 추가
- [x] `decision_cards` 스키마 정의
- [x] 필드: `decision_id`
- [x] 필드: `goal`
- [x] 필드: `why_needed`
- [x] 필드: `acceptance_criteria`
- [x] 필드: `evidence_needed`
- [x] 필드: `source`
- [x] 필드: `confidence`
- [x] 필드: `status`
- [x] `product_facts` 추가
- [x] `claim_safety_report` 추가
- [x] `planning_mode` 추가
- [x] `shot_strategy` 추가
- [x] `generation_review_score` 추가

## P0. Foundation

### P0-1. Delta Planner 분리
- [x] `workflow.py`에서 최초 실행과 resume 실행 경로를 분리한다.
- [x] 최초 실행은 `full planner`를 탄다.
- [x] resume는 `delta planner`를 탄다.
- [x] delta planner는 `filled_slots`, `slot_preferences`, `decision_cards`, `creative_brief`만 부분 갱신한다.
- [x] resume 시 `benchmark_dna`와 `reference analysis`는 재사용하고 다시 생성하지 않는다.
- [ ] acceptance: 유저 답변 후 같은 질문 반복 비율이 눈에 띄게 줄어든다.
- Files:
- [`src/agent/workflow.py`](./src/agent/workflow.py)
- [`src/agent/nodes/analyzer_node.py`](./src/agent/nodes/analyzer_node.py)
- [`src/agent/graph_state.py`](./src/agent/graph_state.py)
- 상태:
- `delta_plan_node()` 구현 완료
- `decision_cards`, `creative_brief`, `open_decisions` 재계산까지 연결 완료

### P0-2. Decision Card 도입
- [x] `required_slots/open_decisions` 중심 로직을 `decision_cards` 중심으로 바꾼다.
- [x] 질문은 slot 이름이 아니라 decision goal을 기준으로 생성한다.
- [x] 유저 답변이 어떤 decision을 닫았는지 추적한다.
- [x] acceptance: brief review에 내부 slot 명이 드러나지 않는다.
- Files:
- [`src/agent/interview_slots.py`](./src/agent/interview_slots.py)
- [`src/agent/nodes/analyzer_node.py`](./src/agent/nodes/analyzer_node.py)
- [`src/agent/nodes/interviewer_node.py`](./src/agent/nodes/interviewer_node.py)

### P0-3. One Question Policy 완성
- [x] 인터뷰는 항상 한 번에 한 질문만 한다.
- [x] 질문 문구는 `현재 ~~ 정보가 부족해요` 식으로 시작한다.
- [x] 질문은 `왜 필요한지`를 짧게 포함한다.
- [x] 모호한 답변에는 재질문 대신 `내가 이해한 답`을 짧게 확인한다.
- [x] acceptance: multi-slot enumerated question이 더 이상 사용자에게 보이지 않는다.
- Files:
- [`src/agent/nodes/interviewer_node.py`](./src/agent/nodes/interviewer_node.py)
- [`src/agent/interview_slots.py`](./src/agent/interview_slots.py)
- 상태:
- 번호형/배치형 질문 제거 완료
- `answer_confirm` 확인 질문 추가 완료

### P0-4. Product Collector 추가
- [x] 상품 URL이 있으면 실제 상품 정보를 수집하는 collector 노드를 추가한다.
- [x] 추출 대상: 상품명, 카테고리, 가격대, 핵심 기능, 숫자 근거, 인증, 리뷰 포인트
- [x] URL이 없으면 collector는 skip 한다.
- [x] collector 결과는 `product_facts`에 저장한다.
- [ ] acceptance: URL이 있는 상품홍보 케이스에서 질문 수가 줄고 core message 품질이 올라간다.
- Files:
- [`src/agent/workflow.py`](./src/agent/workflow.py)
- [`src/agent/graph_state.py`](./src/agent/graph_state.py)
- New:
- `src/agent/nodes/product_collector_node.py`
- `src/agent/prompts/product_collector_prompt.yaml`
- 상태:
- 1차 로컬 collector 구현 완료
- 유저가 준 상품명/핵심 장점/문제/근거/CTA를 `product_facts`로 정리
- URL 기반 상품 페이지 메타/본문 수집 구현 완료
- 가격/스펙/리뷰 신호 추출 구현 완료
- 아직 남은 건 도메인별 상세 파서와 정교한 spec table 해석

### P0-5. Claim Safety Checker 추가
- [x] 비현실적 claim을 `real`, `marketing_exaggeration`, `joke_concept`, `unclear`로 분류한다.
- [x] `unclear`와 `marketing_exaggeration`은 바로 생성에 쓰지 않는다.
- [x] 필요한 경우 사용자에게 다시 확인한다.
- [x] claim safety 결과는 brief와 generator에 같이 전달한다.
- [x] acceptance: 허위 가능성이 높은 claim이 그대로 guide/script에 들어가지 않는다.
- Files:
- [`src/agent/workflow.py`](./src/agent/workflow.py)
- [`src/agent/graph_state.py`](./src/agent/graph_state.py)
- [`src/agent/nodes/analyzer_node.py`](./src/agent/nodes/analyzer_node.py)
- New:
- `src/agent/nodes/claim_safety_node.py`
- `src/agent/prompts/claim_safety_prompt.yaml`

### P0-6. Brief Review UX 정리
- [x] brief review를 `확정된 것 / 내가 제안한 것 / 아직 결정할 것` 형식으로 바꾼다.
- [x] 사용자에게 내부 slot 이름을 보여주지 않는다.
- [x] candidate angle은 1~2개만 짧게 보여준다.
- [x] acceptance: brief review가 자연스러운 기획 합의 단계처럼 보인다.
- Files:
- [`src/agent/nodes/interviewer_node.py`](./src/agent/nodes/interviewer_node.py)
- [`src/agent/interview_slots.py`](./src/agent/interview_slots.py)

## P1. Generation Quality

### P1-1. Shot Strategist 분리
- [x] generator를 바로 실행하지 않고 먼저 shot strategy를 만든다.
- [x] shot strategy에는 hook, cut rhythm, scene order, CTA placement를 명시한다.
- [ ] acceptance: final guide의 장면 구조가 더 일관되고 benchmark 적합도가 올라간다.
- Files:
- [`src/agent/workflow.py`](./src/agent/workflow.py)
- [`src/agent/graph_state.py`](./src/agent/graph_state.py)
- New:
- `src/agent/nodes/shot_strategist_node.py`
- `src/agent/prompts/shot_strategist_prompt.yaml`

### P1-2. Script Writer 분리
- [x] shot strategy를 기반으로 실제 filming guide와 script를 작성한다.
- [x] strategy와 script가 충돌하면 reviewer가 fail 한다.
- [ ] acceptance: output consistency가 올라간다.
- Files:
- [`src/agent/nodes/generator_node.py`](./src/agent/nodes/generator_node.py)
- [`src/agent/prompts/generator_prompt.yaml`](./src/agent/prompts/generator_prompt.yaml)

### P1-3. Output Reviewer 강화
- [x] 평가 항목: benchmark fit, claim safety, shootability, target fit, CTA clarity, hook strength
- [x] reviewer가 fail이면 한 번 더 correction generation을 시도한다.
- [ ] acceptance: validation 통과율보다 실제 usable output 비율이 오른다.
- Files:
- [`src/agent/nodes/generator_node.py`](./src/agent/nodes/generator_node.py)
- [`src/agent/prompts/output_reviewer_prompt.yaml`](./src/agent/prompts/output_reviewer_prompt.yaml)

## P2. Memory and Personalization

### P2-1. Session vs Long-term Memory 분리
- [x] 현재 snapshot은 session state로 유지한다.
- [x] 별도 long-term memory에는 사용자/브랜드 취향만 저장한다.
- [x] 예: 금칙어, 선호 CTA, 선호 말투, 얼굴 노출 선호, 자주 쓰는 훅 구조

### P2-2. Brand Persona Layer
- [x] 브랜드별 톤앤매너, 신뢰 표현 방식, CTA 강도를 profile로 분리한다.
- [x] 브랜드 safety rule을 generator/reviewer에 주입한다.

## QAQC / Eval Plan
- [x] 시나리오 셋 30개 구축
- [ ] 상품홍보 15개
- [ ] 브이로그 5개
- [ ] 정보/리뷰 5개
- [ ] 과장/허위 claim 5개
- [x] 평가 항목 정의
- [ ] 반복 질문률
- [ ] 인터뷰 완료까지 평균 턴 수
- [ ] 상품 식별 정보 누락률
- [ ] claim safety 적발률
- [ ] benchmark fit 점수
- [ ] filming guide shootability 점수
- [ ] final script 설득력 점수
- [ ] 모델 교체 시 회귀 eval을 반드시 수행

## Recommended Execution Order
- [x] P0-1 Delta Planner
- [x] P0-5 Claim Safety Checker
- [x] P0-4 Product Collector
- [x] P0-2 Decision Card
- [x] P0-3 One Question Policy 완성
- [x] P0-6 Brief Review UX 정리
- [x] P1-1 Shot Strategist
- [x] P1-2 Script Writer 분리
- [x] P1-3 Output Reviewer 강화

## Done Definition
- [ ] 같은 질문을 반복하는 빈도가 체감상 크게 줄어든다.
- [ ] 상품홍보는 상품명/근거/해결 문제 없이 brief review로 넘어가지 않는다.
- [x] 비현실적 claim은 그대로 생성에 반영되지 않는다.
- [x] 질문은 항상 한 번에 하나만 나간다.
- [ ] 최종 filming guide와 script가 benchmark 구조와 유저 의도를 함께 반영한다.
- [ ] QAQC 시나리오에서 회귀 없이 점수가 유지된다.

## Practical Status
- 아키텍처/워크플로 TODO는 사실상 구현 완료
- 남은 일은 운영 로그 기반 acceptance 검증과 live eval 실행
- 따라서 이 문서는 추가 설계 TODO라기보다 구현 완료 상태 메모에 가깝다
