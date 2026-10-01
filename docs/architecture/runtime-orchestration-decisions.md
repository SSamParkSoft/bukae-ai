# Runtime Orchestration Decisions

## 2026-09-30 레거시 실행 폐기

현재 AI worker는 `reference-intelligence-analysis` queue에서 `fetchReferenceMetadata`, `analyzeIndividualReference`, `analyzeReferenceIdeation`만 실행한다. `ProjectWorkflow`, template/planning/generation activity와 `project-lifecycle` 소비는 제거했다. 아래 옛 project signal/persistence 설명은 과거 데이터 계약 참고용이다.

기존 project job 실패를 허용하며 replay, 대기, 호환 worker를 제공하지 않는다. DB와 과거 결과는 삭제하지 않는다. 현재 source 획득·thumbnail·storage·shared SDK와 engine `finally` cleanup 및 namespace reaper는 유지한다. 옛 `delete_ai_owned_reference_work_file.v1` 활동도 제거했다. 미사용 planning/generation/readiness/template 구현·프롬프트·설정·전용 테스트와 project serializer/ack helper까지 제거했다. 과거 Common/result closed validator는 보존한다. 미사용 prompt DTO/텍스트 변환과 cleanup receipt helper는 제거했다.


> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

Owner: `bukae-ai`
Status: canonical decision note

## 목적

이 문서는 `bukae-ai`에서 Temporal을 제품 workflow orchestration layer로 유지하는 결정을 고정한다.

결론:

- Temporal은 제품 workflow 안정성을 위한 필수 orchestration layer다.
- benchmark 분석은 Gemini direct 경로로 고정한다.
- 현재 active runtime에는 Ray/GPU actor 기반 benchmark 분석 경로가 없다.

## Temporal을 쓰는 이유

Temporal은 긴 프로젝트 lifecycle을 안전하게 이어가기 위해 사용한다.

`ProjectWorkflow`는 아래 signal을 받아 단계별 activity를 실행한다.

- `submitBenchmark`
- `submitIntake`
- `submitPlanningMessage`
- `approveBrief`
- `requestBriefRevision`
- `requestGeneration`

Temporal이 맡는 책임:

- 긴 작업의 durable execution
- workflow step 상태 전이
- out-of-order signal 방어
- activity timeout / retry
- failure classification 연결
- Spring persistence activity와 Python AI activity 사이의 경계 제공
- 사용자가 중간에 멈췄다가 다시 이어가는 project lifecycle 유지

Temporal이 없으면 위 책임을 Spring service, queue, DB status machine에 직접 구현해야 한다. 현재 MVP에서는 제거 비용이 이득보다 크다.

MVP 결정:

- Temporal은 유지한다.
- 운영 기준에서는 Temporal runtime이 준비되어 있어야 한다.
- UI는 Temporal history를 직접 읽지 않고 backend projection/API만 읽는다.

## Benchmark 분석을 Gemini direct로 고정한 이유

이전 local quant analysis는 다운로드, Ray actor, FrameBank, YOLO, OCR, CLIP, STT/VAD, Local VLM 후보를 조합했다. 이 경로는 세밀한 정량 지표를 만들 수 있지만 운영 복잡도, 분석 시간, GPU 의존성이 컸다.

현재 결정:

- benchmark 분석은 Gemini direct video analysis로 처리한다.
- 원본 URL과 구조화 프롬프트를 Gemini에 전달하고, 프론트 DTO에 맞는 분석 payload를 생성한다.
- Ray/GPU actor pool은 active runtime에서 제거한다.
- 분석 실패는 저품질 fallback 성공으로 숨기지 않고 명시 실패시킨다.

## 책임 분리

| 기술 | 제품상 역할 | MVP 필수 여부 |
| --- | --- | --- |
| Temporal | project lifecycle orchestration | 필수 |
| Gemini direct analysis | benchmark video analysis | 필수 |
| Spring API | user-facing API, auth, projection, persistence | 필수 |
| bukae-ai worker | analysis, PT1/PT2 planning, generation activity 실행 | 필수 |

## 운영 원칙

- Temporal 장애는 project lifecycle 장애로 본다.
- Gemini direct 분석 장애는 benchmark analysis 장애로 본다.
- benchmark 분석 payload가 비거나 필수 구조가 깨지면 명시 실패 처리한다.
- GPU reserve 운영은 `bukae-ai` benchmark 분석이 아니라 backend render/encoding worker 기준으로 관리한다.

## 관련 문서

- `architecture/temporal-workflow-spec.md`
- `architecture/workflow-lifecycle.md`
- `architecture/benchmark-analysis-runtime.md`
- `operations/gpu-server-deployment.md`
