# 🗂 BUKAE Phase 2 — 노션 칸반 태스크 목록

> 각 태스크는 노션 칸반 카드 1장에 해당합니다.
> 컬럼 구성 제안: `📋 백로그` | `🔨 진행 중` | `🔍 리뷰 중` | `✅ 완료`

---

## 🏷 에픽 레이블 정의

| 레이블 | 설명 |
|---|---|
| `[Epic A] 인프라` | DB 스키마, Spring 엔티티/서비스, MQ 설정 |
| `[Epic B] AI 분석` | bukae-ai 편집 플랜 산출 파이프라인 |
| `[Epic C] Worker 연동` | bukae-worker FFmpeg 인코딩 연결 |
| `[Epic D] 프론트` | 클라이언트 UI 및 SSE 연동 |

---

## 📋 Epic A — 인프라 & Spring 백엔드

---

### A-1. `agent_jobs` 테이블 skeleton_data 컬럼 추가

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: `agent_jobs` 테이블에 `skeleton_data jsonb` 컬럼을 추가합니다. Phase 2의 AI 편집 분석 시 매번 Supabase CDN에서 Skeleton JSON을 fetch하는 대신, PostgreSQL에서 직접 조회할 수 있도록 합니다.
- **완료 조건**: Flyway 마이그레이션 스크립트 작성 및 적용 완료

---

### A-2. AgentJob 엔티티 skeletonData 필드 추가

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: `AgentJob.java`에 `@JdbcTypeCode(SqlTypes.JSON)` 어노테이션으로 `skeletonData` 필드를 추가합니다. Lombok Setter 설정 및 기존 빌더 패턴과의 호환성을 유지합니다.
- **완료 조건**: 컴파일 오류 없음, 기존 테스트 통과

---

### A-3. AgentLogListener에서 Skeleton 원본 JSON DB 저장 로직 추가

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: `AgentLogListener.consumeStatusLog()`에서 `ANALYZING` 단계 + `skeletonUrl` 수신 시, Python 측에서 skeleton raw JSON도 함께 MQ 페이로드에 담아 보내도록 처리하고 DB에 저장합니다. `AgentService.updateJobResult()`에 파라미터 확장 필요.
- **완료 조건**: `agentJob.skeletonData`에 JSON 원본 값이 저장됨 확인

---

### A-4. bukae-ai status_logger에 skeleton raw JSON 페이로드 포함

- **레이블**: `[Epic A] 인프라` · `Python`
- **내용**: `analysis_orchestrator.py`에서 `ANALYZING` 단계 MQ 발행 시 `skeletonUrl`과 함께 `skeletonData`(dict 원본)를 페이로드에 추가하여 Spring이 직접 DB에 저장할 수 있도록 합니다.
- **완료 조건**: Spring 수신 후 DB 저장 E2E 확인

---

### A-5. `edit_jobs` 테이블 신규 생성 (DDL + Flyway)

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: 자동 편집 작업을 추적하는 `edit_jobs` 테이블을 생성합니다. 컬럼: `id(uuid)`, `agentJobId(FK)`, `userId`, `status(enum)`, `userVideoUrl`, `editPlanUrl`, `resultVideoUrl`, `resultData(jsonb)`, `errorMessage`, `createdAt`, `updatedAt`
- **완료 조건**: Flyway 마이그레이션 정상 적용 확인

---

### A-6. EditJob JPA 엔티티 및 Repository 구현

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: `EditJob.java` 엔티티를 `AgentJob` 패턴 그대로 작성합니다. `EditJobStatus` enum(`PENDING`, `ANALYZING`, `WAITING_CONFIRM`, `ENCODING`, `COMPLETED`, `FAILED`), `EditJobRepository` JPA 인터페이스 구현.
- **완료 조건**: 컴파일 오류 없음

---

### A-7. EditJobService — createEditJob() 구현

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: 유저 영상 URL + 기존 `agentJobId`를 받아 `edit_jobs`에 `PENDING` 상태로 저장하고, MQ(`edit.analyze.queue`)로 분석 요청을 발행하는 서비스 메서드를 구현합니다.
- **완료 조건**: MQ 발행 로그 확인

---

### A-8. EditJobController — POST /api/v1/edit/jobs 엔드포인트 구현

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: 유저 영상 업로드 요청을 받아 Supabase에 저장 후 `EditJobService.createEditJob()`을 호출하는 REST API를 구현합니다. JWT 인증 필터 적용 필수.
- **완료 조건**: Postman으로 201 응답 및 DB 레코드 생성 확인

---

