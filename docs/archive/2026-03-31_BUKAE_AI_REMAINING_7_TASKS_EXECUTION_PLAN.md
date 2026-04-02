# BUKAE AI Remaining 7 Tasks Execution Plan (2026-03-31)

## 목적

오늘 작업 범위는 `bukae-ai`의 잔여 7개 과제를 운영 안전성을 해치지 않는 선에서 1차로 닫는 것이다.

## 오늘 작업 범위

1. 거대 파일 분해
2. 테스트 로그 노이즈 완화
3. downloader / GPU 분기 테스트 보강
4. 정적 품질 게이트 추가
5. category 확장 baseline 반영
6. QA payload 직접 노출 강화
7. artifact / storage 정책 반영

## 실행 체크리스트

- [x] 기존 오늘 계획서 제거 및 잔여 7개 과제 기준 새 계획서 작성
- [x] `runtime_logic.py`의 category / surface helper 추출
- [x] `agent/workflow.py`의 artifact publication helper 추출
- [x] 테스트 환경에서 RabbitMQ status/control 노이즈 완화
- [x] downloader 분기 helper 분리 및 회귀 테스트 추가
- [x] `ruff` / `mypy` / `coverage` 기준 파일 추가
- [x] category profile / required slots baseline 반영
- [x] generation boundary에 `generationQualityReview`, `generationScorecard`, `variantBundle`, `qaSurface`, `categoryProfile` 직접 노출
- [x] artifact manifest에 preview payload / publication policy 추가
- [x] 전체 테스트 재실행 및 결과 반영

## 과제별 세부 실행

### 1. 거대 파일 분해

- `src/platform/category_profiles.py`
  - category alias / label / required slot / QA focus를 중앙화
- `src/platform/runtime_surfaces.py`
  - planning surface, generation scorecard, production surface, QA surface를 별도 모듈화
- `src/agent/final_artifacts.py`
  - artifact write/upload/manifest 조립을 workflow에서 분리

### 2. 테스트 로그 노이즈 완화

- `STATUS_LOGGER_ENABLED` 설정 추가
- 테스트 bootstrap에서 status/control logger 비활성화
- Gemini 경고를 client 생성 시점이 아니라 실제 호출 시점으로 이동

### 3. downloader / GPU 분기 테스트 보강

- 플랫폼 감지 helper
- gallery-dl cookies resolution helper
- stdout / directory scan 기반 다운로드 파일 발견 helper
- YouTube / Instagram 라우팅 테스트
- `ffmpeg` fallback 테스트

### 4. 정적 품질 게이트 추가

- `pyproject.toml`
  - `ruff`
  - `mypy`
  - `coverage`

### 5. category 확장 baseline 반영

- canonical category profile 추가
- legacy alias(`TUTORIAL`, `VLOG`, `VENUE_PROMOTION`) 호환
- planning required slot을 category별로 다르게 계산
- planning / analysis / runtime label 변환 경로 통일

### 6. QA payload 직접 노출 강화

- planning 결과: `categoryProfile`
- generation 결과:
  - `generationQualityReview`
  - `generationScorecard`
  - `variantBundle`
  - `productionSurface`
  - `qaSurface`
  - `categoryProfile`

### 7. artifact / storage 정책 반영

- artifact manifest에 `artifact_policy` 추가
- manifest preview payload 분리
- workflow finalization에서 공통 publication helper 사용

## 오늘 반영 결과

1. category / surface / artifact publication 공용 helper 모듈 분리
2. downloader helper 추출 및 회귀 테스트 추가
3. generation boundary payload 직접 노출 강화
4. category baseline을 `PRODUCT_PROMOTION` 외 `REVIEW`, `INFORMATION_TUTORIAL`, `DAILY_VLOG`, `PERSONAL_BRANDING`, `EVENT_PROMOTION`, `ENTERTAINMENT`까지 확장
5. artifact manifest에 publication policy / preview payload 반영
6. `pyproject.toml` 기반 정적 품질 게이트 추가
7. 전체 테스트 통과

## 검증 결과

- 실행 명령:
  - `./venv/bin/python -m unittest discover -s tests`
- 결과:
  - `Ran 267 tests in 0.154s / OK (skipped=2)`

## 남은 리스크

1. GPU 실 benchmark E2E 평가는 아직 별도 실행이 필요하다.
2. heartbeat / failure classification 같은 Temporal hardening 후속은 아직 남아 있다.
3. 테스트 로그는 RabbitMQ 실패 노이즈는 줄었지만, 앱 레벨 `INFO` 로그는 여전히 많다.
