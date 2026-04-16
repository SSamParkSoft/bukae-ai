# Shared GPU Operations

## 목적

이 문서는 `bukae-ai` 분석 워커와 `bukae-backend/worker` 인코딩 워커가 같은 GPU 서버에서 함께 돌 때, reserve GPU 정책과 점검 절차를 운영자가 바로 실행할 수 있도록 정리한 문서다.

기준일: `2026-04-15`

## 서버 역할

- `bukae-ai`
  - benchmark 분석
  - FrameBank / OCR / object detection / CLIP / optional Local VLM
  - Ray actor pool 기반 GPU 점유
- `bukae-backend/worker`
  - Celery 기반 결과 영상 생성
  - `SCENE_CONCURRENCY` 기반 scene render burst
  - NVENC 기반 최종 인코딩

공유 GPU 서버에서 가장 위험한 상황은, 분석 워커가 모든 GPU를 차지해 backend worker 인코딩이 지연되거나 timeout 나는 경우다.

## 실제 env 매핑

### `bukae-ai`

핵심 env:

- `AI_GPU_IDS`
- `AI_EXPERIMENT_GPU_IDS`
- `ANALYSIS_WORKER_MODE`
- `ANALYSIS_GPU_RESERVE_COUNT`
- `FRAMEBANK_ENABLED`
- `CLIP_MODEL_NAME`
- `CLIP_BATCH_SIZE`
- `LOCAL_VLM_ENABLED`
- `LOCAL_VLM_MODEL_NAME`

동작 규칙:

- production mode에서만 `ANALYSIS_GPU_RESERVE_COUNT`가 적용된다.
- reserve는 `AI_GPU_IDS`의 뒤쪽 GPU부터 빠진다.
- 예를 들어 `AI_GPU_IDS=0,1,2,3,4,5,6,7`, `ANALYSIS_GPU_RESERVE_COUNT=1`이면:
  - `analysis_schedulable_gpu_ids = 0,1,2,3,4,5,6`
  - `analysis_reserved_gpu_ids = 7`

### `bukae-backend/worker`

실제 코드 기준 핵심 env:

- `USE_GPU_ACCELERATION`
- `GPU_ALLOWED_IDS`
- `CUDA_VISIBLE_DEVICES`
- `WORKER_CONCURRENCY`
- `SCENE_CONCURRENCY`
- `GPU_PRESET`
- `NVENC_CQ_TARGET`

동작 규칙:

- `GPU_ALLOWED_IDS`가 있으면 해당 물리 GPU만 사용한다.
- `GPU_ALLOWED_IDS`가 비면 `CUDA_VISIBLE_DEVICES`, 그것도 비면 `GPU_DEVICE_COUNT` 기반 기본값을 사용한다.
- 실제 burst 강도는 대략 `WORKER_CONCURRENCY * SCENE_CONCURRENCY`로 본다.

## 권장 기본값

### 안정 우선 모드

`bukae-ai/.env`

```env
AI_GPU_IDS=0,1,2,3,4,5,6,7
ANALYSIS_WORKER_MODE=production
ANALYSIS_GPU_RESERVE_COUNT=1
FRAMEBANK_ENABLED=true
CLIP_MODEL_NAME=openai/clip-vit-base-patch32
CLIP_BATCH_SIZE=8
LOCAL_VLM_ENABLED=false
LOCAL_VLM_MODEL_NAME=
```

`bukae-backend/worker/.env`

```env
USE_GPU_ACCELERATION=true
GPU_ALLOWED_IDS=7
WORKER_CONCURRENCY=1
SCENE_CONCURRENCY=1
GPU_PRESET=p4
NVENC_CQ_TARGET=25
```

이 조합은 “분석 0~6 / 인코딩 7” 분리를 가장 단순하게 보장한다.

### 분석 강화 모드

분석이 중요하고 인코딩 큐가 비어 있을 때만 고려한다.

`bukae-ai/.env`

```env
LOCAL_VLM_ENABLED=true
LOCAL_VLM_MODEL_NAME=HuggingFaceTB/SmolVLM2-2.2B-Instruct
ANALYSIS_GPU_RESERVE_COUNT=1
```

이 모드에서도 backend worker reserve GPU는 유지한다. 인코딩 지연이 생기면 가장 먼저 `LOCAL_VLM_ENABLED=false`로 내린다.

## 점검 스크립트

### 1. 토폴로지 정합성 점검

```bash
cd /home/bukae/bukae-ai
./venv/bin/python scripts/check_shared_gpu_topology.py
```