### A-9. EditJobController — GET /api/v1/edit/jobs/{jobId} 엔드포인트 구현

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: 편집 작업 상태 및 결과(editPlanUrl, resultVideoUrl)를 조회하는 단건 조회 API 구현.
- **완료 조건**: `resultData`가 정상적으로 반환됨 확인

---

### A-10. RabbitMQ 라우팅 키 2개 추가

- **레이블**: `[Epic A] 인프라` · `인프라`
- **내용**: `RabbitMQConfig.java`에 `edit.analyze.queue`와 `encode.edit.queue` 2개 큐/라우팅 키를 추가합니다. bukae-ai의 edit 분석 consumer와 worker의 인코딩 consumer가 각각 바라볼 큐입니다.
- **완료 조건**: RabbitMQ 관리 콘솔에서 큐 생성 확인

---

### A-11. EditJob SSE 이벤트 통합 (AgentSseEmitterManager 재사용)

- **레이블**: `[Epic A] 인프라` · `백엔드`
- **내용**: 기존 `AgentSseEmitterManager.broadcastLog()`를 EditJob 진행 상황 실시간 푸시에도 재사용합니다. `AgentLogListener`에 `EDIT_*` 스테이지 처리 분기를 추가합니다.
- **완료 조건**: 클라이언트에서 편집 진행 상황 SSE 수신 확인

---

## 📋 Epic B — bukae-ai 편집 플랜 산출

---

### B-1. edit_consumer.py — MQ 소비자 구현

- **레이블**: `[Epic B] AI 분석` · `Python`
- **내용**: `bukae-ai`에 `edit.analyze.queue`를 리스닝하는 RabbitMQ 소비자를 구현합니다. 수신 payload에서 `editJobId`, `agentJobId`(→ Skeleton 조회 용), `userVideoUrl`을 파싱합니다.
- **완료 조건**: MQ 메시지 수신 시 로그 출력 확인

---

### B-2. edit_analyzer_pipeline.py — 유저 영상 재분석

- **레이블**: `[Epic B] AI 분석` · `Python`
- **내용**: 기존 `analysis_vision_task.py`와 `analysis_audio_ocr_task.py`를 재사용하여 유저 업로드 영상에서 컷 위치, 침묵 구간, 오디오 피크를 추출합니다. 전체 영상 분석보다 가벼운 "편집 포인트 추출" 용도로 파라미터 최적화.
- **완료 조건**: 분석 결과 dict 반환 및 로그 출력 확인

---

### B-3. API - agentJobId로 skeletonData 조회

- **레이블**: `[Epic B] AI 분석` · `Python`
- **내용**: bukae-ai에서 Spring 백엔드 API(`GET /api/v1/agent/jobs/{agentJobId}`)를 호출하여 `resultData.skeletonData`(DB 저장된 Skeleton JSON)를 가져오는 헬퍼 함수를 구현합니다.
- **완료 조건**: Skeleton JSON dict 반환 확인

---

### B-4. edit_plan_prompt.yaml — Gemini 편집 플랜 생성 프롬프트 작성

- **레이블**: `[Epic B] AI 분석` · `AI`
- **내용**: Gemini에게 "(벤치마킹 Skeleton 지표) vs (유저 영상 분석 결과)"를 보여주고, worker의 `EncodingRequest` DTO 포맷으로 바로 출력하도록 JSON-Schema 기반 구조화 프롬프트를 작성합니다. cuts, subtitles, transitions, audioAdjustments 4개 필드를 포함.
- **완료 조건**: Gemini 테스트 응답이 유효한 JSON Schema 준수 확인

---

### B-5. edit_plan_generator_node.py — Edit Plan 생성 노드 구현

- **레이블**: `[Epic B] AI 분석` · `Python`
- **내용**: B-2의 분석 결과 + B-3의 Skeleton을 입력으로 받아 B-4의 프롬프트를 통해 Gemini를 호출하고 Edit Plan JSON을 산출합니다. 기존 `llm_client.generate_json_structured_async()` 재사용.
- **완료 조건**: 유효한 Edit Plan JSON dict 반환 확인

---

### B-6. Edit Plan JSON Supabase 업로드 및 MQ 콜백

- **레이블**: `[Epic B] AI 분석` · `Python`
- **내용**: B-5의 Edit Plan JSON을 임시 파일로 저장 → Supabase Storage 업로드 → Spring에 MQ(`status.queue`) 콜백으로 `editPlanUrl`을 전달합니다. `status_logger.push_log()` 재사용.
- **완료 조건**: Spring DB의 `edit_jobs.editPlanUrl` 업데이트 확인

---

## 📋 Epic C — bukae-worker FFmpeg 연동

---

