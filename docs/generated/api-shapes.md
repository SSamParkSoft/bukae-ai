# API Shapes

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

이 문서는 상세 스키마 원본이 아니라 현재 중요한 surface의 의미를 요약하는 기록물이다.

## 중요 surface

- reference analysis payload
  - 훅, 스토리 구조, CTA, 자막 밀도, 컷 리듬, 얼굴 노출, 제품 노출 방식, fallback 상태를 담는다.
  - benchmark contract version은 `temporal.benchmark.v3`다.
  - Reference public detail is Backend-owned; its nested current result is `reference_analysis.v3` with exact top-level keys `schemaVersion`, `videoSummary`, `transcriptSegments`, `scenes`, `frameworkStages`.
  - Each scene is exactly `id`, `startSec`, `endSec`, `subject`, `action`, `camera`, `framing`, `composition`, `captionSignals`, `audioSignals`, `visibleContent`, `narrativeFunction`; each framework stage is exactly `id`, `name`, `startSec`, `endSec`, `role`, `contentSummary`, `sceneIds`, `transcriptSegmentIds`, `integratedInterpretation`, `videoEvidence`.
  - source video asset은 `normalized_analysis_tabs.source.video.storage_key`, `source_asset.storage_key`, `benchmark_assets.source_video.storage_key`에 저장 경로를 남긴다.
  - backend는 조회 시 storage key를 검증하고 `normalized_analysis_tabs.source.video.public_url`을 fresh signed URL로 채운다.
  - `normalized_analysis_tabs.structure.scenes[].scene_transcript`는 장면별 실제 음성/자막/화면 문구를 담는다.
  - scene별 고정/반복 자막은 `overlay_text`로 분리하고, 본문 자막 `on_screen_text`와 섞지 않는다.
  - backend는 이를 `GET /api/v1/projects/{projectId}/benchmark-analysis/scene-transcripts`에서 typed camelCase DTO로 노출한다.
  - 기존 `/benchmark-analysis` response의 public `analysisRawPayload`에는 transcript 전체를 싣지 않는다.
- fixed input payload
  - 카테고리, 카테고리 variant, 얼굴 노출 여부, 길이, 촬영 토글, 조건부 촬영 환경, 핵심 소재를 담는다.
  - `fixed_inputs`
    - `frontendCategoryKey`, `categoryVariant`, `category_custom`, `face_exposure_plan`, `face_exposure_custom`, `target_duration_sec`, `shoot_environment`, `core_material`
    - `shoot_environment`는 planning에서 `production_constraints`로 이어지는 canonical 제작 제약 입력이다.
  - `missing_fields`
    - intake 단계에서 아직 비어 있는 전략적 빈값
  - `input_quality`
    - completeness와 follow-up 후보를 담는다.
