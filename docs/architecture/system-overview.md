# System Overview

`bukae-ai`는 일반 레퍼런스 영상의 Gemini direct 분석과 두 완료 요약의 reference ideation을 실행한다. backend가 admission, workflow, persistence, projection과 사용자 API를 소유한다.

## 운영 토폴로지

- AI `ReferenceIntelligenceAiWorker`는 `reference-intelligence-analysis` queue를 소비한다.
- 등록 활동: `fetchReferenceMetadata`, `analyzeIndividualReference`, `analyzeReferenceIdeation`.
- reconnect supervisor, activity concurrency/poll limits, metrics와 source auth health를 유지한다.
- source/storage와 engine `finally` cleanup 및 namespace reaper를 유지한다.

## 폐기 경계

`ProjectWorkflow`, template/planning/generation 활동과 orchestration entrypoint는 제거했다. 기존 job 실패를 허용하며 replay/대기 호환은 요구하지 않는다. 과거 DB/result와 Common 읽기 변환은 보존한다. 미사용 planning/generation leaf·프롬프트·설정·전용 테스트와 project serializer/ack helper는 제거했다.

현재 실행 계약: `temporal-workflow-spec.md`, `workflow-lifecycle.md`, `../generated/workflow-signals.md`.
