# BUKAE AI GPU 서버 배포/운영 가이드

## 1. 문서 기준

- 기준일: `2026-03-27`
- 기준 소스:
  - `README.md`
  - `docs/architecture/project-service-onboarding.md`
  - `docs/architecture/system-overview.md`
  - `docs/architecture/temporal-workflow-spec.md`
  - `docs/operations/download-auth-cookies.md`
  - `requirements.txt`
  - `scripts/run_temporal_worker.sh`
  - `scripts/manage_temporal_server.sh`
  - `scripts/manage_temporal_worker.sh`
  - `scripts/tail_temporal_stack.sh`
  - `scripts/temporal-runtime-guide.md`
  - `src/utils/settings.py`
  - `src/platform/temporal_worker.py`
  - `src/platform/runtime_entrypoints.py`

이 문서는 `bukae-ai`를 GPU 서버에 올릴 때 필요한 런타임 구조, 환경 변수, 백그라운드 실행 방식, 실시간 로그 확인 방법을 코드 기준으로 정리한 운영 가이드다.

## 2. 현재 기본 배포 토폴로지

### 2.1 EC2 `api-server`

- Spring Boot 애플리케이션만 올린다.
- HTTP API와 Temporal client / persistence worker가 함께 동작한다.
- `APP_TEMPORAL_TARGET`은 GPU 서버의 접근 가능한 주소를 바라봐야 한다.

### 2.2 GPU server

- Temporal server를 같은 머신에서 띄운다.
- `bukae-ai` Temporal worker도 같은 머신에서 띄운다.
- worker는 `127.0.0.1:7233`로 붙고, EC2 `api-server`는 GPU 서버의 private IP 또는 터널 주소로 붙는다.

### 2.3 운영 원칙

- GPU 서버에 sudo가 없을 수 있으므로, 운영은 `nohup` + PID 파일 + helper scripts를 기본으로 잡는 편이 안전하다.
- 로그는 stdout/stderr 중심이므로 `tail -F`로 보는 방식이 가장 직관적이다.

즉, 현재 기준으로는 `EC2 = api-server`, `GPU server = Temporal server + bukae-ai worker` 조합이 기본이다.

### 2.4 7233 인바운드를 못 여는 경우

- 학교 서버 방화벽이나 보안정책 때문에 `7233`을 외부에 직접 열 수 없으면, `GPU server -> EC2` 방향의 reverse SSH tunnel을 사용한다.
- 이 경우 GPU 서버의 Temporal은 계속 `127.0.0.1:7233`에서만 듣고, EC2의 `api-server`는 호스트에 열린 터널 엔드포인트를 바라본다.
- EC2 Docker 컨테이너는 `--network host`로 띄우는 것이 가장 단순하다.
- 즉, reverse tunnel의 종착점이 EC2 호스트의 `127.0.0.1:7233`이라면 `APP_TEMPORAL_TARGET=127.0.0.1:7233` 같은 형태가 맞다.
- 반대로 reverse tunnel이 없고 GPU 서버 private IP로 직접 붙는 구조라면 `APP_TEMPORAL_TARGET`은 GPU 서버의 reachable address여야 한다.
- 배포 스크립트에는 `--network host`가 들어가 있어야 한다.

예시:

```bash
# GPU 서버에서 EC2로 reverse tunnel을 건다.
# EC2 SSH 접속이 가능하다는 전제다.
ssh -N -R 7233:127.0.0.1:7233 <ec2-user>@<ec2-host>
```

이 방식은 GPU 서버의 7233 인바운드를 열지 않아도 되므로, 방화벽을 손댈 수 없는 환경에서 가장 현실적인 우회책이다.

### 2.5 benchmark progress HTTP tunnel

`analysisProgress` polling은 Temporal heartbeat만으로 갱신되지 않는다. 현재 단기 운영 경로는 AI worker가 Spring internal progress API로 HTTP POST를 보내고, Spring이 `benchmark_submissions.progress_detail`을 저장하는 방식이다.

따라서 터널 운영 시에는 Temporal reverse tunnel과 API HTTP forward tunnel을 함께 유지해야 한다.

```bash
ssh -N \
  -i /home/bukae/bukae-API.pem \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -R 7233:127.0.0.1:7233 \
  -L 8080:127.0.0.1:8080 \
  ubuntu@<api-ec2-host>
```

GPU 서버의 worker env:

