# Planning Temporal Boundary Simplification

Status: completed
Closed at: 2026-05-12
Completion note: Spring now treats `planning_workspace_entered` as a lightweight planning event and the workflow docs reflect the boundary.

## 배경

현재 planning 구간은 작은 UI 이벤트까지 Temporal workflow로 들어갈 수 있다.

- `slot_answer`: 이미 Spring에서 저장만 하고 Temporal signal을 생략한다.
- `planning_workspace_entered`: 화면 진입 이벤트인데도 Temporal AI activity를 깨운다.
- `free_text` / `revision_note`: pt.2 답변 또는 수정 요청으로 들어오며 detail-gap LLM을 실행한다.
- `finalize_planning`: 최종 기획안 / brief / blueprint를 만드는 heavy planning trigger다.

이 구조는 workflow 내구성은 좋지만, UX 관점에서는 다음 문제가 생긴다.

- PT1 질문 저장 후 PT2 진입에서 다시 AI activity가 실행되어 대기 시간이 생긴다.
- PT2 진입 직후 기존 PT1 `clarifyingQuestions`가 남아 있으면 프론트에서 같은 질문처럼 보일 수 있다.
- 최종 생성 전 단계에서 너무 많은 중간 projection 갱신이 발생한다.
- generation 단계에서도 reviewer / repair loop가 기본으로 켜져 있어 최종 대본 생성 시간이 길어진다.

## 목표

프론트 계약은 유지하고 Spring과 Temporal 사이의 책임만 조정한다.

1. Temporal은 긴 작업만 담당한다.
   - benchmark analysis
   - intake 이후 PT1 질문 생성
   - `finalize_planning`
   - generation
2. Spring은 짧은 planning 이벤트를 즉시 저장하고 projection을 정리한다.
   - PT1 `slot_answer`
   - `planning_workspace_entered`
3. PT2 진입 시 기존 PT1 질문이 다시 노출되지 않도록 `clarifyingQuestions=[]`, `ready_to_finalize=true` surface를 만든다.
4. generation 기본 경로는 deterministic renderer 중심으로 줄이고 reviewer / repair loop는 opt-in으로 둔다.

## 변경 방침

### 1. `planning_workspace_entered`

기존:

- 메시지 저장
- session을 `DRAFTING`으로 변경
- ProjectView pending summary 갱신
- Temporal `submitPlanningMessage` signal dispatch
- AI worker가 detail-gap 평가 후 결과 저장

변경:

- 메시지 저장
- session turn count 증가
- session mode를 `detail_interview`로 갱신
- session status는 `WAITING_FOR_USER`로 유지
- 기존 PlanningView의 PT1 질문 목록을 비운다.
- `planningArtifacts.ready_to_finalize=true`
- `planningArtifacts.planning_surface.ready_to_finalize=true`
- `planningArtifacts.detail_gap_state.is_sufficient=true`
- Temporal signal은 보내지 않는다.

이 변경은 “PT2를 완전히 제거”한다는 뜻이 아니다. MVP에서는 PT1에서 필수 맥락을 충분히 받는 방향으로 두고, PT2 detail-gap은 별도 lightweight executor를 붙일 때 다시 활성화한다.

### 2. `finalize_planning`

변경 없음.

- 프론트는 동일하게 `POST /planning/messages`에 `messageType=finalize_planning`을 보낸다.
- Spring은 중복 finalize dispatch를 막는다.
- Temporal은 이 메시지에서만 heavy planning을 1회 실행한다.

### 3. PT2 free text / revision note

이번 1차 구현에서는 기존 Temporal 경로를 유지한다.

사유:

- Spring에는 LLM readiness evaluator가 없다.
- 지금 바로 `free_text`까지 Spring-only로 바꾸면 다음 질문 생성 능력이 사라진다.
- 우선 가장 빈번한 낭비 이벤트인 `planning_workspace_entered`를 제거하고, 이후 FastAPI/Spring lightweight executor를 별도 작업으로 분리한다.

### 4. generation 시간 단축

기본값을 바꾼다.

- generation LLM quality loop removed; generation uses deterministic runtime artifacts.

즉, generation은 deterministic renderer / validation 중심으로 빠르게 끝낸다. 품질 polishing이 필요하면 별도 작업으로 새 경량 경로를 설계한다.

## 구현 대상

### backend

- `ProjectPlanningService`
  - `planning_workspace_entered` helper 추가
  - workspace entered 메시지는 Temporal signal 없이 저장
  - PlanningView를 finalize-ready surface로 정리
- `ProjectPlanningServiceTest`
  - workspace entered가 Temporal을 호출하지 않는지 검증
  - `clarifyingQuestions`가 비워지는지 검증
  - `ready_to_finalize=true`가 내려오는지 검증

### ai

- `settings.py`
  - generation LLM polishing 기본값 off
  - reviewer repair loop 기본값 0

### docs

- workflow lifecycle 문서에서 `planning_workspace_entered`가 Temporal detail loop를 실행한다는 표현 제거
- PT2 API 문서에서 workspace entered는 메시지 저장 / finalize-ready projection 정리로 설명

## 검증 계획

### backend

```bash
cd /Users/sehyeon/bukae/bukae-backend/api-server
./gradlew test --tests com.java.bukae.project.service.ProjectPlanningServiceTest
```

### ai

```bash
cd /Users/sehyeon/bukae/bukae-ai
./venv/bin/python -m unittest discover -s tests
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python scripts/check_runtime_contracts.py
```

## 배포 메모

- Spring API 재배포가 필요하다.
- AI worker는 `settings.py` 기본값 변경을 반영하려면 재시작이 필요하다.
- 운영 `.env` 또는 GitHub Secrets에 예전 `GENERATION_LLM_ENABLED`, `REVIEWER_REPAIR_LOOP_MAX`가 남아 있어도 현재 worker 설정에서는 무시된다.
