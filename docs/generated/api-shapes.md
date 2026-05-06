# API Shapes

이 문서는 상세 스키마 원본이 아니라 현재 중요한 surface의 의미를 요약하는 기록물이다.

## 중요 surface

- reference analysis payload
  - 훅, 스토리 구조, CTA, 자막 밀도, 컷 리듬, 얼굴 노출, 제품 노출 방식, fallback 상태를 담는다.
- fixed input payload
  - 카테고리, 얼굴 노출 여부, 길이, 촬영 토글, 조건부 촬영 환경, 핵심 소재를 담는다.
  - `fixed_inputs`
    - `face_exposure_plan`, `target_duration_sec`, `shoot_environment`, `core_material`
    - `shoot_environment`는 촬영 조건의 단일 canonical slot이다.
  - `missing_fields`
    - planning에서 다시 확인해야 할 전략적 빈값
  - `input_quality`
    - completeness와 follow-up slot을 담는다.
  - planning response
    - 질문, 선택지, 채워진 슬롯, 부족한 슬롯, 기획 방향 제안, 기획안 요약을 담는다.
    - fast pt.1에서는 `planningMode=pt1_fast`, `sourceType=fast_pt1_questions`를 노출한다.
  - pt.1 화면에서는 레퍼런스 구조 기반 질문 카드 5개, 필요 시 최대 6개까지 surface 한다.
  - `clarifyingQuestions`
    - `questionId`, `slotKey`, `questionAxis`, `title`, `question`, `referenceInsight`, `referenceApplication`, `reasonWhyAsked`, `responseType`, `options`, `allowCustom`, `fields`, `required`를 포함할 수 있다.
    - 외부 API 응답 surface는 PT1/PT2 모두 camelCase 필드를 우선 사용한다.
    - `slotKey`는 기존 상품홍보 실행 슬롯이며, `questionAxis`는 레퍼런스 구조 축이다.
    - `questionAxis` 값은 `product_fact`, `hook`, `story`, `message`, `reaction`, `cta`, `proof` 중 하나다.
    - `referenceInsight`는 레퍼런스 영상의 작동 원리, `referenceApplication`은 그 원리를 사용자 홍보 대상 질문으로 바꾼 설명이다.
    - `core_subject`가 홍보 대상 이름/유형 수준으로 vague이면 `responseType=form`으로 대상 이름, 관련 URL, 가격/혜택/조건, 핵심 정보, 차별점, 증거/데모 필드를 받을 수 있다.
    - form field key는 `product_name`, `product_url`, `price_point`, `key_features`, `differentiator`, `proof_material`을 유지하지만 label/placeholder는 AI가 홍보 대상 유형에 맞춰 생성할 수 있다.
  - `canonicalSlotState`
    - `required_slots`, `priority_slots`, `filled_slots`, `missing_slots`, `blocking_slots`, `slot_status`, `slot_readiness`, `planning_readiness`를 노출한다.
    - `source_prefill.subject_card.promotion_subject_type`은 `product`, `service`, `recipe`, `place`, `event`, `course`, `content`, `campaign`, `other` 중 하나일 수 있다.
    - `PRODUCT_PROMOTION` fast pt.1의 핵심 슬롯은 `core_subject`, `target_audience`, `viewer_problem`, `main_benefit`, `proof_source`, `cta_goal`, `benchmark_transfer_intent`, `production_constraints`다.
    - axis 기반 답변은 runtime에서 기존 상품홍보 슬롯으로 정규화된다. 예: `hook -> viewer_problem`, `story -> benchmark_transfer_intent`, `cta -> cta_goal`.
    - revise 흐름에서는 `reopened_slots`, `priority_slots`, `revision_target_slots`, `requested_values`, `revision_summary`를 함께 읽는다.
  - `planningArtifacts.pt1_question_context`
    - user intake, compact benchmark context, text field classification, slot readiness report를 담는다.
  - `planningSurface`
    - PT1 또는 PT2 화면이 바로 읽을 수 있는 mode/readiness/latency surface를 담는다.
    - PT2에서는 `detail_gap_state`, `ready_to_finalize`를 노출한다.
  - `assistantMessage`
    - PT2 질문이 있으면 `clarifyingQuestions[0].question`과 같은 의미의 질문 문장을 담는다.
    - PT2가 충분하면 최종 기획안 생성을 시작할 수 있다는 안내 문장을 담는다.
  - `evaluationTrace`
    - planning mode, source type, readiness, latency trace를 포함할 수 있다.
- brief detail response
  - 승인 가능한 기획안 버전과 보정 상태를 담는다.
- generation response
  - Scene별 산출물, quality review, artifact metadata를 담는다.
  - 상품홍보 generation guide의 scene은 최소 `hook`, `context/problem`, `proof/story`, `CTA/closing` 역할을 모두 포함해야 한다.
  - 각 scene은 `role_purpose`, `planning_rationale`, `reference_mapping`을 포함할 수 있다.
  - `qaSurface`
    - generation quality gate, scorecard, variant overview, revision focus, output audit을 카드형으로 렌더링할 수 있게 요약한다.
  - `latencyTrace`
    - generation activity latency와 주요 segment 정보를 담는다.
  - `productionSurface.revision_focus`
    - 수정 요청으로 다시 열린 슬롯과 scene/script rewrite target을 요약한다.
  - `guideContent.generation_strategy_context.revision_hints`
    - generation이 어떤 슬롯 수정 포커스를 기준으로 재작성 중인지 담는다.
- failure surface
  - 단계 source, retryability, 사용자 조치 메시지를 담는다.

상세 필드는 backend DTO와 workflow spec을 기준으로 확인한다.