```env
BENCHMARK_PROGRESS_DB_SINK_ENABLED=true
BUKAE_API_INTERNAL_BASE_URL=http://127.0.0.1:8080
BUKAE_API_INTERNAL_TOKEN=<APP_INTERNAL_WORKER_PROGRESS_TOKEN과 동일>
BENCHMARK_PROGRESS_DB_SINK_TIMEOUT_SECONDS=2.0
```

API 컨테이너 env:

```env
APP_INTERNAL_WORKER_PROGRESS_TOKEN=<shared-progress-token>
```

현재 운영 서버에서는 user systemd로 통합 터널을 관리한다.

```bash
systemctl --user status bukae-api-tunnel.service --no-pager
systemctl --user restart bukae-api-tunnel.service
systemctl --user is-enabled bukae-api-tunnel.service
loginctl show-user bukae -p Linger
```

정상 기준:

- `bukae-api-tunnel.service`가 `active`
- `Linger=yes`
- GPU 서버에서 `127.0.0.1:8080`이 ssh 프로세스로 listen
- API EC2에서 `127.0.0.1:7233`이 ssh reverse tunnel로 listen

점검:

```bash
ss -ltnp | grep -E ':8080|:7233'
curl -i \
  -X POST "http://127.0.0.1:8080/api/internal/project-runtime/projects/00000000-0000-0000-0000-000000000000/benchmark-submissions/00000000-0000-0000-0000-000000000000/progress" \
  -H "X-Bukae-Internal-Token: <shared-progress-token>" \
  -H "Content-Type: application/json" \
  -d '{"stage":"test","percent":1}'
```

판정:

- `503`: API 컨테이너에 `APP_INTERNAL_WORKER_PROGRESS_TOKEN` 미주입
- `401`: token 불일치
- `404` 또는 `BusinessException`: token 통과 및 Spring service 도달 정상
- connection refused: HTTP tunnel 미동작

## 3. GPU 서버에서 실제로 필요한 전제

### 3.1 Python / conda

운영 스크립트는 모두 `conda` 환경을 기본 전제로 한다.

권장 예시:

```bash
cd /srv/bukae/bukae-ai
conda create -n bukae-ai python=3.11 -y
conda activate bukae-ai
python -m pip install --upgrade pip
pip install -r requirements.txt
mkdir -p logs temp
```

### 3.2 CUDA / NVIDIA

최소 전제:

1. NVIDIA GPU 장착
2. CUDA 12.4와 호환되는 드라이버
3. `nvidia-smi` 정상 동작

사전 점검:

```bash
nvidia-smi
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.device_count())"
```

### 3.3 시스템 바이너리

코드상 실제로 필요한 바이너리는 아래다.

1. `ffmpeg`
2. `yt-dlp`
3. `gallery-dl`

모델 및 첫 실행 캐시:

1. Faster-Whisper `large-v3-turbo`
2. EasyOCR 한/영 모델
3. Hugging Face CLIP `openai/clip-vit-base-patch32`

즉, 운영 첫 부팅 시점에는 외부 다운로드가 가능해야 한다.

## 4. 환경 변수 정리

### 4.1 공통 기본값

| 환경 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | Python logger 레벨 |
| `TEMP_DIR` | `temp` | 임시 다운로드/처리 디렉터리 |
| `AI_GPU_IDS` | `0,1,2` | production lane GPU 목록 |
| `AI_EXPERIMENT_GPU_IDS` | `3` | experiment lane GPU 목록 |
| `AI_GPU_TOPOLOGY_PROFILE` | `balanced` | 토폴로지 프로필 이름 |
| `ANALYSIS_WORKER_MODE` | `production` | `production` 또는 `experiment` |

### 4.2 `project` 전용 최소 env

