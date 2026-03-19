# BUKAE `Project` DB 스키마 기준서

## 1. 문서 목적

이 문서는 현재 MVP에서 `Project` 플로우가 사용하는 DB 구조를 정리한다.

이 문서의 목표는 아래다.

1. 어떤 테이블이 제품 상태의 기준인지 명확히 한다.
2. 어떤 테이블이 projection인지 구분한다.
3. 현재 구현과 목표 저장 구조가 다른 부분을 숨기지 않는다.

범위:

- `project` 관련 테이블
- projection / read model
- 핵심 무결성 규칙

비범위:

- `studio_jobs`
- `studio` 관련 MQ / Celery 파이프라인

## 2. 현재 기준 원칙

1. 최상위 제품 엔터티는 `Project`다.
2. generation은 승인된 `BriefVersion`에서만 시작한다.
3. benchmark 분석은 독립 아티팩트로 저장한다.
4. 제품 상태와 실행 상태는 분리한다.
5. UI는 projection을 읽는다.
6. 중요한 조회 축은 JSONB 안에만 묻지 않는다.
7. benchmark URL 제출 이력의 canonical 기준은 `benchmark_submissions`다.

## 3. benchmark URL ownership

현재 문서 기준 ownership은 아래처럼 고정한다.

- `benchmark_submissions.source_url`, `normalized_source_url`이 유저 제출 benchmark URL의 canonical 기록이다.
- `projects.benchmark_url`은 프로젝트 헤더 / 최신 상태 표시를 위한 snapshot 성격으로 본다.
- workflow start input은 benchmark URL을 직접 소유하지 않으며, benchmark 제출은 별도 signal과 submission record를 통해 반영된다.

## 4. 테이블 분류

### 4.1 Write model

- `projects`
- `benchmark_submissions`
- `benchmark_analyses`
- `reference_selections`
- `intake_submissions`
- `product_fact_sheets`
- `planning_sessions`
- `planning_messages`
- `brief_versions`
- `generation_requests`
- `generated_artifacts`
- `project_events`

### 4.2 Projection / read model

- `project_views`
- `benchmark_analysis_views`
- `planning_views`
- `brief_views`
- `generation_views`

## 5. 핵심 테이블

### 5.1 `projects`

역할:

- `Project` 플로우의 루트
- 소유권 / 현재 상태 / 현재 단계 기준
- active workflow / brief 포인터 저장
- 최신 benchmark 표시용 snapshot 필드 보유 가능

핵심 컬럼:

- `project_id`
- `user_id`
- `status`
- `current_step`
- `category`
- `title`
- `benchmark_url`
- `active_brief_version_id`
- `active_workflow_id`
- `active_run_id`
- `last_error_code`
- `last_error_message`
- `created_at`
- `updated_at`

주의:

- `benchmark_url`은 이 문서 기준 canonical benchmark 제출 기록이 아니다.
- 유저가 실제로 어떤 URL을 제출했는지, 어떤 정규화 결과가 저장됐는지는 `benchmark_submissions`를 먼저 본다.

### 5.2 `benchmark_submissions`

역할:

- 유저가 제출한 benchmark URL 기록
- URL 정규화 결과와 플랫폼 타입 저장
- benchmark URL ownership의 canonical source

핵심 컬럼:

- `benchmark_submission_id`
- `project_id`
- `source_url`
- `normalized_source_url`
- `platform_type`
- `status`
- `requested_reference_points`

### 5.3 `benchmark_analyses`

역할:

- benchmark 분석 결과의 주 저장소
- planning / generation 입력의 근거 데이터

핵심 컬럼:

- `benchmark_analysis_id`
- `project_id`
- `benchmark_submission_id`
- `analysis_version`
- `status`
- `video_type_guess`
- `hook_summary`
- `edit_pace`
- `benchmark_profile`
- `benchmark_dna`
- `risk_report`
- `analysis_raw_payload`
- `completed_at`

### 5.4 `reference_selections`

역할:

- 유저가 benchmark에서 실제로 참고할 요소를 고른 결과

핵심 컬럼:

- `reference_selection_id`
- `project_id`
- `benchmark_analysis_id`
- `selected_dimensions`
- `selection_notes`

### 5.5 `intake_submissions`

역할:

- 카테고리별 form 원문과 정규화 결과 저장

핵심 컬럼:

- `intake_submission_id`
- `project_id`
- `category`
- `version_no`
- `status`
- `raw_form_payload`
- `normalized_form_payload`

### 5.6 `product_fact_sheets`

역할:

- planning / generation이 읽는 정규화된 fact sheet 저장

핵심 컬럼:

- `product_fact_sheet_id`
- `project_id`
- `intake_submission_id`
- `category`
- `fact_sheet_payload`

### 5.7 `planning_sessions`

역할:

- planning 라이프사이클 관리
- planning mode / summary / 상태 유지

핵심 컬럼:

- `planning_session_id`
- `project_id`
- `status`
- `planning_mode`
- `agent_state_ref`
- `latest_summary`
- `turn_count`

### 5.8 `planning_messages`

역할:

- planning 대화 이력 저장
- Planning Agent canonical 메시지 의미를 DB에 보존

핵심 컬럼:

- `planning_message_id`
- `planning_session_id`
- `project_id`
- `role`
- `message_type`
- `content`
- `payload`

주의:

