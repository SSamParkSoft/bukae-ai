# BUKAE AI GPU 서버 배포/운영 가이드

## 1. 문서 기준

- 기준일: `2026-03-26`
- 기준 소스:
  - `README.md`
  - `PROJECT_SERVICE_ONBOARDING.md`
  - `PLATFORM_REDESIGN_ARCHITECTURE.md`
  - `TEMPORAL_WORKFLOW_SPEC.md`
  - `INSTAGRAM_COOKIES_GUIDE.md`
  - `requirements.txt`
  - `scripts/run_temporal_worker.sh`
  - `scripts/run_source_worker.sh`
  - `scripts/run_analysis_worker.sh`
  - `src/utils/settings.py`
  - `src/platform/temporal_worker.py`
  - `src/platform/runtime_logic.py`
  - `src/worker/main.py`
  - `src/worker/analysis_worker.py`
  - `src/pipeline/downloader.py`
  - `src/pipeline/sourcing_task.py`
  - `src/pipeline/analysis_lane_pool.py`
  - `src/pipeline/analysis_execution.py`

이 문서는 `bukae-ai`를 GPU 서버에 올릴 때 필요한 런타임 구조, 환경 변수, 백그라운드 실행 방식, 실시간 로그 확인 방법을 코드 기준으로 정리한 운영 가이드다.

## 2. 가장 먼저 구분해야 할 실행 경계

`bukae-ai`에는 현재 두 개의 실행 경계가 같이 들어 있다.

| 경계 | 주 프로세스 | 외부 의존성 | GPU 필요도 | 설명 |
| --- | --- | --- | --- | --- |
| `project` | `./scripts/run_temporal_worker.sh` | Temporal, Spring API/persistence worker, Gemini 또는 Vertex AI | 실제 benchmark 분석 시 높음 | 새 제작 플로우. `benchmark -> planning -> brief -> generation` |
| `studio` source | `./scripts/run_source_worker.sh` | RabbitMQ, Supabase, downloader 도구 | 낮음 | 레거시 source worker. 다운로드/업로드/analysis queue 발행 |
| `studio` analysis | `./scripts/run_analysis_worker.sh` | RabbitMQ, Supabase, Gemini, GPU | 매우 높음 | 레거시 analysis worker. Ray 기반 vision/audio/OCR/CLIP 분석 |

핵심 정리:

1. `project`만 돌릴 GPU 서버면 보통 `run_temporal_worker.sh`만 띄우면 된다.
2. 레거시 `studio`까지 함께 운영하면 `run_source_worker.sh`와 `run_analysis_worker.sh`도 별도로 띄워야 한다.
3. `source worker`는 GPU가 없어도 되지만, `analysis worker`는 사실상 GPU 전제다.

## 3. GPU 서버에서 실제로 필요한 시스템 전제

### 3.1 Python/패키지 전제

제공된 실행 스크립트는 모두 `conda` 환경을 기본 전제로 한다.

- 스크립트는 `anaconda3`, `miniconda3`, `/opt/conda` 경로를 순서대로 찾는다.
- 기본 conda env 이름은 `bukae-ai`다.
- `README.md`에는 `venv` 예시도 있지만, 실제 운영 스크립트는 `conda activate`를 수행한다.

권장 예시:

```bash
cd /srv/bukae/bukae-ai
conda create -n bukae-ai python=3.11 -y
conda activate bukae-ai
python -m pip install --upgrade pip
pip install -r requirements.txt
mkdir -p logs temp
```

중요:

- 위 `python=3.11`은 운영 권장 예시다.
- 실제 팀 표준 Python 버전이 따로 있으면 그 기준을 따르되, `requirements.txt`와 모델 라이브러리 호환성을 먼저 확인하는 편이 안전하다.

### 3.2 CUDA/NVIDIA 전제

`requirements.txt`는 아래 조합을 전제로 한다.

- `torch==2.6.0+cu124`
- `torchaudio==2.6.0+cu124`
- `vllm>=0.7.2`
- `faster-whisper`
- `easyocr`
- `ultralytics`

