# BUKAE AI

`bukae-ai`는 현재 두 개의 서로 다른 실행 경계를 함께 포함한다.

1. `project`
   - Spring API + Temporal 기반 MVP 제작 플로우의 Python worker
   - benchmark / planning / generation activity 실행 담당

2. `studio`
   - RabbitMQ 기반 레거시 source / analysis / agent runtime
   - 현재 운영 중인 별도 bounded context

중요:

- `project`와 `studio`를 같은 문맥으로 섞어 이해하면 안 된다.
- `bukae-backend/worker`의 Celery 기반 `studio` 파이프라인은 현재 건드리면 안 되는 운영 경로다.

## 현재 문서 우선순위

현재 루트 문서는 아래 순서로 보면 된다.

1. [PLATFORM_REDESIGN_ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/PLATFORM_REDESIGN_ARCHITECTURE.md)
2. [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
3. [PROJECT_DATABASE_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_DATABASE_SCHEMA_SPEC.md)
4. [PLANNING_AGENT_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_AGENT_SCHEMA_SPEC.md)
5. [AGENT_TEST_PAGE_REDESIGN_SPEC.md](/Users/sehyeon/bukae/bukae-ai/AGENT_TEST_PAGE_REDESIGN_SPEC.md)
6. [TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md)
7. [DEVELOPMENT_WORKING_RULES.md](/Users/sehyeon/bukae/bukae-ai/DEVELOPMENT_WORKING_RULES.md)

## 디렉터리 요약

- `src/platform`
  - `Project` Temporal workflow / activity / runtime logic
- `src/pipeline`
  - benchmark 다운로드 / 분석 파이프라인
- `src/agent`
  - planning schema와 레거시 agent 자산
- `src/worker`
  - `studio` 레거시 RabbitMQ worker entrypoint
- `src/utils`
  - settings, validation, logging
- `scripts`
  - worker 실행 스크립트
- `tests`
  - Python 회귀 테스트

## 현재 기준 실행 경계

### `project` 경로

- Spring API가 Temporal workflow를 시작하고 signal을 보낸다.
- `bukae-ai`는 `ProjectWorkflow`와 AI activity를 실행한다.
- Spring persistence worker가 context fetch / persistence를 수행한다.

주요 엔트리포인트:

- `src/platform/temporal_worker.py`
- `src/platform/workflows/project_workflow.py`
- `src/platform/runtime_logic.py`

### `studio` 경로

- RabbitMQ 기반 source / analysis / agent runtime
- 현재 운영 중이지만 `project` MVP 문서 정리 범위에는 포함하지 않는다.

주요 엔트리포인트:

- `src/worker/main.py`
- `src/pipeline/sourcing_task.py`
- `src/agent/workflow.py`

## 설치

작업 디렉터리: `bukae-ai`

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 실행

### Temporal worker

```bash
./scripts/run_temporal_worker.sh
```

### Source worker

`studio` 레거시 경로:

```bash
./scripts/run_source_worker.sh
```

### Analysis worker

`studio` 레거시 경로:

```bash
./scripts/run_analysis_worker.sh
```

## 테스트

작업 디렉터리: `bukae-ai`

```bash
./venv/bin/python -m unittest discover -s tests
```

개별 테스트 예시:

```bash
./venv/bin/python -m unittest tests.test_planning_schema
./venv/bin/python -m unittest tests.test_workflow
```

## 주요 환경 변수

- `TEMPORAL_ENABLED`
- `TEMPORAL_TARGET_HOST`
- `TEMPORAL_NAMESPACE`
- `TEMPORAL_PROJECT_TASK_QUEUE`
- `TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE`
- `AMQP_URL`
- `SUPABASE_URL`
- `SUPABASE_KEY`
- `SUPABASE_BUCKET_NAME`
- `GEMINI_API_KEY`

선택:

- `INSTAGRAM_COOKIES_FILE`
- `TIKTOK_COOKIES_FILE`
- `AI_GPU_IDS`
- `AI_EXPERIMENT_GPU_IDS`

실제 필드 기준은 `src/utils/settings.py`를 본다.

## 운영 메모

- `project` 기능에는 더 이상 legacy RabbitMQ snapshot/runtime을 새 기능 기준으로 붙이지 않는다.
- `studio` 경로는 현재 운영 경계이므로 별도 명시적 요청 없이 제거하거나 구조 변경하지 않는다.
- Instagram / TikTok 다운로드 제한이 걸리면 [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)를 참고한다.
