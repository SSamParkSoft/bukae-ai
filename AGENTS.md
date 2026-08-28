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

- AI↔Backend Common internal contract fixture를 변경하기 전에는 `/Users/phw/bukae-ai/tests/fixtures/reference-analysis-common-insights-20260828/`의 version, closed schema, complete fixtures, `SHA256SUMS`, final-LF `BUNDLE_DIGEST`를 cache에서 검증한다. 불일치 시 fail-stop하고 parse/normalize/fallback/repair 없이 Backend Peer와 bundle을 재동기화한 뒤에만 AI parser·serializer 변경을 진행한다.

- workflow 의미를 바꾸는 작업은 `docs/architecture/workflow-lifecycle.md`를 함께 갱신한다.
- `src/platform` 구조 기준을 바꾸면 `docs/architecture/platform-structure.md`를 함께 갱신한다.
- backend contract가 바뀌면 `docs/architecture/ai-backend-contracts.md`와 `docs/generated/workflow-signals.md`를 함께 갱신한다.
- planning / generation 품질 기준 변경은 `docs/quality/*.md`와 테스트를 같이 수정한다.
- failure source / category 변경은 `docs/product/failure-surfaces.md`와 테스트를 같이 수정한다.
- 하네스 시나리오가 바뀌면 `docs/generated/runtime-scenarios.yaml`을 함께 갱신한다.
- 사용자에게 노출되는 분석/기획/생성 품질 산출물은 저품질 fallback으로 성공 처리하지 않는다. LLM 해석, 구조화, 검증이 실패하면 대체 문장으로 포장하지 말고 실패 상태를 반환해 사용자가 재시도할 수 있게 한다.
- 특히 CTA 분석, 영상 구조 요약, 바이럴 포인트, PT1/PT2 질문, 최종 기획안, 촬영가이드는 규칙 기반 fallback으로 “그럴듯한 결과”를 만들지 않는다. 명시적 실패가 저품질 성공보다 우선이다.
- 사용자 입력, 분석문, 카테고리, 슬롯, CTA, 반응, 충분성, 생성 품질처럼 의미 판단이 필요한 영역은 반드시 LLM이 판단한다. Python 코드는 JSON 구조, 필수 필드, 타입, enum, 숫자 정합성, persistence contract만 검증한다.
- 키워드/정규식/문구 목록으로 “이 답변은 얼굴 노출이다”, “이 문장은 일반론이다”, “이 피드백은 CTA 수정이다”처럼 의미를 추론하지 않는다. 필요한 경우 LLM prompt/schema/evaluator를 추가한다.
- 재시도 정책은 제품/운영 요구가 명시된 경우에만 별도 설계한다. 현재 품질 산출 경로에서는 암묵적 재시도나 fallback을 추가하지 않는다.
- 레퍼런스 템플릿 경로는 AI가 확정한 원본 scene ID, 경계, 전체 길이를 Step3/Step4까지 보존한다. 고정 16개/60초 절단이나 의미를 보지 않는 중간 지점 분할을 추가하지 않는다.
- GPU 서버 반영이 필요한 `bukae-ai` 변경은 로컬에서 commit/push 한 뒤 GPU 서버에서 `git pull`로 동기화하는 것을 기본 운영 규칙으로 한다. 사용자가 별도로 금지하지 않았다면 Codex가 로컬 push와 `ssh bukae-gpu 'cd /home/bukae/bukae-ai && git pull'`까지 책임지고 진행한다.
- GPU 서버 파일을 직접 덮어쓰는 방식은 예외다. `.env`, cookie 파일, 로그, temp 산출물처럼 서버 로컬 런타임 상태가 섞일 수 있으므로, 명시 요청이 없으면 git 기반 동기화만 사용한다.
- `bukae_client` 프론트 코드는 담당자 승인 없이는 수정하지 않는다. AI/Temporal/Spring 계약 문제라도 프론트 수정이 필요하면 수정 목록과 필요한 DTO/mapper 요구사항만 문서화하고, 실제 코드는 프론트 담당자에게 넘긴다.

## 최소 검증

- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine`
