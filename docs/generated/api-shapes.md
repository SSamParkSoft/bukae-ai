# API Shapes

이 문서는 상세 스키마 원본이 아니라 현재 중요한 surface의 의미를 요약하는 기록물이다.

## 중요 surface

- reference analysis payload
  - 훅, 스토리 구조, CTA, 자막 밀도, 컷 리듬, 얼굴 노출, 제품 노출 방식, fallback 상태를 담는다.
- fixed input payload
  - 카테고리, 얼굴 노출 여부, 길이, 촬영 토글, 조건부 촬영 환경, 핵심 소재를 담는다.
  - `fixed_inputs`
    - `face_exposure_plan`, `target_duration_sec`, `shoot_planned`, `shoot_environment`, `core_material`
    - `shoot_environment`는 `shoot_planned=true`일 때 조건부로 들어온다.
  - `missing_fields`
    - planning에서 다시 확인해야 할 전략적 빈값
  - `input_quality`
    - completeness와 follow-up slot을 담는다.
- planning response
  - 질문, 선택지, 채워진 슬롯, 부족한 슬롯, 기획 방향 제안, 기획안 요약을 담는다.
  - pt.1 화면에서는 우선순위가 높은 최대 4개 질문 카드까지만 surface 한다.
  - `clarifyingQuestions`
    - 질문 본문, 선택지, 직접 입력 허용 여부, 근거 문장, required 여부를 포함할 수 있다.
  - `canonicalSlotState`
    - `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal` 5대 슬롯을 표준 surface로 노출한다.
    - supporting fixed input slot은 별도 보조 슬롯 상태로 함께 노출한다.
    - revise 흐름에서는 `reopened_slots`, `priority_slots`, `revision_target_slots`, `requested_values`, `revision_summary`를 함께 읽는다.
- brief detail response
  - 승인 가능한 기획안 버전과 보정 상태를 담는다.
- generation response
  - Scene별 산출물, quality review, artifact metadata를 담는다.
  - `productionSurface.revision_focus`
    - 수정 요청으로 다시 열린 슬롯과 scene/script rewrite target을 요약한다.
  - `guideContent.generation_strategy_context.revision_hints`
    - generation이 어떤 슬롯 수정 포커스를 기준으로 재작성 중인지 담는다.
- failure surface
  - 단계 source, retryability, 사용자 조치 메시지를 담는다.

상세 필드는 backend DTO와 workflow spec을 기준으로 확인한다.
