# BUKAE Project 서비스 온보딩

기준: 2026-09-08 로컬 소스. 운영 배포 상태는 별도 확인한다.

## 현재 경계

일반분석과 reference ideation은 reference-intelligence-analysis queue의 전용 activity로 실행한다. ProjectWorkflow는 reference-template 준비/입력/finalize와 generic generation을 유지한다.

옛 프로젝트 benchmark→PT1→PT2→brief 승인/수정 실행은 제거됐다. benchmark라는 폴더명은 일반분석의 공유 runtime 때문에 남는다. planning 폴더도 template finalize가 재사용하는 planner/readiness 때문에 유지한다.

## 먼저 볼 파일

- src/platform/temporal_worker.py — 두 worker의 등록과 실행
- src/platform/activities/reference_intelligence_activities.py — 일반분석
- src/platform/reference_ideation — 두 요약에서 네 기획 생성
- src/platform/activities/planning_activities.py — template compatibility 경계
- src/platform/activities/generation_activities.py — preparation/generation
- src/platform/workflows/project_workflow.py — signal guard, dispatch, failure persistence

## 검증과 변경

로컬에서는 mocked unittest를 사용한다. fixture benchmark 및 PT1/PT2 smoke는 제거됐다. 기존 generation/template 계약과 과거 데이터 읽기를 보존한다. 기존 Temporal history에 영향이 있는 배포는 cutover/replay 조건을 별도로 확인한다.

## 문서

- [Platform Structure](platform-structure.md)
- [Workflow Lifecycle](workflow-lifecycle.md)
- [Temporal Workflow Spec](temporal-workflow-spec.md)
- [AI Backend Contracts](ai-backend-contracts.md)
- [Agent Test Runtime](agent-test-runtime.md)