따라서 서버는 최소한 아래를 만족하는 편이 좋다.

1. NVIDIA GPU 장착
2. CUDA 12.4 런타임과 호환되는 드라이버
3. `nvidia-smi`가 정상 동작

사전 점검:

```bash
nvidia-smi
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.device_count())"
```

### 3.3 시스템 바이너리 전제

코드상 실제로 필요한 바이너리는 아래다.

| 도구 | 필요한 이유 | 코드 근거 |
| --- | --- | --- |
| `ffmpeg` | 다운로드 후 H.264/AAC 정규화, moviepy 오디오 추출 | `src/pipeline/downloader.py`, `src/pipeline/analysis_audio_ocr_task.py` |
| `gallery-dl` | Instagram/TikTok 다운로드를 subprocess로 호출 | `src/pipeline/downloader.py` |
| `bash` | 제공 스크립트 실행 | `scripts/*.sh` |

체크:

```bash
ffmpeg -version
gallery-dl --version
```

### 3.4 첫 실행 시 네트워크가 필요한 지점

첫 워밍업 또는 첫 실제 분석 시 아래 모델/가중치가 내려올 수 있다.

1. YOLO `yolov8n.pt`
2. Faster-Whisper `large-v3-turbo`
3. EasyOCR 한/영 모델
4. Hugging Face CLIP `openai/clip-vit-base-patch32`

즉, 운영 첫 부팅 시점에는 외부 다운로드가 가능해야 한다. 완전 폐쇄망이라면 캐시를 미리 준비해 두는 편이 낫다.

## 4. 어떤 서버 토폴로지가 맞는가

### 4.1 `project`만 GPU 서버에 올리는 경우

이 경우 GPU 서버에는 보통 아래만 필요하다.

1. `bukae-ai` 코드
2. Temporal에 붙는 Python worker
3. Gemini 또는 Vertex AI 자격 정보
4. 실제 benchmark 다운로드용 `ffmpeg`/`gallery-dl`

이 시나리오에서는 RabbitMQ와 Supabase가 필수는 아니다.

왜냐하면 `project`의 benchmark activity는 `src/platform/runtime_logic.py`에서 로컬 다운로드 후 즉시 분석하고, `studio`처럼 RabbitMQ source/analysis 큐를 거치지 않기 때문이다.

### 4.2 `studio` 레거시 분석까지 같이 올리는 경우

이 경우 GPU 서버에는 아래가 추가로 필요하다.

1. RabbitMQ 연결 정보
2. Supabase Storage 연결 정보
3. `run_source_worker.sh`
4. `run_analysis_worker.sh`

이 경로에서는 `status_logger`와 `control_logger`가 RabbitMQ를 통해 상태 이벤트를 보낸다. 특히 terminal stage 발송 실패는 런타임 에러로 이어질 수 있으므로, `AMQP_URL`은 사실상 필수다.

### 4.3 하나의 GPU 서버에 둘 다 올리는 경우

가능은 하지만 GPU lane 분리가 중요하다.

추천:

1. `project temporal worker`와 `studio analysis worker`를 같은 GPU 묶음에 태우지 않는다.
2. `source worker`는 CPU 서버로 빼도 된다.
3. 같은 호스트에 여러 worker를 둘 경우 `CUDA_VISIBLE_DEVICES` 또는 `AI_GPU_IDS`/`AI_EXPERIMENT_GPU_IDS`를 명시해 GPU를 고정한다.

## 5. 환경 변수 정리

### 5.1 공통으로 자주 쓰는 기본값

| 환경 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | Python logger 레벨 |
| `TEMP_DIR` | `temp` | 임시 다운로드/처리 디렉터리 |
| `AI_GPU_IDS` | `0,1,2` | production lane GPU 목록 |
| `AI_EXPERIMENT_GPU_IDS` | `3` | experiment lane GPU 목록 |
| `AI_GPU_TOPOLOGY_PROFILE` | `balanced` | 토폴로지 프로필 이름 |
| `ANALYSIS_WORKER_MODE` | `production` | `production` 또는 `experiment` |

