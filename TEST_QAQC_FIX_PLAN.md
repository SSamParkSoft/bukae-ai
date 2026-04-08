# BUKAE AI 테스트/QAQC 보완 계획

## 1. 기준

- 기준일: `2026-04-02`
- 현재 자동 검사 결과:
  - `./venv/bin/python -m unittest discover -s tests`
  - 결과는 개별 테스트 수치보다 `tests/` 전체 통과와 `skipped=3` 유지 여부를 우선 기준으로 본다.

현재 테스트는 active `project` / Temporal 경로 중심으로 다시 정리된 상태다. 레거시 workflow와 RabbitMQ worker 테스트를 제거하면서 기준선은 줄었지만, 현재 운영 경로와의 정합성은 더 좋아졌다.

## 2. 지금 테스트가 아쉬운 이유

### 2.1 핵심 오케스트레이션 파일이 너무 크다

현재 핵심 로직이 아래 파일에 많이 몰려 있다.

- `src/platform/workflows/project_workflow.py`

현재 상태 기준 참고 수치:

1. `src/platform/workflows/project_workflow.py`: `508`줄

이 파일은 테스트가 있더라도 다음 문제가 남는다.

1. 한 함수가 여러 책임을 동시에 가진다.
2. 작은 변경이 넓은 회귀를 만들기 쉽다.
3. 실패 원인을 테스트 이름만으로 빠르게 좁히기 어렵다.

## 2.2 외부 의존성 핵심부 대비 테스트가 얕은 곳이 있다

특히 아래 영역은 실제 운영 중요도에 비해 테스트가 더 필요하다.

1. LLM client의 route별 동작
2. Vertex AI 모드와 API key 모드 분기
3. downloader의 플랫폼별 분기
4. Ray 초기화와 GPU lane 제어
5. Temporal worker 진입 조건과 실패 경로

예를 들어 `tests/test_llm_client.py`는 현재 API key 미설정 예외 쪽 검증이 매우 얇게 들어가 있다.

## 2.3 테스트 실행 시 환경 경고와 로그 노이즈가 많다

현재 테스트 로그에는 아래 같은 운영성 노이즈가 보인다.

1. `GEMINI_API_KEY` 미설정 경고
2. RabbitMQ control/status 발송 실패 로그
3. 일부 fallback 경로 로그 다량 출력

이건 테스트 실패는 아니지만, 실제 실패 신호를 묻히게 만든다.

## 2.4 운영 스크립트와 activity payload 경계에 회귀 위험이 있다

최근 GPU 서버 기준으로 아래 두 종류의 운영성 이슈가 확인됐다.

1. Temporal server PID 파일이 유실되면 helper script가 실제 실행 중인 server를 감지하지 못하고 `address already in use`를 낸다.
2. Temporal worker가 중복 실행되면 stale 코드가 workflow task를 잡아 예전 필드 스키마와 충돌할 수 있다.
3. benchmark activity 응답 안에 `numpy.float32` 같은 값이 섞이면 Temporal payload 직렬화가 실패한다.

즉, 현재 QA는 business logic뿐 아니라 runtime control script와 JSON-safe payload 경계도 같이 봐야 한다.

## 2.5 정적 분석 게이트가 없다

현재 저장소에는 아래 품질 게이트가 보이지 않는다.

1. `ruff`
2. `mypy`
3. `pytest/unittest coverage threshold`
4. import/style/lint 자동화

즉, 런타임 테스트는 통과해도 정적 품질 저하를 초기에 막는 장치가 약하다.

## 3. 우선순위 높은 수정 작업

### P1. 거대 파일 분해 후 테스트 단위를 더 잘게 나누기

우선 대상:

1. `src/agent/workflow.py`
2. `src/platform/workflows/project_workflow.py`의 추가 경량화

권장 방향:

1. benchmark/planning/generation helper를 별도 모듈로 분리
2. workflow state transition helper를 순수 함수로 분리
3. 분리된 함수마다 focused unit test 추가

완료 기준:

1. 핵심 오케스트레이션 파일 길이를 줄인다.
2. 상태 전이 테스트가 “기능별 파일” 기준으로 분리된다.

현재 반영:

1. `src/platform/category_profiles.py`
2. `src/platform/runtime_surfaces.py`
3. `src/agent/final_artifacts.py`
4. `src/platform/benchmark_runtime.py`
5. `src/platform/planning_runtime_bridge.py`
6. `src/platform/generation_runtime.py`
7. `src/platform/workflows/workflow_steps.py`
8. `src/agent/planning_schema_support.py`
9. `src/agent/planning_schema_blueprints.py`
10. `src/agent/planning_schema_strategy.py`
11. `src/agent/planning_schema_interactions.py`
12. `src/agent/planning_schema_briefing.py`
13. `src/agent/planning_schema_assembler.py`
14. `src/agent/planning_schema_runtime.py`
15. `tests/test_project_workflow_steps.py`
16. `tests/test_planning_schema_strategy_module.py`
17. `tests/test_planning_schema_interactions_module.py`
18. `tests/test_planning_schema_briefing_module.py`
19. `tests/test_planning_schema_runtime_module.py`
20. `src/platform/evaluation_fixture_sets.py`
21. `tests/test_evaluation_fixture_sets.py`
22. RabbitMQ source / analysis worker 제거
23. legacy `src.agent.workflow` 체인 제거