이 스크립트는 기본적으로 아래 두 파일을 함께 읽는다.

- `bukae-ai/.env`
- `../bukae-backend/worker/.env`

핵심 확인 포인트:

- `analysis_schedulable_vs_backend` overlap이 비어 있어야 한다.
- `analysis_reserved_vs_backend` overlap은 reserve 설계라면 backend GPU와 겹쳐야 한다.
- `WORKER_CONCURRENCY`, `SCENE_CONCURRENCY`가 GPU 수 대비 과도하지 않아야 한다.

### 2. 실제 actor reserve 침범 점검

```bash
cd /home/bukae/bukae-ai
AI_GPU_IDS=0,1,2,3,4,5,6,7 \
ANALYSIS_WORKER_MODE=production \
ANALYSIS_GPU_RESERVE_COUNT=1 \
./venv/bin/python scripts/inspect_analysis_lane_pool.py
```

핵심 확인 포인트:

- `status.reserved_gpu_ids`가 reserve 의도와 일치하는지
- `checks.reserved_gpu_conflicts`가 빈 배열인지
- `checks.preferred_gpu_mismatches`가 과도하지 않은지

### 3. temp/cache 압박 점검

```bash
cd /home/bukae/bukae-ai
./venv/bin/python scripts/check_runtime_guardrails.py --min-free-gb 20 --max-cache-gb 10
```

## 동시 stress 자동화

실측 명령은 운영 환경마다 다르므로, 공통 스크립트는 커맨드 주입형으로 둔다.

예시:

```bash
cd /home/bukae/bukae-ai
./venv/bin/python scripts/run_shared_gpu_stress_test.py \
  --encoding-command "/home/bukae/bukae-backend/worker/venv/bin/python /home/bukae/bukae-backend/worker/scripts/run_gpu.sh" \
  --analysis-command "./venv/bin/python scripts/inspect_analysis_lane_pool.py" \
  --encoding-warmup-seconds 10 \
  --gpu-poll-seconds 4 \
  --output temp/shared-gpu-stress-report.json
```

이 스크립트는:

- encoding command를 먼저 띄운다.
- warmup 이후 GPU snapshot을 수집한다.
- analysis command를 중첩 실행한다.
- `nvidia-smi` 샘플과 양쪽 종료 결과를 JSON으로 저장한다.

현재 단계에서 이 스크립트는 “실제 운영 명령을 꽂아 넣으면 바로 재사용할 수 있는 자동화 껍데기”까지 구현한 상태다. 결과 수치 자체는 서버 실측 때 채운다.

## generation queue depth 수동 runbook

이 저장소는 generation queue depth를 직접 수집하지 않으므로, 현재는 아래 신호를 묶어서 운영 판단을 내린다.

관측 신호:

- backend worker의 `studio.work.queue` 적체
- backend worker 처리 완료 latency 증가
- `python.internal.status.queue` 적체 여부
- `bukae-ai` 분석 latency 증가
- `check_shared_gpu_topology.py` 경고 여부
- `check_runtime_guardrails.py` 경고 여부

운영 판단 순서:

1. generation queue가 평소보다 길고 완료 속도가 느려졌는지 먼저 본다.
2. 느려졌다면 backend worker의 `GPU_ALLOWED_IDS`, `WORKER_CONCURRENCY`, `SCENE_CONCURRENCY`를 확인한다.
3. 동시에 `bukae-ai`에서 `LOCAL_VLM_ENABLED=true`면 가장 먼저 끈다.
4. 그래도 밀리면 `ANALYSIS_GPU_RESERVE_COUNT`를 늘려 reserve를 더 확보한다.
5. 필요하면 analysis burst를 줄이기 위해 actor override 또는 batch size를 낮춘다.

즉시 완화 우선순위:

- `LOCAL_VLM_ENABLED=false`
- `ANALYSIS_GPU_RESERVE_COUNT=1` 또는 더 크게
- backend `SCENE_CONCURRENCY=1`
- backend `WORKER_CONCURRENCY`를 GPU 수 이하로 축소

## 운영 원칙

- reserve GPU는 “비상시 비워두는 번호”가 아니라, backend worker가 실제로 점유하도록 `GPU_ALLOWED_IDS`까지 연결해야 의미가 있다.
- Local VLM은 분석 품질 보조 lane이지, 인코딩 reserve를 침범해도 되는 기능이 아니다.
- 현재 기능 개발 단계에서는 분석 throughput 확장보다 생성 안정성과 reserve 분리를 우선한다.
