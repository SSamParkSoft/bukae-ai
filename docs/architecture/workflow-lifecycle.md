# Workflow Lifecycle

## 사용자 경험 단계

1. URL 입력 및 멀티모달 분석
2. 고정 입력 수집
3. 대화형 기획 보조
4. 조건부 꼬리질문
5. 기획안 생성
6. 산출물 생성 및 검수

## 내부 workflow 해석

1. 프로젝트 생성
  - backend가 workflow를 시작한다.
2. 레퍼런스 영상 분석
  - 다운로드, OCR, STT, 비전 분석을 수행한다.
  - 분석 구조가 깨지면 구조적 복구 가능 여부를 판단하고, 의미 품질은 LLM 계약으로 다룬다.
  - benchmark의 canonical scene 경계와 개수는 AI가 영상을 보고 결정하며, 계약 검증 실패 시에도 AI repair로 복구한다. 서버가 의미를 보지 않고 scene 중간을 결정론적으로 나누는 fallback은 사용하지 않는다.
  - benchmark 영상은 분석용 `source.webm`과 OCR용 `muted_ocr.webm`으로 분리해 저장한다.
  - faster-whisper speech probe를 먼저 실행해 자막 중심 영상과 나레이션+자막 영상을 분기한다.
  - 자막 OCR LLM은 muted video에서 화면 텍스트만 추출하고, 나레이션 LLM은 source video와 FW 발화 신호로 실제 발화만 추출한다.
  - 최종 scene transcript는 자막 timeline과 나레이션 timeline을 scene에 배정해 만든다. 자막으로 spoken을 수정하거나 나레이션으로 on-screen text를 생성하지 않는다.
  - scene timeline은 OCR/narration 근거와 Gemini 의미 경계를 받은 뒤 AI finalizer가 연속 구간으로 닫는다. 전체 coverage/order/gap/overlap/finite만 fatal이고 10초 목표, 권장 7~13초, scene count, dense는 품질 신호다.
3. 초기 제약조건 반영
  - 카테고리, 길이, 촬영 제약, 플랫폼을 저장한다.
4. pt.1 fast 질문 생성
  - category registry에서 선택된 필수 슬롯과 현재 빈 슬롯을 계산한다.
  - LLM 1회로 질문 카드를 만들고, 정상 JSON에서 target slot만 누락된 경우 canonical recovery question으로 surface를 복구한다.
  - heavy planning engine은 실행하지 않는다.
5. pt.1 답변 수집
  - `slot_answer`는 슬롯 저장 / 경량 병합으로 처리한다.
  - 답변마다 blueprint / critic / repair pipeline을 실행하지 않는다.
6. pt.2 detail interview
  - `planning_workspace_entered`는 pt.2 화면 진입 기록이며 heavy planning trigger가 아니다.
  - MVP에서는 backend가 기존 pt.1 질문 surface를 비우고 `ready_to_finalize=true` projection으로 정리한다.
  - 디테일 부족분 질문은 추후 별도 lightweight executor로 분리한다.
7. 기획안 버전 생성
  - pt.1 또는 pt.2 정보가 충분해진 시점에 heavy planning을 1회 실행한다.
  - 이 결과를 brief draft와 planning artifacts로 저장한다.
  - `PRODUCT_PROMOTION` finalize는 MVP 기본 경로에서 fast standard planner로 수렴한다.
  - full multi-stage planning chain은 `PLANNING_LLM_HEAVY_CHAIN_ENABLED=true`일 때만 실행한다.
  - finalize 단계에서는 기본적으로 slot readiness evaluator를 다시 호출하지 않는다.
8. 산출물 생성
  - 확정된 기획안을 기반으로 Scene별 산출물을 생성한다.
  - 레퍼런스 템플릿의 Step3/Step4는 canonical scene의 전체 목록, ID, 원본 시간 범위와 영상 전체 길이를 그대로 보존하며 16개 또는 60초로 절단하지 않는다.
  - 레퍼런스 캡처는 재분할한 고정 구간이 아니라 각 canonical scene의 실제 시간 범위와 길이를 기준으로 위치와 개수를 계산한다.
9. 산출물 피드백 기반 재기획
  - generation feedback이 들어오면 planning revision으로 되돌아간다.

## 주의점

- workflow history는 UI가 직접 읽지 않는다.
- 사용자는 backend projection/API를 통해 상태를 본다.
- 질문 종료 기준은 시간이나 턴 수가 아니라 슬롯 충분도다.
- signal failure는 persistence payload와 frontend failure surface까지 연결돼야 한다.
- benchmark signal failure는 정확한 `benchmarkSubmissionId`를 failure payload root와 nested payload에 보존한다.
  Backend acknowledgement가 terminal `FAILED`와 credit settlement를 확인하기 전에는 workflow가 `failure_persisted`로 간주하지 않는다.
