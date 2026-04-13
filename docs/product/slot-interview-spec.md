# Slot Interview Spec

## 목적

대화형 기획 보조는 챗봇이 아니라 필수 기획 슬롯을 채우는 인터뷰다. 질문은 레퍼런스 영상 분석 근거를 바탕으로 생성해야 한다.

## 필수 슬롯

- `hook_point`
- `story_direction`
- `core_message`
- `target_reaction`
- `cta_goal`

## 현재 runtime contract

- planning runtime은 위 5개를 `canonicalSlotState`의 표준 슬롯으로 취급한다.
- `target_audience`, `target_duration_sec`, `face_plan`, `upload_platforms`는 supporting slot으로 함께 관리한다.
- `shoot_environment`는 촬영 여부와 무관하게 supporting slot으로 관리한다. 값이 비어 있으면 현실적으로 가능한 장면과 소스를 확인하는 보완 질문 후보가 된다.
- `one_line_intro`는 사용자가 2.5단계에서 입력한 초기 아이디어 seed로 보고 `core_message`, `hook_point`, `cta_goal` 질문 후보를 좁히는 데 사용한다.
- revise/refresh 흐름에서는 사용자 수정 메모와 generation 검수 결과를 읽어 `reopened_slots`와 `priority_slots`를 계산한다.
- 이미 값이 있는 슬롯도 수정 요청 대상이면 다시 질문 대상으로 올린다.

## 보조 슬롯

- `achievement_point`
- `credibility_source`
- `pain_point`
- `product_proof`
- `tone_style`
- `subtitle_density_preference`
- `shooting_constraint`

## 질문 원칙

- 분석 근거를 먼저 제시하고 질문한다.
- 질문 하나는 슬롯 하나를 채우게 설계한다.
- 제안형 선택지를 우선하고 `직접 입력` 옵션을 남긴다.
- 이미 충분히 채워진 슬롯은 다시 묻지 않는다.
- 단, 수정 요청이나 reviewer corrective action이 특정 슬롯을 가리키면 그 슬롯은 다시 연다.
- fallback 분석 경로일 때는 남은 신호에 맞게 질문 형식을 바꾼다.

## 예시

- 후킹 질문
  - "이 레퍼런스는 `어린 나이 + 성취`를 초반 훅으로 사용했습니다. 사용자님은 어떤 포인트를 초반에 가장 강하게 내세우고 싶나요?"
  - 선택지: 성취 결과, 버틴 과정, 반전 있는 배경, 직접 입력
- 스토리 방향 질문
  - "결과를 먼저 보여주고 과정을 푸는 방식과, 과정을 먼저 보여주는 방식 중 어느 쪽이 맞을까요?"
- 핵심 메시지 질문
  - "아래 방향 중 어떤 메시지로 가고 싶은가요?"
  - 선택지: 성취 결과 강조, 노력 과정 강조, 현실 조언형 강조, 브랜드/상품 장점 강조, 직접 입력