참고:

- `TEMP_DIR`를 안 바꾸면 repo 상대 경로 `temp/`를 사용한다.
- `status_logger`의 Python 로그 타임존은 코드상 `Asia/Seoul`로 강제돼 있다.

### 5.2 `project` 전용 최소 env

실제 `project` flow를 Temporal로 돌릴 때 필요한 최소값:

```env
TEMPORAL_ENABLED=true
TEMPORAL_TARGET_HOST=127.0.0.1:7233
TEMPORAL_NAMESPACE=default
TEMPORAL_PROJECT_TASK_QUEUE=project-lifecycle
TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE=project-persistence

GEMINI_API_KEY=your_key
GEMINI_MODEL_NAME=gemini-3.1-flash-lite-preview
GEMINI_FAST_MODEL_NAME=gemini-3.1-flash-lite-preview
GEMINI_QUALITY_MODEL_NAME=gemini-2.5-flash
GEMINI_REVIEW_MODEL_NAME=gemini-2.5-pro

LOG_LEVEL=INFO
TEMP_DIR=/srv/bukae/bukae-ai/temp
AI_GPU_IDS=0,1
AI_EXPERIMENT_GPU_IDS=2
AI_GPU_TOPOLOGY_PROFILE=balanced
ANALYSIS_WORKER_MODE=production
```

Vertex AI를 쓰는 경우:

```env
VERTEX_AI_ENABLED=true
GOOGLE_CLOUD_PROJECT=your-gcp-project
GOOGLE_CLOUD_LOCATION=global
```

이 경우 `GEMINI_API_KEY` 대신 Vertex 인증이 우선 사용된다.

추가로 실 benchmark를 Instagram/TikTok에서 받을 예정이면 아래도 준비하는 편이 좋다.

```env
INSTAGRAM_COOKIES_FILE=/srv/bukae/bukae-ai/instagram_cookies.txt
TIKTOK_COOKIES_FILE=/srv/bukae/bukae-ai/tiktok_cookies.txt
```

### 5.3 `studio` 전용 최소 env

레거시 source/analysis worker를 돌릴 때 필요한 최소값:

```env
AMQP_URL=amqp://username:password@rabbitmq-host:5672/
RABBITMQ_EXCHANGE_NAME=studio.exchange
RABBITMQ_DLX_EXCHANGE_NAME=studio.dlx

RABBITMQ_AGENT_SOURCE_QUEUE=agent.source.queue
RABBITMQ_AGENT_ANALYSIS_QUEUE=agent.analysis.queue
RABBITMQ_AGENT_ANALYSIS_ROUTING_KEY=agent.analysis.create
RABBITMQ_AGENT_ANALYSIS_EXPERIMENT_QUEUE=agent.analysis.experiment.queue
RABBITMQ_AGENT_ANALYSIS_EXPERIMENT_ROUTING_KEY=agent.analysis.experiment.start
RABBITMQ_AGENT_STATUS_QUEUE=agent.status.queue
RABBITMQ_AGENT_STATUS_ROUTING_KEY=agent.status.update
RABBITMQ_AGENT_CONTROL_QUEUE=agent.control.queue
RABBITMQ_AGENT_CONTROL_ROUTING_KEY=agent.control.update

SUPABASE_URL=https://xxxx.supabase.co
SUPABASE_KEY=your_service_role_key
SUPABASE_BUCKET_NAME=bukae-agent-artifacts

GEMINI_API_KEY=your_key
TEMP_DIR=/srv/bukae/bukae-ai/temp
LOG_LEVEL=INFO

AI_GPU_IDS=0,1,2
AI_EXPERIMENT_GPU_IDS=3
AI_GPU_TOPOLOGY_PROFILE=balanced
ANALYSIS_WORKER_MODE=production
```

중요:

