# Architecture

## 개요

`bukae-ai`는 일반분석/ideation 전용 activity worker와 template/generation을 실행하는 `ProjectWorkflow` worker를 가진다.

## 핵심 경계

- API 시작과 signal은 `bukae-backend`가 담당한다.
- 이 저장소는 AI 실행과 persistence payload 생성을 담당한다.
- projection과 사용자 응답 surface는 backend가 담당한다.

## 런타임 경로

1. backend가 `ProjectWorkflow`를 시작하거나 signal을 보낸다.
2. `src/platform/workflows/project_workflow.py`가 signal queue를 처리한다.
3. project activity는 reference-template 준비, template finalize와 generation runtime을 호출한다. 일반분석/ideation은 별도 activity queue에서 실행한다.
4. 결과는 persistence payload로 backend activity에 전달된다.
5. backend가 DB, projection, API 응답을 갱신한다.

## 문서 맵

- `docs/index.md`
- `docs/architecture/system-overview.md`
- `docs/architecture/ai-backend-contracts.md`
- `docs/architecture/workflow-lifecycle.md`
- `docs/architecture/temporal-workflow-spec.md`
- `docs/architecture/project-database-schema.md`
- `docs/architecture/planning-agent-schema.md`
- `docs/product/planning-flow.md`
- `docs/product/generation-flow.md`
- `docs/product/failure-surfaces.md`

## 2026-09-08 폐기 경계

- 프로젝트 benchmark 및 PT1/PT2 질문, 옛 brief 승인/수정 실행은 제거했다.
- 일반분석이 공유하는 benchmark runtime/engine/source와 template가 쓰는 planner/readiness는 유지한다.
- `submitIntake`/`submitPlanningMessage`는 template 호환 경계로 남는다. 옛 질문 입력을 실행하지 않는다.
- 구버전 결과 읽기와 실행은 별개다. historical Common validator/read-only prompt 변환을 보존한다.
- 배포 시 기존 Temporal history 확인이 필요하다. 로컬 검증을 운영 replay/cutover 검증으로 간주하지 않는다.
