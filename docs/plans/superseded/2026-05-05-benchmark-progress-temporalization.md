# Benchmark Progress Temporalization Plan

Status: superseded by `docs/plans/active/2026-05-12-runtime-hardening-backlog.md`
Reason active: current production path still uses the short-term HTTP progress DB sink; the Temporal-only progress persistence target remains future work.

## 배경

현재 benchmark 분석 진행률은 아래 경로로 프론트 polling API에 반영된다.

```text
AI worker
  -> HTTP POST Spring internal progress API
  -> benchmark_submissions.progress_detail 저장
  -> GET /api/v1/projects/{projectId}/benchmark-analysis
  -> analysisProgress 반환
```

이 방식은 베타 대응용으로는 빠르지만 장기 운영 구조로는 부적합하다.

- Temporal workflow는 이미 benchmark lifecycle의 source of truth다.
- 분석 activity stage progress는 Temporal heartbeat와 runtime log에 존재한다.
- 하지만 프론트 polling DB snapshot은 별도 HTTP sink가 켜져야만 갱신된다.
- GPU 서버와 API 서버 사이에 HTTP 터널이 추가로 필요하다.
- progress 저장 실패가 분석 성공/실패 판정과 분리되어 있어 운영 추적이 흩어진다.

따라서 현재 HTTP progress DB sink는 단기 운영 장치로 유지하되, 장기적으로는 Temporal 경로로 progress persistence를 일원화해야 한다.

## 현재 단기 운영 경로

### Backend

Spring internal endpoint:

```text
POST /api/internal/project-runtime/projects/{projectId}/benchmark-submissions/{benchmarkSubmissionId}/progress
```

필수 env:

```env
APP_INTERNAL_WORKER_PROGRESS_TOKEN=<shared-progress-token>
```

### AI worker

필수 env:

```env
BENCHMARK_PROGRESS_DB_SINK_ENABLED=true
BUKAE_API_INTERNAL_BASE_URL=http://127.0.0.1:<api-http-tunnel-port>
BUKAE_API_INTERNAL_TOKEN=<shared-progress-token>
BENCHMARK_PROGRESS_DB_SINK_TIMEOUT_SECONDS=2.0
```

GPU 서버와 API EC2가 터널 기반으로 통신하는 현재 운영 형태에서는 Temporal 터널만으로는 충분하지 않다. Temporal `7233` 터널은 workflow/activity RPC 경로이고, progress DB sink는 Spring HTTP endpoint 호출이므로 별도 HTTP 터널이 필요하다.

예:

```bash
ssh -fN \
  -i /home/bukae/bukae-API.pem \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 8080:127.0.0.1:8080 \
  ubuntu@<api-ec2-host>
```

## 왜 나중에 바꿔야 하는가

HTTP sink 방식은 progress만 별도 side channel로 빠진다. 이 구조는 아래 문제가 있다.

- workflow state, activity heartbeat, DB progress snapshot의 source가 분리된다.
- 터널 하나가 빠지면 분석은 완료되지만 프론트 progress는 `queued 0%`로 멈춘다.
- progress update retry, ordering, idempotency가 workflow history 밖에 있다.
- API internal token, HTTP tunnel, worker env가 모두 맞아야 해서 운영 장애점이 늘어난다.
- 분석 activity가 실패하지 않아도 progress 저장만 조용히 실패할 수 있다.

장기적으로 progress update도 Temporal workflow의 durable event 흐름 안으로 넣어야 한다.

## 목표 구조

권장 목표는 AI worker가 HTTP로 Spring을 직접 호출하지 않고, Temporal workflow를 통해 progress persistence를 요청하는 구조다.

```text
AI worker benchmark activity
  -> progress event emit
  -> ProjectWorkflow
  -> updateBenchmarkProgress persistence activity
  -> Spring persistence worker
  -> benchmark_submissions.progress_detail 저장
  -> GET /benchmark-analysis
```

이 구조의 목표는 다음과 같다.