### C-1. Edit Plan JSON → EncodingRequest DTO 변환 함수 구현

- **레이블**: `[Epic C] Worker 연동` · `Python`
- **내용**: AI가 산출한 Edit Plan JSON을 worker의 기존 `EncodingRequest` DTO 포맷으로 변환하는 `edit_plan_to_encoding_request()` 변환 함수를 구현합니다. cuts→`Scene.video.trimStart/End`, subtitles→`Scene.text`, transitions→`Scene.transition` 매핑.
- **완료 조건**: 변환된 `EncodingRequest` Pydantic 검증 통과

---

### C-2. process_edit_video Celery 태스크 신규 등록

- **레이블**: `[Epic C] Worker 연동` · `Python`
- **내용**: `bukae-backend/worker/src/tasks/edit_workflow.py`를 신규 생성합니다. `encode.edit.queue`를 리스닝하며 C-1의 변환 함수 → 기존 `execute_video_pipeline()` 호출로 구성. `process_auto_video` 태스크 구조 100% 참고.
- **완료 조건**: 테스트 payload로 로컬 인코딩 실행 확인

---

### C-3. 인코딩 진행률 SSE 실시간 중계

- **레이블**: `[Epic C] Worker 연동` · `Python`
- **내용**: 기존 `update_status_task`를 통해 인코딩 진행률(0~100%)이 MQ → Spring → SSE → 클라이언트로 실시간 전달되도록 연결합니다. 기존 `user_workflow.py` 패턴 동일하게 적용.
- **완료 조건**: 클라이언트에서 인코딩 퍼센트 SSE 수신 확인

---

### C-4. 완료 시 결과 영상 Spring Webhook 전달

- **레이블**: `[Epic C] Worker 연동` · `Python`
- **내용**: 인코딩 완료 후 결과 영상 Supabase URL을 MQ 콜백으로 Spring에 전달하고 `edit_jobs.resultVideoUrl` + `status = COMPLETED` 업데이트합니다.
- **완료 조건**: DB `COMPLETED` 상태 및 영상 URL 저장 확인

---

## 📋 Epic D — 프론트엔드 UI

---

### D-1. 유저 영상 업로드 UI 구현 (agent-test.html)

- **레이블**: `[Epic D] 프론트` · `HTML/JS`
- **내용**: 기존 `agent-test.html`에 "Phase 2: 촬영 영상 업로드" 섹션을 추가합니다. 파일 드래그앤드롭 + 연결된 `agentJobId`를 함께 `POST /api/v1/edit/jobs`로 전송합니다.
- **완료 조건**: 파일 업로드 후 editJobId 수신 및 SSE 연결 확인

---

### D-2. Edit Plan 확인 카드 UI (MVP 텍스트 버전)

- **레이블**: `[Epic D] 프론트` · `HTML/JS`
- **내용**: SSE로 `EDIT_PLAN_READY` 이벤트 수신 시 Edit Plan JSON을 파싱하여 컷 포인트 목록, 자막 텍스트를 표(Table) 형태로 렌더링합니다. 자막 텍스트 인라인 수정 입력 필드 제공.
- **완료 조건**: Edit Plan 데이터가 화면에 출력되고 자막 텍스트 편집 가능

---

### D-3. 편집 확정 버튼 및 최종 Edit Plan 제출

- **레이블**: `[Epic D] 프론트` · `HTML/JS`
- **내용**: 유저가 확인/수정한 Edit Plan을 `PUT /api/v1/edit/jobs/{jobId}/confirm`으로 전송하는 버튼을 구현합니다. 제출 후 Spring은 최종 Edit Plan을 MQ(`encode.edit.queue`)로 worker에 발행합니다.
- **완료 조건**: 제출 후 Spring 로그에서 MQ 발행 확인

---

### D-4. 인코딩 진행률 실시간 표시

- **레이블**: `[Epic D] 프론트` · `HTML/JS`
- **내용**: SSE를 통해 수신되는 인코딩 진행률(0~100%)을 프로그레스 바로 시각화합니다. 완료 시 결과 영상 다운로드 버튼(resultVideoUrl)을 표시합니다.
- **완료 조건**: 인코딩 완료 후 영상 다운로드 링크 출력 확인

---

## 📊 태스크 요약

| 에픽 | 태스크 수 | 예상 기간 |
|---|---|---|
| Epic A — 인프라 | 11개 | 2~3일 |
| Epic B — AI 분석 | 6개 | 2~3일 |
| Epic C — Worker 연동 | 4개 | 1~2일 |
| Epic D — 프론트 (MVP) | 4개 | 1일 |
| **합계** | **25개** | **~1주** |
