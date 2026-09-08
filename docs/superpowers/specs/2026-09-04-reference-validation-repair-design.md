# Reference Validation Labeling and Bounded Repair Design

## Goal

Gemini가 Reference V3 결과 형식을 어겼을 때, 실패 원인을 필드·규칙으로 기록하고 이미 존재하는 해당 필드 보정 경로만 최대 3회 사용한다.

## Scope

- `build_reference_analysis_result`에서 발생하는 모델 결과 검증 실패는 모두 안전한 진단 메타데이터(`field`, `rule`, 타입/개수)로 만든다.
- 중첩된 `frameworkStages[].videoEvidence` 실패는 상위 stage 전체가 아니라 `videoEvidence` 보정 스키마로 보낸다.
- JSON 구조, schema version, 결과 크기, 입력 duration 같은 보정 불가 조건은 이유를 라벨링한 뒤 즉시 실패한다.
- 기존 V3 규칙, 응답 스키마, 최대 3회 보정 정책은 유지한다.

## Out of Scope

- 유효성 규칙 완화, 일반 재시도 추가, fallback 결과 생성
- Backend/DB 계약 변경
- 프롬프트 품질 또는 분석 내용 변경

## Data Flow

`contracts.py`가 `ReferenceValidationDiagnostic`을 가진 예외를 만든다. Gemini 엔진은 diagnostic의 경로와 규칙으로 기존 보정 family를 선택한다. family가 없으면 명확한 원인과 함께 실패하고, 있으면 해당 부분 스키마로 최대 3회 보정한다.

## Acceptance Criteria

- 모델이 잘못 만든 `videoEvidence`, scene, transcript, stage, summary 값에서 `UNLABELED_CONTRACT_BRANCH`가 남지 않는다.
- 중첩 `videoEvidence` 오류는 `videoEvidence` 보정 family를 선택한다.
- 보정 불가 오류는 라벨이 있어도 보정하지 않는다.
- diagnostic과 로그에는 모델 원문·사용자 콘텐츠를 저장하지 않는다.
- 기존 정상 V3 결과와 현재 3회 보정 제한은 그대로 통과한다.
