# Shared GPU Runbook

이 문서는 같은 GPU 서버에서 `bukae-ai` 와 `bukae-backend/worker` 를 함께 띄우는 기준 실행 가이드입니다.

## 기본 전제

- 서버 GPU: `RTX 2080 Ti x8`
- 물리 GPU 번호: `0..7`
- 기본 권장 프로필: `balanced`

## 권장 GPU 분할

- `bukae-ai production analysis`: `0,1,2`
- `bukae-ai experiment analysis`: `3`
- `bukae-backend/worker render`: `4,5,6,7`

## bukae-ai 환경 변수 예시

```env
AI_GPU_IDS=0,1,2
AI_EXPERIMENT_GPU_IDS=3
AI_GPU_TOPOLOGY_PROFILE=balanced
RABBITMQ_AGENT_ANALYSIS_QUEUE=agent.analysis.queue
RABBITMQ_AGENT_ANALYSIS_ROUTING_KEY=agent.analysis.start
RABBITMQ_AGENT_ANALYSIS_EXPERIMENT_QUEUE=agent.analysis.experiment.queue
RABBITMQ_AGENT_ANALYSIS_EXPERIMENT_ROUTING_KEY=agent.analysis.experiment.start
```

## bukae-ai 실행 순서

### 1. source worker

```bash
cd ~/bukae/bukae-ai
nohup ./scripts/run_source_worker.sh > source_worker.log 2>&1 &
```

### 2. production analysis worker

```bash
cd ~/bukae/bukae-ai
export ANALYSIS_WORKER_MODE=production
nohup ./scripts/run_analysis_worker.sh > analysis_worker_prod.log 2>&1 &
```

### 3. experiment analysis worker

```bash
cd ~/bukae/bukae-ai
export ANALYSIS_WORKER_MODE=experiment
nohup ./scripts/run_analysis_worker.sh > analysis_worker_exp.log 2>&1 &
```

### 4. interview worker

```bash
cd ~/bukae/bukae-ai
nohup ./scripts/run_interview_worker.sh > interview_worker.log 2>&1 &
```

## render worker 실행 예시

```bash
cd ~/bukae/bukae-backend/worker
export GPU_ALLOWED_IDS=4,5,6,7
export WORKER_CONCURRENCY=4
nohup ./scripts/run_gpu.sh > worker.log 2>&1 &
```

## 권장 규칙

- `render worker` 와 `analysis worker` 는 절대 같은 GPU ID 집합을 쓰지 않습니다.
- `experiment worker` 는 `AI_EXPERIMENT_GPU_IDS` 만 사용합니다.
- `source worker` 와 `interview worker` 는 GPU를 직접 사용하지 않습니다.
- `render worker` 동시성은 `GPU_ALLOWED_IDS` 개수를 넘기지 않는 쪽이 안전합니다.

## GPU별 권장 배치 정책

| 프로필 | `bukae-ai production` | `bukae-ai experiment` | `render worker` | 권장 용도 |
|---|---|---|---|---|
| `balanced` | `0,1,2` | `3` | `4,5,6,7` | 기본 운영 + 품질 실험 병행 |
| `ai-heavy` | `0,1,2,3` | `4` | `5,6,7` | 분석 품질 실험이 많은 날 |
| `render-heavy` | `0,1` | `2` | `3,4,5,6,7` | 렌더링 큐가 밀리는 날 |

## 권장 동시성

| 컴포넌트 | 권장 값 | 기준 |
|---|---|---|
| `source worker` | `1` | 다운로드/업로드 안정성 우선 |
| `analysis worker (production)` | `1 process` | 내부 actor pool이 GPU lane 사용 |
| `analysis worker (experiment)` | `1 process` | 실험 lane 1개 전용 |
| `interview worker` | `1` | GPU 비사용 |
| `render worker` | `GPU_ALLOWED_IDS 개수 이하` | 기본은 lane 수와 동일 |

## 권장 해석

- `production analysis` 는 lane 수를 늘리기보다 actor warmup 상태를 유지하는 쪽이 안정적입니다.
- `experiment analysis` 는 품질 실험용이므로 항상 별도 큐와 별도 GPU에 격리합니다.
- `render-heavy` 로 바꾸는 경우 `AI_EXPERIMENT_GPU_IDS` 를 줄이거나 비활성화하는 쪽이 안전합니다.

## 로그 확인

```bash
tail -f ~/bukae/bukae-ai/source_worker.log
tail -f ~/bukae/bukae-ai/analysis_worker_prod.log
tail -f ~/bukae/bukae-ai/analysis_worker_exp.log
tail -f ~/bukae/bukae-ai/interview_worker.log
tail -f ~/bukae/bukae-backend/worker/worker.log
watch -n 1 nvidia-smi
```
