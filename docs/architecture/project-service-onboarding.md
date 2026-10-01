# BUKAE AI 서비스 온보딩

기준: 2026-09-30 로컬 소스. 운영 반영 상태는 별도 확인한다.

## 현재 경계

일반분석과 reference ideation만 `reference-intelligence-analysis` queue의 전용 activity로 실행한다. `ProjectWorkflow`, template/planning/generation activity와 runtime entrypoint는 제거했다. 기존 project job 실패를 허용하며 replay/대기 호환을 제공하지 않는다. 과거 데이터는 삭제하지 않는다.

## 먼저 볼 파일

- `src/platform/temporal_worker.py` — 단일 reference worker와 reconnect supervisor
- `src/platform/activities/reference_intelligence_activities.py` — metadata와 일반분석
- `src/platform/reference_ideation` — 두 요약에서 네 기획 생성
- `src/platform/benchmark` — 일반분석 engine/source/thumbnail
- `src/platform/reference_intelligence/reference_source_reaper.py` — namespace-only 임시 파일 정리

## 검증

provider를 mock한 unittest와 fresh-process worker import 검증으로 유지 activity 등록과 retired 실행 모듈 미로딩을 확인한다. planning/generation leaf·프롬프트·설정·전용 테스트와 project serializer/ack helper도 제거했다. 과거 Common 읽기 변환과 현재 SDK는 보존한다.

- [Platform Structure](platform-structure.md)
- [Workflow Lifecycle](workflow-lifecycle.md)
- [Temporal Worker Spec](temporal-workflow-spec.md)
- [AI Backend Contracts](ai-backend-contracts.md)