1. `.env.example`에는 `RABBITMQ_DLX_EXCHANGE_NAME`, `RABBITMQ_AGENT_CONTROL_QUEUE`, `RABBITMQ_AGENT_CONTROL_ROUTING_KEY`가 빠져 있지만, 코드에서는 읽는다.
2. Supabase는 source video와 artifact 업로드에 사용된다.
3. `analysis worker`는 `ANALYSIS_WORKER_MODE=experiment`일 때 `agent.analysis.experiment.queue`를 구독한다.

### 5.4 선택적으로 유용한 env

`.env.example`에는 없지만 `settings.py`에서 인식하는 값들:

```env
REDIS_URL=redis://host:6379/0

OTEL_SERVICE_NAME=bukae-ai-agent
OTEL_EXPORTER_OTLP_ENDPOINT=https://otel-endpoint/v1/traces

PLANNING_LLM_ENABLED=true
GENERATION_LLM_ENABLED=true
MODEL_ARMOR_ENABLED=false

ANALYSIS_PARALLEL_ENABLED=true
ANALYSIS_ACTOR_POOL_ENABLED=true
ANALYSIS_ACTOR_WARMUP_ENABLED=true

SCENE_DETECTION_THRESHOLD=27.0
YOLO_MODEL_NAME=yolov8n.pt
YOLO_SAMPLE_FPS=2
OCR_SAMPLE_FPS=1.0
GEMINI_VISION_MAX_FRAMES=10
```

참고:

- `REDIS_URL`은 프로덕션 correctness 필수라기보다 로컬/실험용 runtime lock 보조 수단이다.
- OTel은 엔드포인트가 없으면 no-op로 동작한다.

## 6. GPU 사용 방식과 lane 동작

코드상 GPU 사용 방식은 아래와 같다.

### 6.1 `studio analysis worker`

`src/worker/analysis_worker.py`는 시작할 때:

1. `AI_GPU_IDS` 또는 `AI_EXPERIMENT_GPU_IDS`를 읽어
2. 내부적으로 `CUDA_VISIBLE_DEVICES`를 설정하고
3. `ray.init(num_gpus=...)`를 수행한다.

즉, `analysis worker`는 env만 맞추면 GPU lane 분리가 비교적 잘 되는 편이다.

### 6.2 `project temporal worker`

`src/platform/runtime_logic.py`의 benchmark 분석 경로도 내부에서 `ray.init(...)`를 호출한다.

하지만 차이점이 있다.

- `analysis worker`와 달리 여기서는 코드에서 `CUDA_VISIBLE_DEVICES`를 직접 세팅하지 않는다.
- 따라서 `project temporal worker`를 shared GPU 서버에 올릴 때는 서비스 단에서 `CUDA_VISIBLE_DEVICES`를 같이 주는 편이 안전하다.

예시:

```env
CUDA_VISIBLE_DEVICES=0,1
AI_GPU_IDS=0,1
AI_EXPERIMENT_GPU_IDS=
```

### 6.3 GPU 개수에 따른 동작

`analysis_lane_pool.py` 기준:

1. production GPU가 1개면 vision/audio가 사실상 직렬에 가깝게 돈다.
2. production GPU가 2개 이상이면 vision/audio 병렬 분석이 가능하다.
3. production + experiment GPU 합이 3개 이상이면 CLIP actor를 따로 워밍업할 수 있다.

즉, 최소 2 GPU 이상일 때 분석 체감이 좋아지고, 3 GPU 이상이면 CLIP까지 더 안정적으로 분리된다.

## 7. 추천 실행 순서

### 7.1 `project`만 운영

1. Temporal 서버 기동
2. Spring API + persistence worker 확인
3. GPU 서버에서 `run_temporal_worker.sh` 실행
4. 필요 시 실제 benchmark 제출
5. Temporal UI + worker 로그 확인

### 7.2 `studio`만 운영

1. RabbitMQ 연결 확인
2. Supabase 연결 확인
3. `run_source_worker.sh` 실행
4. `run_analysis_worker.sh` 실행
5. source queue -> analysis queue -> status/control queue 흐름 확인

### 7.3 둘 다 운영

권장 순서:

1. `project temporal worker`
2. `studio source worker`
3. `studio analysis worker (production)`
4. 필요 시 `studio analysis worker (experiment)`

## 8. 백그라운드 실행 방법

### 8.1 가장 권장: `systemd`

이 저장소는 자체 파일 로거가 없다. 로그는 기본적으로 stdout/stderr로 나오므로, 운영에서는 `systemd + journalctl` 조합이 가장 안정적이다.

### `project` Temporal worker 서비스 예시

파일: `/etc/systemd/system/bukae-ai-temporal.service`

```ini
[Unit]
Description=BUKAE AI Temporal Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/srv/bukae/bukae-ai
EnvironmentFile=/srv/bukae/bukae-ai/.env
Environment=PYTHONUNBUFFERED=1
Environment=CONDA_ENV_NAME=bukae-ai
Environment=CUDA_VISIBLE_DEVICES=0,1
ExecStart=/srv/bukae/bukae-ai/scripts/run_temporal_worker.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### `studio` source worker 서비스 예시

파일: `/etc/systemd/system/bukae-ai-source.service`

```ini
[Unit]
Description=BUKAE AI Source Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/srv/bukae/bukae-ai
EnvironmentFile=/srv/bukae/bukae-ai/.env
Environment=PYTHONUNBUFFERED=1
Environment=CONDA_ENV_NAME=bukae-ai
ExecStart=/srv/bukae/bukae-ai/scripts/run_source_worker.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### `studio` analysis worker 서비스 예시

파일: `/etc/systemd/system/bukae-ai-analysis.service`

```ini
[Unit]
Description=BUKAE AI Analysis Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/srv/bukae/bukae-ai
EnvironmentFile=/srv/bukae/bukae-ai/.env
Environment=PYTHONUNBUFFERED=1
Environment=CONDA_ENV_NAME=bukae-ai
Environment=ANALYSIS_WORKER_MODE=production
ExecStart=/srv/bukae/bukae-ai/scripts/run_analysis_worker.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### experiment lane worker를 따로 띄우는 예시

파일: `/etc/systemd/system/bukae-ai-analysis-experiment.service`

```ini
[Unit]
Description=BUKAE AI Analysis Worker (Experiment Lane)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/srv/bukae/bukae-ai
EnvironmentFile=/srv/bukae/bukae-ai/.env
Environment=PYTHONUNBUFFERED=1
Environment=CONDA_ENV_NAME=bukae-ai
Environment=ANALYSIS_WORKER_MODE=experiment
ExecStart=/srv/bukae/bukae-ai/scripts/run_analysis_worker.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