```env
TEMPORAL_ENABLED=true
TEMPORAL_TARGET_HOST=127.0.0.1:7233
TEMPORAL_NAMESPACE=default
TEMPORAL_PROJECT_TASK_QUEUE=project-lifecycle
TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE=project-persistence
TEMPORAL_ACTIVITY_START_TO_CLOSE_SECONDS=600
TEMPORAL_PERSISTENCE_ACTIVITY_START_TO_CLOSE_SECONDS=15

GEMINI_API_KEY=your_key
GEMINI_MODEL_NAME=gemini-3.1-flash-lite-preview
GEMINI_FAST_MODEL_NAME=gemini-3.1-flash-lite-preview
GEMINI_QUALITY_MODEL_NAME=gemini-2.5-flash
GEMINI_REVIEW_MODEL_NAME=gemini-2.5-pro
BENCHMARK_DEEP_DIVE_MODEL_NAME=gemini-3-flash-preview

LOG_LEVEL=INFO
TEMP_DIR=/srv/bukae/bukae-ai/temp
AI_GPU_IDS=0,1
AI_EXPERIMENT_GPU_IDS=2
AI_GPU_TOPOLOGY_PROFILE=balanced
ANALYSIS_WORKER_MODE=production
ANALYSIS_GPU_RESERVE_COUNT=1
FRAMEBANK_ENABLED=true
CLIP_MODEL_NAME=openai/clip-vit-base-patch32
CLIP_BATCH_SIZE=8
LOCAL_VLM_ENABLED=false
LOCAL_VLM_MODEL_NAME=
```

Vertex AI를 쓰는 경우:

```env
VERTEX_AI_ENABLED=true
GOOGLE_CLOUD_PROJECT=your-project
GOOGLE_CLOUD_LOCATION=global
```

추가로 실 benchmark를 Instagram/TikTok에서 받을 예정이면 아래도 준비한다.

```env
INSTAGRAM_COOKIES_FILE=/srv/bukae/bukae-ai/instagram_cookies.txt
TIKTOK_COOKIES_FILE=/srv/bukae/bukae-ai/tiktok_cookies.txt
```

## 5. GPU 사용 방식

`project` temporal worker는 내부 benchmark 분석 경로에서 `ray.init(...)`를 호출한다.

운영할 때는 서비스 단에서 `CUDA_VISIBLE_DEVICES`를 명시하는 편이 안전하다.

예시:

```env
CUDA_VISIBLE_DEVICES=0,1
AI_GPU_IDS=0,1
AI_EXPERIMENT_GPU_IDS=
```

### 5.1 `bukae-backend/worker`와 shared GPU를 나눠 쓰는 경우

같은 서버에서 `bukae-ai` 분석과 `bukae-backend/worker` NVENC 인코딩이 함께 돌면, 가장 먼저 맞춰야 하는 것은 GPU 분리 정책이다.

권장 기본 분리:

- `bukae-ai` production lane: `AI_GPU_IDS=0,1,2,3,4,5,6,7`
- `bukae-ai` reserve: `ANALYSIS_GPU_RESERVE_COUNT=1`
- `bukae-backend/worker`: `GPU_ALLOWED_IDS=7`
- `bukae-backend/worker`: `SCENE_CONCURRENCY=1`
- `bukae-backend/worker`: `WORKER_CONCURRENCY=1`

이때 `bukae-ai`는 `0~6`만 schedulable GPU로 보고, `7`은 reserve로 남긴다. backend worker는 `GPU_ALLOWED_IDS=7`로 고정해 reserve GPU만 사용한다.

운영 전 점검:

```bash
cd /home/bukae/bukae-ai
./venv/bin/python scripts/check_shared_gpu_topology.py
./venv/bin/python scripts/inspect_analysis_lane_pool.py
```

첫 스크립트는 `bukae-ai/.env`와 형제 레포 `../bukae-backend/worker/.env`를 함께 읽어 overlap을 점검하고, 두 번째 스크립트는 실제 Ray actor가 reserve GPU를 침범했는지 확인한다.

## 6. 추천 실행 순서

### 6.1 `project`만 운영

1. Temporal server 기동
2. GPU 서버에서 `bukae-ai` worker 실행
3. `tail_temporal_stack.sh`로 두 로그를 동시에 확인
4. 필요 시 실제 benchmark 제출
5. Temporal UI + worker 로그 확인

정상 startup 로그 예시:

```text
Temporal worker bootstrap 시작: enabled=True log_level=INFO
Temporal worker 연결 시도: target=127.0.0.1:7233 namespace=default task_queue=project-lifecycle
Temporal client 연결 완료: target=127.0.0.1:7233 namespace=default
Temporal worker 등록 완료: task_queue=project-lifecycle workflows=['ProjectWorkflow'] activities=[...]
```

## 7. 백그라운드 실행 방법

### 7.1 가장 권장: helper scripts + nohup

