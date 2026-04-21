# Category DTO Canonicalization Follow-up

Status: completed
Started at: 2026-04-21

## 목적

`PRODUCT_PROMOTION` MVP 기능 흐름은 유지하면서 category canonical 이름과 legacy alias 처리 범위를 남은 DTO, fixture, generated docs까지 확장한다.

## 배경

`2026-04-16-observability-qa-category-rollout.md`에서 backend enum과 AI category profile의 1차 canonicalization은 완료했다. 다만 일부 응답 DTO, fixture, generated 문서에는 legacy alias나 과거 category 표현이 남을 수 있으므로 후속 sweep이 필요하다.

## 범위

- backend public response DTO의 category 표기 확인
- AI runtime payload와 generated docs의 category 표기 확인
- harness fixture와 smoke scenario의 category alias 사용 여부 확인
- legacy alias 입력은 계속 허용하되, 출력은 canonical 이름으로 정렬

## 완료 기준

- 신규 API/AI response surface는 canonical category 이름을 우선 노출한다.
- legacy alias는 입력 호환 계층에서만 유지된다.
- generated docs와 fixture가 canonical category 표기를 따른다.
- backend `check_project_contracts.py`와 AI `check_runtime_contracts.py`가 통과한다.