- DB 필드 기준 표현은 `message_type`이다.
- 외부 API / workflow boundary에서 `messageType`를 쓰더라도, 같은 의미를 저장할 때는 이 테이블 기준으로 정리한다.

### 5.9 `brief_versions`

역할:

- generation의 유일한 기준 계약
- approval / supersede / 비교의 기준

핵심 컬럼:

- `brief_version_id`
- `project_id`
- `planning_session_id`
- `version_no`
- `status`
- `source_type`
- `title`
- `project_brief`
- `adaptation_rules`
- `risk_report`
- `planning_summary`
- `approved_by`
- `approved_at`
- `superseded_by_brief_version_id`

### 5.10 `generation_requests`

역할:

- generation 실행 단위
- 어떤 brief에서 어떤 생성이 발생했는지 기록

핵심 컬럼:

- `generation_request_id`
- `project_id`
- `brief_version_id`
- `status`
- `generation_mode`
- `variant_count`
- `prompt_bundle_version`
- `model_route_version`
- `started_at`
- `completed_at`
- `failed_at`
- `last_error_code`
- `last_error_message`

### 5.11 `generated_artifacts`

역할:

- generation 결과물 메타데이터 저장

핵심 컬럼:

- `generated_artifact_id`
- `generation_request_id`
- `project_id`
- `artifact_type`
- `artifact_version`
- `storage_key`
- `public_url`
- `content_checksum`
- `metadata`

현재 구현 주의:

- 목표는 object storage 중심이지만, 현재 일부 guide / script 본문이 `metadata.content`에 함께 저장된다.
- 따라서 이 테이블은 “메타데이터만 저장”이라고 단정하지 않는다.

### 5.12 `project_events`

역할:

- 프로젝트 타임라인 / 감사 기록

핵심 컬럼:

- `project_event_id`
- `project_id`
- `event_type`
- `event_summary`
- `payload`
- `created_at`

## 6. Projection 테이블

### 6.1 `project_views`

역할:

- 프로젝트 헤더 / 목록 화면

주요 필드:

- `status`
- `current_step`
- `category`
- `brief_status`
- `generation_status`
- `last_summary`

### 6.2 `benchmark_analysis_views`

역할:

- benchmark 결과 화면

주요 필드:

- `video_type_guess`
- `hook_summary`
- `edit_pace`
- `subtitle_style_summary`
- `narration_style_summary`
- `adaptable_elements`
- `do_not_copy_elements`

### 6.3 `planning_views`

역할:

- planning 패널 조회

주요 필드:

- `planning_status`
- `latest_summary`
- `candidate_angles`
- `decision_cards`
- `clarifying_questions`

### 6.4 `brief_views`

역할:

- brief review 화면

주요 필드:

- `brief_status`
- `brief_summary`
- `hook_direction`
- `target_summary`
- `cta_summary`
- `risk_summary`

### 6.5 `generation_views`

역할:

- generation 진행 / 결과 화면

주요 필드:

- `generation_status`
- `guide_url`
- `script_url`
- `artifact_manifest`
- `last_error_message`

## 7. 핵심 무결성 규칙

1. `generation_requests.brief_version_id`는 승인된 `BriefVersion`만 참조해야 한다.
2. `brief_versions.version_no`는 프로젝트 내에서 증가해야 한다.
3. `intake_submissions.version_no`도 프로젝트 내에서 증가해야 한다.
4. `projects.active_brief_version_id`는 같은 프로젝트 소속 브리프여야 한다.
5. generation 완료 전에는 project status가 `COMPLETED`가 되면 안 된다.
6. `projects.benchmark_url`이 존재하더라도 benchmark 제출 이력의 기준 판단은 `benchmark_submissions`를 우선한다.

## 8. 현재 구현 메모

### 8.1 이미 반영된 것

- core 테이블 migration
- projection 테이블 migration
- audit 테이블 migration
- `Project`, `BriefVersion`, `GenerationRequest` 등 주요 JPA 엔터티
- `project` API 최소 구현

### 8.2 아직 정리 중인 것

- artifact의 object storage publication 정리
- generation 결과 저장 구조의 운영형 고도화
- 일부 상태 전이와 workflow 실행 사이의 더 강한 원자성

## 9. 인덱스 우선순위

MVP에서 중요한 조회 패턴은 아래다.

1. 유저의 최근 프로젝트 목록
2. 특정 프로젝트의 현재 상태
3. 특정 프로젝트의 최신 benchmark 분석
4. 특정 프로젝트의 최신 brief
5. 특정 프로젝트의 최신 generation 결과
6. 특정 planning session의 메시지 이력

따라서 아래 인덱스는 유지 우선순위가 높다.

- `projects(user_id, updated_at)`
- `projects(active_workflow_id)`
- `benchmark_analyses(project_id, completed_at)`
- `brief_versions(project_id, version_no)`
- `generation_requests(project_id, created_at)`
- `planning_messages(planning_session_id, created_at)`

## 10. 이번 MVP에서 기억할 것

1. DB의 기준 범위는 `project` 플로우다.
2. `studio_jobs`와 섞지 않는다.
3. projection은 캐시 / 조회 모델이고 source of truth가 아니다.
4. `BriefVersion`이 generation의 계약이다.
5. 현재 artifact 저장 방식은 목표 구조로 가는 과도기임을 문서에 남긴다.
6. benchmark URL의 canonical ownership은 `benchmark_submissions`에 둔다.