- 프론트 polling source는 계속 DB snapshot으로 유지한다.
- DB snapshot 갱신은 Temporal persistence activity가 담당한다.
- progress event는 workflow history 또는 workflow-controlled command로 추적 가능해야 한다.
- HTTP progress tunnel과 worker direct Spring token 의존을 제거한다.

## 구현 옵션

### Option A. Workflow Signal 기반

AI worker가 benchmark activity 중 `ProjectWorkflow`에 progress signal을 보낸다.

```text
AI worker -> Temporal signalBenchmarkProgress -> ProjectWorkflow -> updateBenchmarkProgress activity
```

장점:

- HTTP tunnel 제거 가능
- progress ordering을 workflow에서 다룰 수 있음
- retry/idempotency 정책을 workflow에 둘 수 있음

주의점:

- activity가 자기 workflow id를 안정적으로 알아야 한다.
- signal 폭주를 막기 위해 stage completion 단위로 제한해야 한다.
- stale progress 역전 방지를 위해 `stageIndex`, `percent`, `updatedAt` 기준 idempotency가 필요하다.

### Option B. Activity Completion Chunking

benchmark 분석 activity를 여러 activity로 분리하고, 각 activity 완료 후 workflow가 progress persistence activity를 호출한다.

장점:

- Temporal 모델에 가장 명확하게 맞는다.
- 각 stage가 retry/failure boundary가 된다.

주의점:

- 현재 benchmark runtime의 큰 단일 activity 구조를 더 크게 바꿔야 한다.
- payload 전달과 stage별 temp artifact 관리 설계가 필요하다.
- 단기 베타 일정에는 부담이 크다.

### Option C. Query 전용 Temporal Progress

프론트가 Spring을 통해 workflow query로 progress를 읽는다.

장점:

- DB write 빈도를 줄일 수 있다.

주의점:

- 현재 프론트 polling API는 DB 기반이다.
- workflow query를 Spring API에 연결해야 한다.
- 완료 후 조회, 실패 복구, 장기 보관에는 여전히 DB snapshot이 필요하다.

## 권장 순서

1. 단기 베타
   - 현재 HTTP DB sink 유지
   - API HTTP tunnel 운영 스크립트에 명시
   - `APP_INTERNAL_WORKER_PROGRESS_TOKEN`, `BUKAE_API_INTERNAL_TOKEN` 일치 확인
   - progress sink 실패 로그를 배포 점검 항목에 포함

2. 중기 개선
   - `signalBenchmarkProgress` contract 추가
   - `ProjectWorkflow`에 progress queue/idempotency guard 추가
   - `updateBenchmarkProgress` persistence activity 재사용
   - HTTP sink와 Temporal signal sink를 feature flag로 병행

3. 장기 전환
   - HTTP sink 제거
   - worker direct Spring token 제거
   - progress persistence는 Temporal workflow 경로만 사용
   - stage history가 필요하면 `benchmark_analysis_progress` 테이블 추가 검토

## 수용 기준

- AI worker `.env`에서 `BUKAE_API_INTERNAL_BASE_URL` 없이도 progress가 갱신된다.
- GPU 서버에서 API HTTP tunnel 없이 benchmark progress polling이 변한다.
- `analysisProgress.stageIndex`와 `percent`가 stage completion마다 단조 증가한다.
- progress 저장 실패는 workflow failure category와 함께 추적된다.
- 프론트 API shape는 유지된다.

```json
{
  "analysisProgress": {
    "stage": "frame_bank",
    "percent": 38,
    "stageIndex": 5,
    "stageTotal": 16,
    "stageLabel": "영상의 핵심 프레임 뱅크를 생성하고 있습니다."
  }
}
```

## 관련 파일

- `src/platform/benchmark/benchmark_runtime.py`
- `src/platform/activities/benchmark_activities.py`
- `src/platform/workflows/project_workflow.py`
- `src/platform/contracts.py`
- Backend: `ProjectTemporalActivities.updateBenchmarkProgress`
- Backend: `ProjectRuntimeInternalService.updateBenchmarkProgress`