현재 GPU 서버에서 sudo가 없을 때 가장 실용적인 방식이다.

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh start
./scripts/manage_temporal_worker.sh start
./scripts/tail_temporal_stack.sh
```

SSH나 파이프 환경에서 로그 색상이 빠지면 `BUKAE_LOG_COLOR=always`를 붙여 강제로 컬러라이저를 켠다.

```bash
cd /home/bukae/bukae-ai
BUKAE_LOG_COLOR=always ./scripts/manage_temporal_worker.sh tail
BUKAE_LOG_COLOR=always ./scripts/tail_temporal_stack.sh
```

재배포:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh restart
```

Temporal server까지 다시 올릴 때:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh restart
./scripts/manage_temporal_worker.sh restart
```

### 7.2 로그 확인

```bash
tail -n 100 -F /home/bukae/temporal/logs/temporal.log /home/bukae/bukae-ai/logs/bukae-ai-temporal.log
```

가독성이 필요하면 helper script의 컬러 모드를 사용한다.

```bash
cd /home/bukae/bukae-ai
BUKAE_LOG_COLOR=always ./scripts/tail_temporal_stack.sh
```

worker만 따로 볼 때:

```bash
tail -n 100 -F /home/bukae/bukae-ai/logs/bukae-ai-temporal.log
```

## 8. 로컬 임시 파일과 업로드 경로

코드상 임시 source 비디오는 기본적으로 아래 경로를 탄다.

```text
{TEMP_DIR}/agent_sources/{job_id}.mp4
```

Supabase 업로드 키 규칙:

```text
sources/{job_id}/source_video.mp4
artifacts/{job_id}/{filename}
```

## 9. Instagram/TikTok 다운로드 운영 팁

`src/pipeline/downloader.py`는:

1. Instagram/TikTok은 `gallery-dl` subprocess 사용
2. YouTube 등은 `yt-dlp` Python API 사용
3. 다운로드 후 `ffmpeg`로 H.264/AAC 정규화 수행

Instagram이 막힐 때는 쿠키 파일을 준비한다.

```env
INSTAGRAM_COOKIES_FILE=/srv/bukae/bukae-ai/instagram_cookies.txt
```

fixture QA만 할 때는 실제 다운로드 대신 아래 경로를 먼저 쓴다.

1. `fixture://product-hook-proof-fastcut`
2. `fixture://testimonial-demo-cta`
3. `fixture://talking-head-problem-solution`

GPU QA 직전 로컬 회귀 기준으로는 아래 fixture set을 먼저 돈다.

1. `core-regression`
2. `planning-smoke`

정의 위치:

- `src/platform/evaluation_fixture_sets.py`

## 10. 장애 / 트러블슈팅 포인트

### 10.1 `TEMPORAL_ENABLED=false`로 worker가 바로 죽는 경우

조치:

```env
TEMPORAL_ENABLED=true
```

### 10.2 `gallery-dl: command not found`

조치:

1. conda env 안에서 `pip install -r requirements.txt` 확인
2. `which gallery-dl` 확인

### 10.3 `ffmpeg` 관련 에러

```bash
ffmpeg -version
```

### 10.4 GPU가 안 잡히는 경우

```bash
nvidia-smi
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.device_count())"
```

### 10.5 첫 요청이 유난히 느린 경우

원인:

1. YOLO / Whisper / EasyOCR / CLIP 모델 첫 다운로드
2. actor warmup
3. Python/conda 캐시 초기화

### 10.6 `project` worker가 느린 경우

조치:

1. `CUDA_VISIBLE_DEVICES`를 명시
2. `AI_GPU_IDS`, `AI_EXPERIMENT_GPU_IDS`를 다시 분리
3. 가능하면 host 자체를 분리

## 11. 추천 운영 체크리스트

배포 직후 확인:

1. `nvidia-smi` 정상
2. `ffmpeg -version` 정상
3. `gallery-dl --version` 정상
4. `.env` 로드 확인
5. `systemctl status` 또는 `ps -ef`로 worker 프로세스 확인
6. `journalctl -f` 또는 `tail -f`로 stdout 로그 확인
7. `project`면 Temporal UI에서 queue / workflow 확인
8. 첫 분석 이후 `temp/agent_sources/` 잔여 파일 과다 여부 확인

## 12. 한 문장 결론

운영 기준으로 보면 `project`는 `Temporal worker + Gemini/Vertex + GPU 분석 환경` 조합이다. 실시간 로그는 코드상 파일 로거가 아니라 stdout 중심이므로, GPU 서버에서 sudo가 없으면 `nohup + helper scripts + tail -F` 조합이 사실상 기본 운영안이다.
