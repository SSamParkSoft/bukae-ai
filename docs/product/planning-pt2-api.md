# PT2 Planning API Contract

> 2026-09-08 폐기 경계: 아래 인터뷰·PT1/PT2·project benchmark·brief 실행 설명은 과거 기록이며 현재 구현/검증 지시가 아니다. 현재 실행 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 유지하는 generation/template 및 과거 데이터의 읽기 계약까지 폐기한 것은 아니다.

이 문서는 frontend가 `AI 기획 pt.2`와 최종 기획안 생성을 연결할 때 쓰는 API 계약이다.

## 1. 범위

- pt.1은 canonical field를 모두 수집하는 카드/폼 단계다.
- pt.2는 이미 채운 field의 디테일이 약할 때만 1문항씩 보강하는 채팅 단계다.
- heavy planning은 pt.2 대화 중 실행하지 않는다.
- 최종 기획안/브리프/blueprint 생성은 `finalize_planning`에서만 heavy planning 1회로 실행한다.
- 촬영 가이드/스크립트 artifact 생성은 브리프 승인 후 generation API에서 실행한다.

## 2. 공통 엔드포인트

```http
GET /api/v1/projects/{projectId}/planning
POST /api/v1/projects/{projectId}/planning/messages
```

인증:

- `Authorization: Bearer {accessToken}`
- `Content-Type: application/json`

## 3. PT2 진입

pt.1 질문을 모두 답변했고, 아직 바로 finalize 할 수 없으면 pt.2 화면 진입 시 아래 메시지를 보낸다.

```json
{
  "message": "AI 기획 pt.1 질문 답변을 마치고 pt.2 대화 단계로 진입합니다.",
  "messageType": "planning_workspace_entered",
  "payload": {
    "event_type": "planning_workspace_entered",
    "answer_source": "planning_pt1",
    "planning_session_id": "uuid",
    "answered_question_ids": ["q_core_subject", "q_target_audience"],
    "answered_count": 8,
    "selected_angle_id": null
  }
}
```

규칙:

- 이 메시지는 heavy planning 시작 트리거가 아니다.
- backend는 메시지를 저장하고 Temporal에 signal을 보내지 않는다.
- backend는 기존 pt.1 질문 surface를 비우고 `ready_to_finalize=true` projection을 내려준다.
- detail-gap 질문 생성은 추후 별도 lightweight executor로 분리한다.

## 4. PT2 질문 렌더링

응답에서 frontend가 우선 읽을 필드:

- `clarifyingQuestions[0]`: 화면에 보여줄 다음 assistant 질문
  - 응답 surface는 PT1과 동일하게 `questionId`, `slotKey`, `referenceInsight`, `reasonWhyAsked`, `responseType`, `allowCustom` 같은 camelCase 필드를 우선 사용한다.
- `assistantMessage`: `clarifyingQuestions[0].question`과 같은 질문 문장. 채팅 bubble에는 이 값을 우선 사용해도 된다.
- `planningArtifacts.detail_gap_state`: 어떤 필드가 왜 부족한지에 대한 내부 판단
- `planningSurface.detail_gap_state`: UI surface에 가까운 동일 정보
- `messages`: 저장된 대화 transcript

질문이 생성되기 전에는 빈 채팅 화면을 먼저 보여주지 말고 큰 로고 인디케이터를 보여준다.

## 5. PT2 답변 제출

사용자가 채팅에서 답하면 같은 엔드포인트를 사용한다.

```json
{
  "message": "실제 거실에서 머리카락과 먼지를 흡입하는 전후 장면을 촬영할 수 있어요.",
  "messageType": "free_text",
  "payload": {
    "event_type": "pt2_answer",
    "planning_session_id": "uuid",
    "question_id": "q_proof_source_detail",
    "slot_key": "proof_source"
  }
}
```

규칙:

- `messageType=free_text` 또는 `revision_note`는 detail-gap 경량 루프만 실행한다.
- 답변마다 blueprint / critic / repair heavy pipeline을 실행하지 않는다.
- 응답 후 frontend는 `GET /planning` 또는 POST 응답을 기준으로 다음 질문을 갱신한다.

## 6. PT2 충분성 판단

PT2가 충분하면 응답은 아래 형태가 된다.

