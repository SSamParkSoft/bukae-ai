# Runtime Orchestration Decisions

Owner: `bukae-ai`
Status: canonical decision note

## 목적

이 문서는 `bukae-ai`에서 Temporal과 Ray를 쓰는 이유와 MVP에서의 필수 여부를 고정한다.

결론:

- Temporal은 제품 workflow 안정성을 위한 필수 orchestration layer다.
- Ray는 GPU 분석 고도화와 병렬화를 위한 optional accelerator다.
- MVP 경로는 Ray가 없어도 `benchmark -> intake -> PT1 -> PT2 -> generation`이 끝까지 돌아가야 한다.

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

## Ray를 쓰는 이유

Ray는 멀티모달 benchmark 분석에서 무거운 GPU 작업을 병렬화하기 위해 사용한다.

Ray가 맡는 책임:

- YOLO/Object lane
- OCR lane
- STT/VAD lane
- CLIP/SigLIP embedding lane
- Local VLM experimental lane
- GPU actor pool warmup
- GPU lane routing metadata 수집
- 일부 lane 실패 시 degraded mode 유지
- shared GPU 서버에서 analysis GPU와 encoding reserve GPU를 분리하는 실행 기반 제공

Ray가 의미 있는 조건:

- GPU가 여러 장 있다.
- 로컬 vision/audio/embedding 모델을 적극 사용한다.
- benchmark 분석 latency를 줄여야 한다.
- 분석 작업과 backend 인코딩 작업이 같은 GPU 서버에서 공존한다.
- lane별 actor 상태, GPU 배정, reserve 침범 여부를 운영자가 관찰해야 한다.

Ray가 꼭 필요하지 않은 조건:

- MVP 기능 검증이 목적이다.
- Gemini/API 중심 분석으로 충분하다.
- GPU가 없거나 단일 GPU 환경이다.
- PT1/PT2/generation 플로우 안정성이 더 중요한 단계다.

MVP 결정:

- Ray는 유지하지만 critical path 필수 조건으로 두지 않는다.
- Ray actor pool이 비활성화되거나 degraded 되어도 기본 분석/기획/generation 경로는 동작해야 한다.
- Ray 관련 고도화는 실 GPU 서버 품질/성능 검증 단계에서 우선순위를 올린다.

## 책임 분리

| 기술 | 제품상 역할 | MVP 필수 여부 |
| --- | --- | --- |
| Temporal | project lifecycle orchestration | 필수 |
| Ray | GPU 분석 병렬화 / actor scheduling | 선택 |
| Spring API | user-facing API, auth, projection, persistence | 필수 |
| bukae-ai worker | analysis, PT1/PT2 planning, generation activity 실행 | 필수 |

## 운영 원칙

- Temporal 장애는 project lifecycle 장애로 본다.
- Ray 장애는 가능한 한 benchmark analysis degraded mode로 처리한다.
- Ray가 실패해도 PT1 질문 생성, PT2 planning, generation은 계속 가능해야 한다.
- shared GPU 서버에서는 `ANALYSIS_GPU_RESERVE_COUNT`와 backend worker `GPU_ALLOWED_IDS`를 함께 맞춘다.
- Ray를 제품 필수 전제로 문서화하거나 UI 요구사항으로 올리지 않는다.

## 관련 문서

- `architecture/temporal-workflow-spec.md`
- `architecture/workflow-lifecycle.md`
- `architecture/gpu-video-analysis-advancement-plan.md`
- `architecture/shared-gpu-operations.md`
- `operations/gpu-server-deployment.md`