적용:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now bukae-ai-temporal
sudo systemctl enable --now bukae-ai-source
sudo systemctl enable --now bukae-ai-analysis
```

필요 시 experiment lane도 추가:

```bash
sudo systemctl enable --now bukae-ai-analysis-experiment
```

### 8.2 빠른 확인용: `nohup`

짧게 띄워보고 파일 로그를 tail 하고 싶을 때 유용하다.

### Temporal worker

```bash
cd /srv/bukae/bukae-ai
mkdir -p logs
PYTHONUNBUFFERED=1 CONDA_ENV_NAME=bukae-ai nohup ./scripts/run_temporal_worker.sh >> logs/temporal-worker.log 2>&1 &
```

### source worker

```bash
cd /srv/bukae/bukae-ai
mkdir -p logs
PYTHONUNBUFFERED=1 CONDA_ENV_NAME=bukae-ai nohup ./scripts/run_source_worker.sh >> logs/source-worker.log 2>&1 &
```

### analysis worker

```bash
cd /srv/bukae/bukae-ai
mkdir -p logs
PYTHONUNBUFFERED=1 CONDA_ENV_NAME=bukae-ai ANALYSIS_WORKER_MODE=production nohup ./scripts/run_analysis_worker.sh >> logs/analysis-worker.log 2>&1 &
```

experiment lane:

```bash
cd /srv/bukae/bukae-ai
mkdir -p logs
PYTHONUNBUFFERED=1 CONDA_ENV_NAME=bukae-ai ANALYSIS_WORKER_MODE=experiment nohup ./scripts/run_analysis_worker.sh >> logs/analysis-worker-experiment.log 2>&1 &
```

### 8.3 운영 중 세션 유지용: `tmux`

대화형으로 붙어 보면서도 세션을 살리고 싶으면 `tmux`가 편하다.

```bash
tmux new -s bukae-ai
./scripts/run_analysis_worker.sh
```

분리:

```bash
Ctrl-b d
```

재접속:

```bash
tmux attach -t bukae-ai
```

## 9. 로그를 실시간으로 보는 방법

### 9.1 `systemd`를 쓸 때

가장 편한 방법:

```bash
sudo journalctl -u bukae-ai-temporal -f -n 200
sudo journalctl -u bukae-ai-source -f -n 200
sudo journalctl -u bukae-ai-analysis -f -n 200
```

experiment lane:

```bash
sudo journalctl -u bukae-ai-analysis-experiment -f -n 200
```

최근 30분:

```bash
sudo journalctl -u bukae-ai-analysis --since "30 min ago"
```

### 9.2 `nohup` 파일 로그를 볼 때

```bash
tail -f /srv/bukae/bukae-ai/logs/temporal-worker.log
tail -f /srv/bukae/bukae-ai/logs/source-worker.log
tail -f /srv/bukae/bukae-ai/logs/analysis-worker.log
```

grep 같이 보기:

```bash
tail -f /srv/bukae/bukae-ai/logs/analysis-worker.log | grep --line-buffered "ERROR\\|FAILED\\|warmup\\|Ray"
```

### 9.3 `studio` 실시간 상태 로그는 RabbitMQ 경유

코드상 `status_logger`는 아래 큐로 상태 로그를 보낸다.

- `agent.status.queue`
- DLQ: `agent.status.queue.dlq`

또한 `control_logger`는 아래 큐로 운영 제어 이벤트를 보낸다.

- `agent.control.queue`
- DLQ: `agent.control.queue.dlq`

즉, `studio`에서는 아래 두 레벨로 상태를 볼 수 있다.

1. 서버 콘솔/stdout 로그
2. RabbitMQ status/control queue를 받아서 Spring SSE/UI로 보는 로그

queue backlog를 꼭 같이 보면 좋은 대상:

1. `agent.source.queue`
2. `agent.analysis.queue`
3. `agent.analysis.experiment.queue`
4. `agent.status.queue`
5. `agent.control.queue`
6. 각 `.dlq`

### 9.4 `project` 쪽은 Temporal UI도 같이 본다

`project` flow는 RabbitMQ status queue가 아니라 Temporal orchestration 중심이다.

확인 포인트:

1. workflow name: `ProjectWorkflow`
2. lifecycle queue: `project-lifecycle`
3. persistence queue: `project-persistence`

즉, `project`는 아래 두 화면을 함께 보는 게 좋다.

1. Python temporal worker 로그
2. Temporal UI/workflow history

## 10. 로컬 임시 파일과 업로드 경로

코드상 임시 source 비디오는 기본적으로 아래 경로를 탄다.

```text
{TEMP_DIR}/agent_sources/{job_id}.mp4
```

기본 `TEMP_DIR=temp`라면:

```text
temp/agent_sources/{job_id}.mp4
```

정리 동작:

1. `studio analysis worker`는 작업이 끝나면 `local_video_path`를 삭제하려고 시도한다.
2. `project` benchmark activity도 finally 블록에서 로컬 파일 삭제를 시도한다.

즉, 평상시에는 자동 정리되지만, 비정상 종료가 나면 `temp/agent_sources/`에 찌꺼기 파일이 남을 수 있다.

Supabase 업로드 키 규칙:

```text
sources/{job_id}/source_video.mp4
artifacts/{job_id}/{filename}
```

## 11. Instagram/TikTok 다운로드 운영 팁

`src/pipeline/downloader.py`는:

1. Instagram/TikTok은 `gallery-dl` subprocess 사용
2. YouTube 등은 `yt-dlp` Python API 사용
3. 다운로드 후 `ffmpeg`로 H.264/AAC 정규화 수행

Instagram이 막힐 때는 쿠키 파일을 준비한다.

예시:

```env
INSTAGRAM_COOKIES_FILE=/srv/bukae/bukae-ai/instagram_cookies.txt
```

정상 적용 로그 예시:

```log
[Instagram] gallery-dl 쿠키 파일 적용: /srv/bukae/bukae-ai/instagram_cookies.txt
```

fixture QA만 할 때는 실제 다운로드 대신 아래 경로를 먼저 쓰면 된다.

1. `fixture://product-hook-proof-fastcut`
2. `fixture://testimonial-demo-cta`
3. `fixture://talking-head-problem-solution`