완료 여부 기록:

1. `[완료]` `src/platform/runtime_logic.py` benchmark / planning / generation 축 분리
2. `[완료]` `src/agent/planning_schema.py` 다중 모듈 분리와 모듈별 테스트 추가
3. `[완료]` `src/platform/workflows/project_workflow.py` signal failure context와 planning signal helper 정리
4. `[완료]` fixture 기반 eval set과 focused test 추가
5. `[완료]` RabbitMQ source / analysis worker 제거
6. `[완료]` legacy `src.agent.workflow` 체인 제거

후속 잔여:

1. `src/platform/workflows/project_workflow.py` projection 연동 관측성 확장
2. active 경로 기준 외부 의존성 mock 표준화

### P1. LLM 경계 테스트 강화

추가할 테스트:

1. Vertex AI enabled 시 client 생성
2. route별 모델 선택(`fast`, `quality`, `review`)
3. prompt YAML 로딩 실패 fallback
4. structured JSON parsing 실패 경로
5. grounding 실패 시 빈 문자열 fallback

완료 기준:

1. `GeminiClient`의 주요 분기마다 테스트가 있다.
2. env 조합이 바뀌어도 동작 계약이 테스트로 고정된다.

### P1. 외부 의존성 mock 표준화

대상:

1. RabbitMQ
2. Supabase
3. Gemini/Vertex
4. Ray
5. downloader subprocess

권장 방향:

1. 테스트용 공통 fixture/helper 도입
2. patch 지점을 일관되게 정리
3. 테스트 중 실제 네트워크/실제 GPU 접근을 완전히 차단

완료 기준:

1. 테스트 로그에서 외부 연결 경고가 거의 사라진다.
2. 테스트가 환경 차이에 덜 흔들린다.

### P2. downloader/GPU 경로 회귀 테스트 보강

추가할 테스트:

1. Instagram -> `gallery-dl`
2. TikTok -> `gallery-dl`
3. 기타 플랫폼 -> `yt-dlp`
4. 쿠키 파일 존재/부재 분기
5. `ffmpeg` 정규화 실패 시 fallback
6. `analysis_worker_mode`별 queue/gpu 선택

완료 기준:

1. 운영 장애가 잦은 다운로드/GPU 분기가 테스트로 고정된다.

현재 반영:

1. 플랫폼 감지 / cookies / gallery-dl 탐색 / yt-dlp / ffmpeg fallback 테스트 추가

### P2. 테스트 로그 정리

권장 방향:

1. 테스트 전용 settings fixture 추가
2. logger level을 테스트에서 낮추거나 캡처
3. 불필요한 warning 발생 지점을 mock으로 정리

완료 기준:

1. 실패 로그가 의미 있는 것만 남는다.

현재 반영:

1. test bootstrap에서 status/control logger 비활성화
2. Gemini API key 경고를 실제 호출 시점으로 이동

### P3. 정적 분석/커버리지 게이트 추가

권장 도구:

1. `ruff`
2. `mypy`
3. `coverage.py`

권장 기준:

1. 변경 파일 lint 100% 통과
2. 핵심 모듈 coverage 하한선 설정

현재 반영:

1. `pyproject.toml`에 `ruff`, `mypy`, `coverage` 기준 추가

## 4. 추천 실행 순서

1. `workflow.py` interview state machine 추가 분리
2. `GeminiClient` 테스트 강화
3. runtime control script 회귀 체크 추가
4. downloader/Ray mock fixture 공통화
5. 로그 노이즈 제거
6. lint/type/coverage 게이트 추가

## 5. 완료 판단 기준

아래가 되면 테스트 품질이 한 단계 올라갔다고 볼 수 있다.

1. 테스트 통과뿐 아니라 로그도 조용하다.
2. 핵심 orchestration 변경 시 좁은 단위 테스트에서 먼저 잡힌다.
3. 외부 서비스 없이도 안정적으로 회귀 테스트가 돈다.
4. PR 단계에서 lint/type/coverage가 자동으로 막아준다.

## 6. 한 문장 요약

`bukae-ai`는 지금 테스트 양은 충분히 좋지만, 핵심 로직이 너무 큰 파일에 몰려 있어서 "지금은 통과해도 앞으로는 불안해질 수 있는 구조"다. 다음 단계는 테스트 수를 늘리기보다, 핵심 경계를 더 잘게 나누고 외부 의존성을 더 완전히 고립시키는 것이다.
