# 2026-04-16 Observability / QA / Category Rollout

Status: completed
Completed at: 2026-04-21

## 완료 요약

- benchmark/planning/generation 공통 `latency_trace` surface와 planning/generation QA card surface가 구현됐다.
- backend category 계약은 canonical 이름과 legacy alias 수용 방향으로 1차 정리됐다.
- 남은 category canonicalization 전면 확장은 `2026-04-21-category-dto-canonicalization-followup.md`로 분리한다.

## 목표

- planning / generation / benchmark 결과를 동일한 latency 기준으로 관측 가능하게 만든다.
- `agent-test`에서 planning / generation QA payload를 요약 문자열이 아니라 실제 점검 항목으로 확인할 수 있게 한다.
- reference selection 모델과 category 계약 사이의 드리프트를 줄이고, 다음 확장 작업 기준선을 만든다.

## 작업 묶음

### Wave 1. Latency Observability 표준화

- `evaluationTrace`와 `surface`에 공통 `latency_trace`를 붙인다.
- activity 로그의 `duration_ms`와 런타임 결과 payload가 같은 이름 체계를 쓰도록 맞춘다.
- benchmark / planning / generation 모두 `stage`, `total_latency_ms`, `observed_at`, `segments` 구조를 공유한다.

### Wave 2. Agent-Test QA Payload 마감

- planning QA는 `selection_profile`, `quality_gate`, `winning_angle`, `evaluation_summary`, `latency_trace`를 카드형으로 노출한다.
- generation QA는 `quality_gate`, `scorecard_preview`, `variant_overview`, `revision_focus`, `output_audit`, `latency_trace`를 카드형으로 노출한다.
- 단순 object shape 요약은 보조 정보로만 남기고, 핵심 판단 항목은 명시적으로 렌더링한다.

### Wave 3. Reference Selection / Category 확장

- AI canonical category와 backend enum alias 간 차이를 문서화한다.
- backend category enum을 canonical 이름과 alias 수용 방향으로 정리한다.
- reference selection 결과가 category 확장 이후에도 유지될 수 있도록 acceptance test를 보강한다.

## Acceptance

- planning / generation 결과 payload에 공통 latency surface가 존재한다.
- `agent-test` 품질 패널에서 planning / generation QA 핵심 필드를 바로 읽을 수 있다.
- category canonical 이름과 alias 정책이 코드와 문서에 함께 반영된다.
- regression test 또는 build/parse 검증이 각 변경 묶음마다 따라간다.

## 진행 로그

- [x] 기존 observability / runtime surface / category profile 구조 확인
- [x] Wave 1 구현
- [x] Wave 1 검증
- [x] Wave 2 구현
- [x] Wave 2 검증
- [x] Wave 3 1차 구현
- [x] Wave 3 1차 검증

## 이번 턴 반영 내용

- AI runtime activity 완료 시점 기준으로 `latency_trace`를 benchmark / planning / generation 결과에 공통 부착.
- planning payload는 `planning_artifacts.planning_surface`, `planning_artifacts.evaluation_trace`, `planning_artifacts.latency_trace`까지 같이 저장되도록 정리.
- generation payload는 `guide_content.qa_surface`, `guide_content.evaluation_trace`, `guide_content.latency_trace`까지 같이 저장되도록 정리.
- planning / generation API 응답도 `planningSurface` / `qaSurface` / `evaluationTrace` / `latencyTrace` top-level 필드로 바로 읽을 수 있게 승격.
- `agent-test` 품질 패널을 object shape 문자열 요약에서 QA 카드 기반 뷰로 확장.
- backend category 계약은 canonical 이름(`INFORMATION_TUTORIAL`, `DAILY_VLOG`, `EVENT_PROMOTION`) 기준으로 응답 / signal / normalized payload를 정리하고 legacy alias 입력은 계속 허용.

## 남은 후속

- category canonicalization을 다른 응답 DTO와 fixture까지 전면 확장
- latency 세그먼트를 activity 단일 구간에서 세부 stage 구간으로 세분화
