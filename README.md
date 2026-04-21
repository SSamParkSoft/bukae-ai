# BUKAE AI

`bukae-ai`는 `ProjectWorkflow`를 중심으로 benchmark 분석, PT1 fast 질문 생성, PT2 대화형 planning, guide/script generation을 실행하는 Python AI worker 저장소다.

루트 문서는 진입점만 유지한다. 상세 아키텍처, 제품 플로우, 운영 가이드, 완료/보류 계획은 `docs/` 아래 canonical 문서를 기준으로 본다.

## 먼저 읽을 문서

1. [docs/index.md](/Users/sehyeon/bukae/bukae-ai/docs/index.md)
   - 전체 문서 맵
2. [ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/ARCHITECTURE.md)
   - 런타임 경계 요약
3. [docs/architecture/project-service-onboarding.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/project-service-onboarding.md)
   - project 플로우 온보딩
4. [docs/architecture/temporal-workflow-spec.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/temporal-workflow-spec.md)
   - workflow start / signal / activity 계약
5. [docs/architecture/ai-backend-contracts.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/ai-backend-contracts.md)
   - backend와 AI worker 사이의 계약
6. [docs/operations/gpu-server-deployment.md](/Users/sehyeon/bukae/bukae-ai/docs/operations/gpu-server-deployment.md)
   - GPU 서버 배포와 운영
7. [docs/operations/download-auth-cookies.md](/Users/sehyeon/bukae/bukae-ai/docs/operations/download-auth-cookies.md)
   - YouTube / Instagram 다운로드 인증 대응

## 디렉터리 요약

- `src/platform`
  - Temporal worker, workflow, activity, runtime orchestration
- `src/platform/benchmark`
  - benchmark 분석 runtime과 deep dive
- `src/platform/planning`
  - PT1 질문 생성, PT2 planning LLM runtime, slot readiness
- `src/platform/generation`
  - guide/script generation runtime
- `src/domain`
  - category, slot, label 같은 공유 제품 도메인 규칙
- `src/agent`
  - LLM client, planning schema, prompt support
- `src/pipeline`
  - 다운로드, OCR, vision, audio 등 분석 파이프라인
- `tests`
  - Python 회귀 테스트

## 실행

작업 디렉터리: `bukae-ai`

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Temporal worker:

```bash
./scripts/run_temporal_worker.sh
```

Python 테스트:

```bash
./venv/bin/python -m unittest discover -s tests
```

## 검증 기준

문서와 계약을 바꿨다면 아래를 우선 확인한다.

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python scripts/check_runtime_contracts.py
```

변경 범위에 따라 관련 unit test를 추가로 실행한다. GPU 없는 로컬 환경에서는 fixture 기반 테스트와 `fixture://...` benchmark를 사용한다.

