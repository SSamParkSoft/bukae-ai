# BUKAE AI

`bukae-ai`는 일반 레퍼런스 분석, reference ideation, 레퍼런스 템플릿 준비와 guide/script generation을 실행하는 Python AI worker 저장소다. 옛 프로젝트 benchmark·PT1/PT2 질문·brief 승인/수정 실행은 제거했다.

루트 문서는 진입점만 유지한다. 상세 아키텍처, 제품 플로우, 운영 가이드, 완료/보류 계획은 `docs/` 아래 canonical 문서를 기준으로 본다.

## 먼저 읽을 문서

1. [docs/index.md](/Users/sehyeon/bukae/bukae-ai/docs/index.md)
   - 전체 문서 맵
2. [ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/ARCHITECTURE.md)
   - 런타임 경계 요약
3. [docs/architecture/project-service-onboarding.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/project-service-onboarding.md)
   - project 플로우 온보딩
4. [docs/architecture/temporal-workflow-spec.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/temporal-workflow-spec.md)
   - workflow start / signal / activity 계약
5. [docs/architecture/ai-backend-contracts.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/ai-backend-contracts.md)
   - backend와 AI worker 사이의 계약
6. [docs/operations/gpu-server-deployment.md](/Users/sehyeon/bukae/bukae-ai/docs/operations/gpu-server-deployment.md)
   - GPU 서버 배포와 운영

## 디렉터리 요약

- `src/platform`
  - Temporal worker, workflow, activity, runtime orchestration
- `src/platform/benchmark`
  - 일반분석이 공유하는 Gemini direct 분석 runtime
- `src/platform/planning`
  - template finalize가 재사용하는 planner와 slot readiness (질문 엔진은 제거)
- `src/platform/generation`
  - guide/script generation runtime
- `src/domain`
  - category, slot, label 같은 공유 제품 도메인 규칙
- `src/agent`
  - LLM client, planning schema, prompt support
- `tests`
  - Python 회귀 테스트

## 실행

작업 디렉터리: `bukae-ai`

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Temporal worker:

```bash
./scripts/run_temporal_worker.sh
```

## GPU 서버 Git 인증

GPU 서버 `/home/bukae/bukae-ai`는 GitHub HTTPS 비밀번호 인증을 쓰지 않는다.

- GitHub deploy key title: `bukae-ai-gpu-deploy`
- GitHub deploy key permission: read-only
- GPU 서버 SSH host alias: `github.com-bukae-ai`
- GPU 서버 origin: `git@github.com-bukae-ai:SSamParkSoft/bukae-ai.git`
- 확인된 deploy key fingerprint: `SHA256:ePmmUuRtv7ZH2NAvVwIXsiBX+HQny/pVeyqgnR8OTNQ`
- 확인일: 2026-05-11

GPU 서버에서 인증 확인:

```bash
ssh -T git@github.com-bukae-ai
```

정상이라면 GitHub가 shell access를 제공하지 않는다는 이유로 exit code는 1일 수 있지만,
`Hi SSamParkSoft/bukae-ai! You've successfully authenticated` 메시지가 나오면 인증은 성공이다.

GPU 서버에서 최신 main 확인:

```bash
cd /home/bukae/bukae-ai
git fetch origin main
git rev-parse --short HEAD
git rev-parse --short origin/main
```

## 로컬 변경의 GPU 서버 반영 규칙

`bukae-ai` 변경은 로컬 저장소에서 commit/push 한 뒤 GPU 서버에서 pull 받는 방식을 기본으로 한다.
Codex가 `bukae-ai` 코드를 수정했고 사용자가 별도로 막지 않았다면 아래 흐름까지 책임지고 수행한다.

```bash
# local
cd /Users/sehyeon/bukae/bukae-ai
git status --short
git add <changed-files>
git commit -m "<message>"
git push

# GPU server
ssh bukae-gpu 'cd /home/bukae/bukae-ai && git pull'
```

GPU 서버의 `.env`, cookie 파일, 로그, temp 산출물은 서버 로컬 런타임 상태다.
명시 요청이 없는 한 scp나 수동 덮어쓰기로 배포하지 않고 git 기반 동기화만 사용한다.

Python 테스트:

```bash
./venv/bin/python -m unittest discover -s tests
```

## 검증 기준

문서와 계약을 바꿨다면 아래를 우선 확인한다.

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python scripts/check_runtime_contracts.py
```

변경 범위에 따라 관련 unit test를 추가로 실행한다. 로컬에서는 provider 호출을 mock한 회귀 테스트를 사용한다. `fixture://...` project benchmark 실행은 제거됐다. 배포 전에는 폐기 경로의 진행 중 Temporal history를 확인해야 하며, 이 변경은 과거 실행 history의 replay 호환을 보장하지 않는다.
