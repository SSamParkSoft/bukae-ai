# Architecture

## 개요

`bukae-ai`는 `ProjectWorkflow`를 중심으로 benchmark, planning, generation을 실행하는 Temporal Python worker 저장소다.

## 핵심 경계

- API 시작과 signal은 `bukae-backend`가 담당한다.
- 이 저장소는 AI 실행과 persistence payload 생성을 담당한다.
- projection과 사용자 응답 surface는 backend가 담당한다.

## 런타임 경로

1. backend가 `ProjectWorkflow`를 시작하거나 signal을 보낸다.
2. `src/platform/workflows/project_workflow.py`가 signal queue를 처리한다.
3. activity가 benchmark / planning / generation runtime을 호출한다.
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
