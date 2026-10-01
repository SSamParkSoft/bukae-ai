# Temporal Worker 명세

기준: 2026-09-30 로컬 소스. 운영 반영 상태는 별도 확인한다.

## 현재 실행 계약

Python worker는 workflow를 등록하지 않는다. `ReferenceIntelligenceAiWorker` 하나가 `reference-intelligence-analysis` queue에서 다음 활동만 처리한다.

- `fetchReferenceMetadata` — `reference-metadata.v1`
- `analyzeIndividualReference` — `reference-individual-analysis.v2`
- `analyzeReferenceIdeation` — `reference-ideation-input.v1`

Backend가 workflow/admission, persistence, DB projection과 plan access/attempt fencing을 소유한다. 현재 결과와 payload 계약은 [workflow-signals.md](../generated/workflow-signals.md)를 따른다.

## 실행과 cleanup

활동 concurrency/poll limit, thread pool, client reconnect supervisor와 observability를 유지한다. source auth health check와 namespace source reaper도 유지한다. 일반분석 source cleanup은 engine `finally`와 reaper가 담당한다.

## 폐기와 데이터 보존

`ProjectWorkflow`, project template/planning/generation 활동, runtime entrypoint와 옛 cleanup 활동을 제거했다. `project-lifecycle`과 `project-persistence`를 AI worker가 소비하지 않는다.

기존 job 실패를 허용한다. 실행 완료 대기, replay migration, compatibility worker는 요구하지 않는다. 과거 DB 행/result와 Common validator/read-only prompt 변환은 보존한다. planning/generation leaf·프롬프트·설정·전용 테스트와 project serializer/ack helper도 제거했다.
