# Workflow Signals

## 핵심 signal

- benchmark 제출
- intake 제출
  - payload 주요 필드
    - `faceExposurePlan`
    - `targetDurationSec`
    - `shootEnvironment`
    - `coreMaterial`
    - `uploadPlatforms`
- planning message 제출
  - `planning_workspace_entered`
  - `free_text`
  - `refresh_request`
  - `revision_note`
  - pt.1 질문 카드 응답
  - pt.2 대화 응답
  - `finalize_planning`
- brief 승인
- brief revision 요청
- generation 요청

## 사용자 경험 매핑

- benchmark 제출
  - URL 입력 및 멀티모달 분석 시작
  - 분석 완료 후 workflow는 바로 `INTAKE_FORM` 단계로 이동
- intake 제출
  - 기획 프리세팅과 제작 제약 수집 완료
  - MVP에서는 heavy planning이 아니라 fast pt.1 질문 생성만 시작
- planning message 제출
  - `slot_answer`: pt.1 질문 카드 응답 저장 / 경량 병합
  - `planning_workspace_entered`: pt.2 진입 기록. heavy planning 시작 트리거가 아니다.
  - `free_text`, `revision_note`, `refresh_request`: pt.2 detail-gap 인터뷰 응답, 기획 방향 재제안 요청
  - `finalize_planning`: pt.1/pt.2에서 수집한 정보를 바탕으로 승인 가능한 브리프와 generation blueprint를 만드는 heavy planning 트리거
  - pt.1 질문 LLM이 target slot 일부를 빠뜨린 경우 fallback 질문은 별도 signal이 아니라 AI activity 결과 surface에서 `source=fallback`으로 보강된다.
  - pt.2 답변 payload는 `question_text`, `raw_answer`, `slot_key`, `question_id`를 포함해야 하며, AI worker가 이를 `pt2_context_evidence`로 readiness 평가에 사용한다.
- brief 승인 / revision
  - 기획안 확정 또는 보정
- generation 요청
  - 승인된 브리프 기준 guide/script artifact 생성 시작

`POST /planning/refresh-options`는 별도 workflow signal이 아니라 `refresh_request` 타입의 planning message로 들어온다.

상세 payload 의미는 `docs/architecture/temporal-workflow-spec.md`와 backend gateway 구현을 함께 본다.