```json
{
  "clarifyingQuestions": [],
  "assistantMessage": "추가 질문 없이 최종 기획안 생성을 시작할 수 있습니다.",
  "planningArtifacts": {
    "ready_to_finalize": true,
    "detail_gap_state": {
      "is_sufficient": true,
      "gaps": []
    }
  },
  "planningSurface": {
    "ready_to_finalize": true
  }
}
```

frontend는 아래 조건이면 최종 생성 버튼을 노출한다.

- `clarifyingQuestions.length === 0`
- `planningArtifacts.ready_to_finalize === true` 또는 `planningSurface.ready_to_finalize === true`
- 구버전 projection 호환 신호로는 `planningArtifacts.detail_gap_state.is_sufficient === true` 또는 `planningSurface.detail_gap_state.is_sufficient === true`

## 7. Finalize 요청

최종 생성 버튼을 누르면 아래 메시지를 보낸다.

```json
{
  "message": "수집된 PT1/PT2 정보를 바탕으로 최종 기획안 생성을 시작합니다.",
  "messageType": "finalize_planning",
  "payload": {
    "event_type": "finalize_planning",
    "planning_session_id": "uuid"
  }
}
```

규칙:

- 이 요청만 planning heavy pipeline을 1회 실행해 승인 가능한 브리프와 generation blueprint를 만든다.
- `PRODUCT_PROMOTION` MVP 경로에서는 fast standard planner가 기본이며, full multi-stage heavy chain은 운영 설정으로 명시적으로 켠 경우에만 실행된다.
- 이 단계는 최종 guide/script artifact를 생성하지 않는다. script/guide는 브리프 승인 후 generation API에서 생성한다.
- 중복 클릭으로 같은 finalize가 반복 디스패치되지 않도록 frontend도 버튼을 잠근다.
- backend도 `planningMode=finalize`가 이미 `DRAFTING` 또는 `READY_FOR_APPROVAL`이면 재디스패치하지 않는다.

## 8. Finalize 완료 확인

Finalize 직후에는 pending 상태가 내려올 수 있다.

```json
{
  "planningStatus": "DRAFTING",
  "planningMode": "finalize",
  "latestSummary": "최종 기획안을 생성 중입니다.",
  "readyForApproval": false,
  "projectStatus": "PLANNING_IN_PROGRESS",
  "currentStep": "PLANNING"
}
```

frontend는 `GET /planning`을 polling한다. 완료 상태:

```json
{
  "planningStatus": "READY_FOR_APPROVAL",
  "planningMode": "finalize",
  "readyForApproval": true,
  "projectStatus": "BRIEF_REVIEW_READY",
  "currentStep": "BRIEF_REVIEW"
}
```

완료 후 상세 기획안은 아래 API로 조회한다.

```http
GET /api/v1/projects/{projectId}/briefs
```

브리프 승인 후 촬영 가이드와 스크립트 artifact는 아래 순서로 생성/조회한다.

```http
POST /api/v1/projects/{projectId}/briefs/{briefVersionId}/approve
POST /api/v1/projects/{projectId}/generations
GET /api/v1/projects/{projectId}/generations/{generationRequestId}
GET /api/v1/projects/{projectId}/generations/{generationRequestId}/artifacts/GUIDE_JSON
GET /api/v1/projects/{projectId}/generations/{generationRequestId}/artifacts/SCRIPT_MD
```

## 9. 숨길 메시지 타입

채팅 transcript에서는 사용자/assistant 실제 대화만 보여준다. 아래는 control message로 보고 숨긴다.

- `slot_answer`
- `planning_workspace_entered`
- `finalize_planning`
- `refresh_request`
- `system_summary`
- `planning_summary`
- `candidate_angles`

## 10. 핵심 체크리스트

- pt.2 진입: `planning_workspace_entered`
- pt.2 답변: `free_text` 또는 `revision_note`
- 다음 질문: `clarifyingQuestions[0]`
- 충분성: `planningArtifacts.ready_to_finalize` 또는 `planningSurface.ready_to_finalize`
- 최종 브리프 생성: `finalize_planning`
- 브리프 조회: `GET /briefs`
- guide/script 생성: brief 승인 후 `POST /generations`
