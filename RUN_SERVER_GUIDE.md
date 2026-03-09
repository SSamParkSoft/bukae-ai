# 🚀 [GPU Server] BUKAE AI 파이프라인 백그라운드 구동 가이드

> 최신 공유 GPU 서버 실행 기준은 [`SHARED_GPU_RUNBOOK.md`](/Users/sehyeon/bukae/bukae-ai/SHARED_GPU_RUNBOOK.md) 를 우선 참고하세요.

> **💡 아키텍처 현황 인지**
> 현재 Spring Boot 백엔드(`api-server`) 및 기존 Celery 워커(`worker`)는 모두 **GitHub Actions를 통해 AWS EC2 인스턴스에 배포되어 가동 중**입니다. 
> 따라서 본 가이드는 학부/연구실 공용 GPU 서버(RTX 2080 Ti 8장 탑재)에서 **오로지 신규 AI 코어 파이프라인(`bukae-ai`)만을 백그라운드로 24시간 가동시키기 위한 전용 매뉴얼**입니다.

---

## ⚙️ 1. 사전 환경 구성 (Conda 가상환경 & 모델 캐싱)

### 1.1 환경 변수 구성 (.env)
AWS 인프라와 로컬 딥러닝 팜을 엮기 위해 포트포워딩 환경 변수(.env)가 중요합니다.
`bukae-ai/.env` 파일을 작성하세요.
```env
# AWS 등 외부에 띄워진 RabbitMQ를 SSH 터널링 등으로 열어둔 포트 사용
# (단, EC2의 보안 그룹이나 서브넷 통신망에 맞게 맞춤 설정)
AMQP_URL=amqp://guest:guest@localhost:5672/

# AWS에 배포된 API 서버(api-server)의 Public IP 
# (에이전트 통신 및 웹훅 회신용)
API_SERVER_BASE_URL=http://<AWS_EC2_PUBLIC_IP>:8080

# Gemini API 및 Supabase (스토리지)
GEMINI_API_KEY=AIzaS...
SUPABASE_URL=https://...
SUPABASE_KEY=ey...
SUPABASE_BUCKET_NAME=bukae-agent-artifacts
```

### 1.2 Conda 패키지 설치 및 모델 권한 캐싱
GPU 서버 터미널에 접속하여 Conda를 이용해 격리된 파이썬 3.10 환경을 구성합니다.
```bash
# 1. AI 모듈 디렉토리 진입
cd ~/bukae/bukae-ai

# 2. Conda 가상환경 생성 (최초 1회)
conda create -n bukae_ai python=3.10 -y

# 3. 가상환경 활성화 (매 스크립트 실행 시 필수)
conda activate bukae_ai

# 4. 의존성 설치
pip install --upgrade pip
pip install -r requirements.txt
```

> **🔥 [중요] 최초 1회 모델 다운로드 (미리 캐싱하기)** 
> Faster-Whisper(`large-v3-turbo`)나 YOLOv8 모델은 최초 객체 생성 시 인터넷에서 파라미터(수 GB)를 다운받습니다. 이 때 파이프라인이 무한정 홀딩되어 타임아웃에 빠질 수 있으므로, 서버에 올린 직후 python 쉘을 켜서 모델을 수동으로 1회 로드해 캐싱을 완료해야 합니다.

---

## 🌟 2. 백그라운드 구동 명령어 (`nohup`)

API 서버는 이미 AWS에서 구동 중이므로 생략하고, 오직 **Ray 클러스터와 2개의 모듈 워커**만 백그라운드로 띄웁니다.

### ① 분산 GPU 처리를 위한 Ray 코어 기동 (필수)
GPU 8장의 VRAM 파티셔닝과 스케줄링을 통제하는 분산 런타임을 올립니다.
```bash
cd ~/bukae/bukae-ai
conda activate bukae_ai

# 1. 터미널이 끊겨도 죽지 않게 데몬으로 구동 (--head)
echo "Y" | ray start --head
```

### ② 소싱 ➡️ 13대 지표 분석 (YOLO, Whisper) ➡️ 첫 질문 생성 워커
AWS에서 발생한 영상을 가로채서 GPU에 쏟아붓는 메인 파이썬 엔진입니다.
```bash
cd ~/bukae/bukae-ai
conda activate bukae_ai

# 2. 메인 워커 실행 (로그는 worker_main.log)
nohup python -m src.worker.main > worker_main.log 2>&1 &
```

### ③ LangGraph 유저 인터뷰 수신 대기 컨슈머
에이전트가 Interrupt 된 뒤, 유저 답변이 돌아오면 그래프(Graph)를 재개(Resume) 하기 위한 컨슈머입니다.
```bash
cd ~/bukae/bukae-ai
conda activate bukae_ai

# 3. 유저 인터뷰 이벤트 리스너 (로그는 worker_interview.log)
nohup python -m src.worker.interview_consumer > worker_interview.log 2>&1 &
```

---

## 📡 3. 실시간 관제 로깅 (tail & watch)

파이썬 백그라운드 로그 파일 2개 및 시스템 통계를 띄워놓고 터미널 관제(Monitoring)를 진행합니다.

**✅ [탭 1] AI 메인 엔진 스트림 (소싱 / 다운로드 / 13대 지표)**
```bash
tail -f ~/bukae/bukae-ai/worker_main.log
```

**✅ [탭 2] 유저 인터뷰 수신 & LangGraph 최종 도출 가이드**
```bash
tail -f ~/bukae/bukae-ai/worker_interview.log
```

**✅ [탭 3] 다중 GPU 2080 Ti 부하/OOM 모니터링**
에이전트 파이프라인이 병렬로 2개 들어오더라도 8장의 GPU를 골고루 분산 점유하는지 감시합니다.
```bash
# 1초 주기로 메모리 현황 갱신
watch -n 1 nvidia-smi
```

---

## 🛑 4. 파이썬 파이프라인 재시작 및 종료 방법 (Kill)

Git Pull 후 코드 수정 내역을 운영에 즉각 반영하고자 할 때 기존 메모리에 뜬 데몬을 모두 날립니다.

```bash
# 1. 파이썬 워커 (main.py, interview_consumer.py) 일괄 사살
pkill -f "src.worker"

# 2. Ray 클러스터 초기화 및 다운
ray stop
```


pkill -f "src.worker"

ray stop


echo "Y" | ray start --head

nohup python -m src.worker.main > worker_main.log 2>&1 &

nohup python -m src.worker.interview_consumer > worker_interview.log 2>&1 &
