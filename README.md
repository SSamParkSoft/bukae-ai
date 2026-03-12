# BUKAE AI

`bukae-ai`는 벤치마크 숏폼을 분석하고, 필요한 경우 사용자 인터뷰를 거쳐 촬영 가이드와 스크립트를 생성하는 GPU 워커입니다.

## 역할

- 벤치마크 영상 다운로드와 정규화
- 비전, 오디오, OCR 기반 skeleton 분석
- 상품 정보 수집과 사실 추출
- 인터뷰 기반 creative brief 보강
- claim safety, person identity hint, brand persona 반영
- 최종 `guide.json`, `script.md` 생성 후 상태 이벤트 발행

## 런타임 흐름

### 1. Source worker

- RabbitMQ `agent.source.queue` 소비
- 벤치마크 영상 다운로드
- 스토리지 업로드
- 분석 워크플로 시작

엔트리포인트:

- `src/worker/main.py`
- `src/pipeline/sourcing_task.py`

### 2. Analysis pipeline

- scene / object / OCR / STT / VAD / Gemini vision 조합
- skeleton payload 구성
- 중간 상태를 RabbitMQ status event로 전송

핵심 파일:

- `src/pipeline/analysis_orchestrator.py`
- `src/pipeline/analysis_vision_task.py`
- `src/pipeline/analysis_audio_ocr_task.py`

### 3. Agent workflow

- Spring snapshot 기반 stateless resume
- 부족한 정보가 있으면 인터뷰 질문 생성
- product facts, safety, review를 통과하면 가이드/스크립트 생성

핵심 파일:

- `src/agent/workflow.py`
- `src/agent/nodes/`
- `src/agent/prompts/`

### 4. Interview resume worker

- 사용자 답변 수신
- state snapshot을 hydrate해서 다음 노드부터 재개

엔트리포인트:

- `src/worker/interview_consumer.py`

## 디렉터리 구조

- `src/engine`
  - vision / audio / nlp 분석 엔진
- `src/pipeline`
  - 다운로드, 분석 orchestration, 저장소 연동
- `src/agent`
  - 인터뷰 정책, 생성 노드, 프롬프트, eval
- `src/worker`
  - RabbitMQ consumer entrypoint
- `src/utils`
  - settings, status payload, runtime lock, logging
- `scripts`
  - 워커 실행 스크립트
- `tests`
  - 회귀 테스트

## 요구 환경

- Python 3.11 권장
- CUDA 12.4 계열 GPU 환경 권장
- RabbitMQ
- Supabase Storage
- Gemini API 또는 Vertex AI 설정

주요 의존성:

- Ray
- Pika
- PyTorch
- vLLM
- Ultralytics
- OpenCV / PySceneDetect
- EasyOCR
- faster-whisper
- google-genai

## 설치

작업 디렉터리: `bukae-ai`

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 실행

### Source worker

```bash
./scripts/run_source_worker.sh
```

### Analysis worker

```bash
./scripts/run_analysis_worker.sh
```

### Interview worker

```bash
./scripts/run_interview_worker.sh
```

## 테스트

작업 디렉터리: `bukae-ai`

```bash
./venv/bin/python -m unittest discover -s tests
```

필요 시 개별 테스트:

```bash
./venv/bin/python -m unittest tests.test_workflow
```

## 필수 환경 변수

- `AMQP_URL`
- `SUPABASE_URL`
- `SUPABASE_KEY`
- `SUPABASE_BUCKET_NAME`
- `API_SERVER_BASE_URL`
- `GEMINI_API_KEY` 또는 Vertex AI 관련 설정

자주 쓰는 선택 변수:

- `INSTAGRAM_COOKIES_FILE`
- `TIKTOK_COOKIES_FILE`
- `AI_GPU_IDS`
- `AI_EXPERIMENT_GPU_IDS`
- `ANALYSIS_WORKER_MODE`

실제 필드 정의는 `src/utils/settings.py`를 기준으로 봅니다.

## 운영 메모

- 이 저장소는 결과를 직접 사용자에게 서빙하지 않습니다. 상태 이벤트와 artifact URL을 API 서버에 넘깁니다.
- 인터뷰 재개는 로컬 checkpoint보다 Spring snapshot을 우선합니다.
- Instagram/TikTok 다운로드 제한이 걸리면 `INSTAGRAM_COOKIES_GUIDE.md`를 참고합니다.
