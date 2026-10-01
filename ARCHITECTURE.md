# Architecture

`bukae-ai`는 일반 레퍼런스 분석과 reference ideation 전용 Temporal activity worker다.

## 런타임 경로

1. backend가 `reference-intelligence-analysis` queue에 metadata/분석/ideation 활동을 예약한다.
2. `src/platform/temporal_worker.py`는 `ReferenceIntelligenceAiWorker` 하나만 실행한다.
3. AI는 `fetchReferenceMetadata`, `analyzeIndividualReference`, `analyzeReferenceIdeation`을 실행한다.
4. backend가 결과 persistence, DB, projection, API 응답과 plan access/attempt fencing을 소유한다.

## 폐기 경계

`ProjectWorkflow`, template/planning/generation activity와 runtime entrypoint는 제거했다. 기존 job 실패를 허용하며 대기/replay 호환 worker는 제공하지 않는다. 과거 DB 데이터와 결과 읽기 계약은 삭제하지 않는다.

일반분석의 benchmark engine/source, storage, reference ideation, 공유 SDK는 유지한다. source 임시 파일은 engine `finally`와 namespace reaper에서 정리한다. planning/generation 미사용 leaf·프롬프트·설정·전용 테스트와 project serializer/ack helper도 제거했다. 과거 Common/result closed validator는 보존한다. 미사용 prompt DTO/텍스트 변환과 cleanup receipt helper는 제거했다.

## 문서 맵

- `docs/index.md`
- `docs/architecture/system-overview.md`
- `docs/architecture/ai-backend-contracts.md`
- `docs/architecture/workflow-lifecycle.md`
- `docs/architecture/temporal-workflow-spec.md`
- `docs/architecture/platform-structure.md`
