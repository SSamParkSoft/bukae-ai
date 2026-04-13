# Workflow Signals

## 핵심 signal

- benchmark 제출
- reference selection 제출
- category selection 제출
- intake 제출
  - payload 주요 필드
    - `faceExposurePlan`
    - `targetDurationSec`
    - `uploadPlatforms`
    - `shootPlanned` legacy nullable
    - `shootEnvironment`
    - `oneLineIntro`
- planning message 제출
  - `free_text`
  - `refresh_request`
  - `revision_note`
  - `angle_selection`
- brief 승인
- brief revision 요청
- generation 요청

## 사용자 경험 매핑

- benchmark 제출
  - URL 입력 및 멀티모달 분석 시작
- category / intake 제출
  - 기획 설정과 초기 아이디어 seed 수집 완료
- planning message 제출
  - 슬롯 인터뷰 응답 또는 기획 방향 재제안 요청
- brief 승인 / revision
  - 기획안 확정 또는 보정
- generation 요청
  - 산출물 생성 시작

`POST /planning/refresh-options`는 별도 workflow signal이 아니라 `refresh_request` 타입의 planning message로 들어온다.

상세 payload 의미는 `TEMPORAL_WORKFLOW_SPEC.md`와 backend gateway 구현을 함께 본다.