## 12. 장애/트러블슈팅 포인트

### 12.1 `TEMPORAL_ENABLED=false`로 worker가 바로 죽는 경우

원인:

- `src/platform/temporal_worker.py`는 `TEMPORAL_ENABLED=false`면 즉시 예외를 던진다.

조치:

```env
TEMPORAL_ENABLED=true
```

### 12.2 `gallery-dl: command not found`

원인:

- Python 패키지는 설치됐더라도 실행 바이너리가 PATH에 없을 수 있다.

조치:

1. conda env 안에서 `pip install -r requirements.txt`를 다시 확인
2. `which gallery-dl` 확인
3. systemd면 `Environment=PATH=...` 보강

### 12.3 `ffmpeg` 관련 에러

원인:

- 다운로드 정규화 또는 오디오 추출 시 `ffmpeg`가 없으면 실패한다.

조치:

```bash
ffmpeg -version
```

### 12.4 GPU가 안 잡히는 경우

확인:

```bash
nvidia-smi
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.device_count())"
```

주의:

1. Faster-Whisper는 코드에서 `device="cuda"`를 사용한다.
2. EasyOCR도 `gpu=True`로 생성한다.
3. 즉, 실제 영상 분석은 사실상 GPU 서버를 전제로 보는 편이 맞다.

### 12.5 첫 요청이 유난히 느린 경우

원인:

1. YOLO/Whisper/EasyOCR/CLIP 모델 첫 다운로드
2. actor warmup
3. Python/conda 캐시 초기화

초기 부팅 직후에는 이 지연을 감안해야 한다.

### 12.6 `project`와 `studio analysis`를 같은 GPU에 같이 태워서 느린 경우

원인:

- 둘 다 Ray/GPU를 사용하면서 같은 카드에 붙었을 가능성

조치:

1. `project temporal worker`에 `CUDA_VISIBLE_DEVICES`를 명시
2. `AI_GPU_IDS`, `AI_EXPERIMENT_GPU_IDS`를 다시 분리
3. 가능하면 host 자체를 분리

## 13. 추천 운영 체크리스트

배포 직후 확인:

1. `nvidia-smi` 정상
2. `ffmpeg -version` 정상
3. `gallery-dl --version` 정상
4. `.env` 로드 확인
5. `systemctl status` 또는 `ps -ef`로 worker 프로세스 확인
6. `journalctl -f` 또는 `tail -f`로 stdout 로그 확인
7. `project`면 Temporal UI에서 queue/workflow 확인
8. `studio`면 RabbitMQ queue backlog와 `.dlq` 확인
9. 실 Instagram benchmark가 필요하면 쿠키 파일 적용 확인
10. 첫 분석 이후 `temp/agent_sources/` 잔여 파일 과다 여부 확인

## 14. 한 문장 결론

운영 기준으로 보면 `project`는 `Temporal worker + Gemini/Vertex + GPU 분석 환경`, `studio`는 `RabbitMQ + Supabase + source/analysis worker` 조합이다. 실시간 로그는 코드상 파일 로거가 아니라 stdout 중심이므로, GPU 서버에서는 `systemd + journalctl`을 기본으로 잡고, 필요 시 `nohup + tail -f`와 RabbitMQ/Temporal 화면을 함께 보는 구성이 가장 안정적이다.