- planning response
  - 질문 카드, canonical slot state, planning readiness, category profile, 최종화 가능 여부를 담는다.
  - fast pt.1에서는 `planningMode=pt1_fast`, `sourceType=fast_pt1_questions`를 노출한다.
  - pt.1 화면에서는 레퍼런스 구조 기반 질문 카드를 현재 부족 슬롯/필드 수만큼 surface 한다.
  - `clarifyingQuestions`
    - `questionId`, `slotKey`, `questionAxis`, `title`, `question`, `referenceInsight`, `referenceApplication`, `reasonWhyAsked`, `responseType`, `options`, `allowCustom`, `fields`, `required`, `source`를 포함할 수 있다.
    - 외부 API 응답 surface는 PT1/PT2 모두 camelCase 필드를 우선 사용한다.
    - `slotKey`는 canonical planning slot을, `questionAxis`는 레퍼런스 구조 축을 나타낸다.
    - `questionAxis` 값은 `product_fact`, `audience`, `hook`, `story`, `message`, `reaction`, `cta`, `proof`, `production` 중 하나다.
    - `referenceInsight`는 레퍼런스 영상의 작동 원리, `referenceApplication`은 그 원리를 사용자 홍보 대상 질문으로 바꾼 설명이다.
    - `core_subject`가 홍보 대상 이름/유형 수준으로 vague이면 `responseType=form`으로 대상 이름, 관련 URL, 가격/혜택/조건, 타겟, 핵심 정보, 차별점, 증거/데모 필드를 받을 수 있다.
    - form field key는 `product_name`, `product_url`, `price_point`, `target_customer`, `key_features`, `differentiator`, `proof_material`을 유지하지만 label/placeholder는 AI가 홍보 대상 유형에 맞춰 생성할 수 있다.
  - `canonicalSlotState`
    - `readiness_level`, `required_slots`, `priority_slots`, `filled_slots`, `missing_slots`, `blocking_slots`, `slot_status`, `slot_readiness`, `planning_readiness`, `source_prefill`을 노출한다.
    - `source_prefill.subject_card.promotion_subject_type`은 `product`, `service`, `recipe`, `place`, `event`, `course`, `content`, `campaign`, `other` 중 하나일 수 있다.
    - `PRODUCT_PROMOTION` pt.1 required slot은 `core_subject`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`이다.
    - `PRODUCT_PROMOTION` pt.1 priority/collection slot은 `core_subject`, `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `proof_source`, `cta_goal`, `production_constraints`다.
    - axis 기반 답변은 runtime에서 canonical slot으로 정규화된다. 예: `audience -> target_audience`, `hook -> hook_point`, `story -> story_direction`, `message -> core_message`, `reaction -> target_reaction`, `cta -> cta_goal`, `proof -> proof_source`, `production -> production_constraints`.
    - revise 흐름에서는 `reopened_slots`, `priority_slots`, `revision_target_slots`, `requested_values`, `revision_summary`를 함께 읽는다.
  - `planningArtifacts.pt1_question_context`
    - `category`, `category_variant`, `category_profile`, `user_intake`, `slot_state`, `slot_readiness`, `planning_readiness`, `benchmark_compact`, `text_field_classification`, `source_prefill`, `ready_to_finalize`를 담는다.
  - `categoryProfile`
    - 현재 planning/generation이 읽는 category, variant, label, prompt ownership snapshot을 담는다.
  - `planningSurface`
    - planning 화면이 바로 읽을 수 있는 `mode`, `summary`, `canonical_slot_state`, `slot_readiness`, `planning_readiness`, `source_prefill`, `ready_to_finalize` surface를 담는다.
    - pt.2 projection에서는 `detail_gap_state`, `next_question`, `ready_to_finalize`를 함께 읽는다.
  - `assistantMessage`
    - pt.1에서는 질문 수집 단계 또는 바로 finalize 가능한 상태를 설명한다.
    - pt.2 질문이 있으면 `clarifyingQuestions[0].question`과 같은 의미의 질문 문장을 담는다.
    - pt.2가 충분하면 최종 기획안 생성을 시작할 수 있다는 안내 문장을 담는다.
  - `evaluationTrace`
    - `stage`, `planningMode`, `planningStatus`, `evaluationSummary`를 포함할 수 있다.
- brief detail response
  - 승인 가능한 기획안 버전과 보정 상태를 담는다.
- generation response
  - Scene별 산출물, quality review, artifact metadata를 담는다.
  - reference template 제작 방식의 generation request/context는 `selectedCreationMode=reference_template`, `referenceTemplatePreparationId`, `referenceTemplate`, `referenceTemplateSlotValues`를 포함할 수 있다.
  - `referenceTemplate`은 `displayFramework`, `slots`, `sourceMappings`, `generationContext`를 포함하며, `generationContext`는 compact template context만 담고 `analysisRawPayload` 원문을 포함하지 않는다.
  - 현재 public DTO는 top-level typed `scenes[]`를 직접 노출하지 않고 `guidePreview`, `scriptPreview`, `generationQualityReview`, `variantBundle`, `artifacts`를 중심으로 노출한다.
  - scene preview는 `guidePreview.scenes` 또는 guide preview 내부 구조를 통해 렌더링한다.
  - 각 scene은 가능한 경우 `role_purpose`, `planning_rationale`, `reference_mapping` 같은 기획 근거를 포함할 수 있다.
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
