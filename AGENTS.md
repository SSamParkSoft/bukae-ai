# AGENTS

이 파일은 `bukae-ai`에서 에이전트가 작업을 시작할 때 읽는 짧은 맵이다.

## 저장소 역할

- `src/platform/temporal_worker.py`: Temporal worker 진입점
- `src/platform/workflows/project_workflow.py`: `ProjectWorkflow` 상태 전이와 signal 처리
- `src/platform/benchmark/benchmark_runtime.py`: benchmark 다운로드/분석 runtime
- `src/platform/planning/pt1_question_engine.py`: PT1 fast 질문 생성 runtime
- `src/platform/planning/planning_llm_engine.py`: PT2/planning LLM runtime
- `src/platform/runtime_logic.py`: Temporal activity용 planning/generation orchestration entrypoint
- `src/platform/generation/generation_runtime.py`: generation runtime
- `src/domain/category_profiles.py`: agent / pipeline / platform이 공유하는 카테고리, 슬롯, 라벨 도메인 규칙

## 먼저 읽을 문서

- `ARCHITECTURE.md`
- `docs/index.md`
- `docs/architecture/project-service-onboarding.md`
- `docs/architecture/temporal-workflow-spec.md`
- `docs/references/harness-engineering.md`
- `README.md`

## 작업 기본 규칙

- workflow 의미를 바꾸는 작업은 `docs/architecture/workflow-lifecycle.md`를 함께 갱신한다.
- `src/platform` 구조 기준을 바꾸면 `docs/architecture/platform-structure.md`를 함께 갱신한다.
- backend contract가 바뀌면 `docs/architecture/ai-backend-contracts.md`와 `docs/generated/workflow-signals.md`를 함께 갱신한다.
- planning / generation 품질 기준 변경은 `docs/quality/*.md`와 테스트를 같이 수정한다.
- failure source / category 변경은 `docs/product/failure-surfaces.md`와 테스트를 같이 수정한다.
- 하네스 시나리오가 바뀌면 `docs/generated/runtime-scenarios.yaml`을 함께 갱신한다.

## 최소 검증

- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_downloader tests.test_planning_llm_engine`
