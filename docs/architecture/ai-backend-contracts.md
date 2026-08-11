# AI Backend Contracts

## 역할 분리

- backend
  - 프로젝트 생성과 단계별 입력 API를 제공한다.
  - workflow start / signal을 보낸다.
  - `project-persistence` worker를 통해 projection을 갱신한다.
  - 사용자에게 노출되는 DTO surface를 책임진다.
- ai
  - 멀티모달 분석, fast pt.1 질문 생성, pt.2 대화형 기획안 생성, 산출물 생성 activity를 실행한다.
  - failure 분류와 구조적 복구 가능 여부를 판단한다.
  - persistence payload를 조립한다.

## 공통 도메인 언어

- `reference analysis`
  - 레퍼런스 영상에서 추출한 구조화 근거.
- `fixed inputs`
  - 카테고리, 길이, 촬영 제약, 플랫폼 같은 초기 제약조건.
- `slot interview`
  - 기획 완성에 필요한 필수 슬롯을 채우기 위한 질문 흐름.
- `plan`
  - 한 줄 기획 요약, 메시지 방향, 훅, 전체 흐름, CTA 방향을 포함한 기획안.
- `generation outputs`
  - Scene별 대본, 자막 스타일, 촬영 가이드, 바이럴 포인트, 근거.

## 운영 토폴로지

- AWS `api-server`가 Temporal client와 `project-persistence` worker를 함께 실행한다.
- GPU 서버의 `bukae-ai` worker가 `project-lifecycle` queue를 소비한다.
- 배포 환경에서는 `APP_TEMPORAL_ENABLED=true`가 전제이며, 꺼져 있으면 backend는 fail-fast로 거절한다.

## 현재 핵심 계약

- workflow name: `ProjectWorkflow`
- workflow id: `project-{project_id}`
- workflow task queue: `project-lifecycle`
- persistence task queue: `project-persistence`
- planning refresh API는 별도 signal이 아니라 `refresh_request` 타입의 planning message로 변환된다.
- MVP에서 `submitIntake`는 heavy planning engine을 바로 실행하지 않는다.
  - `submitIntake` 이후 AI worker는 category별 fast pt.1 질문 생성을 수행한다.
- planning retry용 `submitIntake` signal은 `normalizedPayload.__retryReason=planning_retry`와 `normalizedPayload.__retryAttemptId`를 포함한다.
- AI worker는 PT1/planning result와 failure persistence payload에 `attemptId`를 전달한다.
- Spring은 `attemptId`가 현재 planning active attempt와 다르면 stale callback으로 무시한다.
- generation result/failure는 `generationRequestId`로 active request를 fencing한다.
- benchmark failure callback은 queued `submitBenchmark` signal의 정확한 `benchmarkSubmissionId`를 root와 nested
  `payload`에 모두 포함한다. AI는 이를 추정하거나 최신 submission으로 대체하지 않는다.
- `recordProjectFailure` 응답은 `status`, `projectId`, `benchmarkSubmissionId`, `projectStatus`,
  `submissionStatus`, `creditStatus`, `releasedAmount`를 반환할 수 있다. benchmark에서 `status=APPLIED`는
  `projectStatus=FAILED`, `submissionStatus=FAILED`, `creditStatus∈{RELEASED,ABSENT,ALREADY_SETTLED}`일 때만
  committed failure로 인정한다.
- AI workflow는 Backend acknowledgement를 검증한 뒤에만 `failure_persisted`를 true로 기록한다.
  project ID/benchmark submission ID 불일치, 분석 중 상태, 미확인 credit 상태, 알 수 없는 status는 성공으로
  처리하지 않는다. benchmark가 아닌 planning/generation APPLIED 응답은 projectStatus=FAILED를 확인하되
  benchmark submission/credit 필드가 없어도 된다.
- benchmark analysis contract version은 `temporal.benchmark.v3`다.
  - AI worker는 Supabase Storage가 설정된 경우 benchmark 원본 영상을 프로젝트 prefix에 업로드하고 storage key를 payload에 남긴다.
  - source video의 장기 식별자는 `analysisRawPayload.normalized_analysis_tabs.source.video.storage_key`, `analysisRawPayload.source_asset.storage_key`, `analysisRawPayload.benchmark_assets.source_video.storage_key`다.
  - backend는 `/benchmark-analysis` 조회 시 project prefix를 검증한 storage key만 사용해 `normalized_analysis_tabs.source.video.public_url`을 fresh signed URL로 채운다.
  - `public_url`은 응답용 signed URL이며 DB에 장기 신뢰값으로 저장하지 않는다.
  - AI worker는 `analysisRawPayload.normalized_analysis_tabs.structure.scenes[].scene_transcript`를 함께 저장한다.
  - `scene_transcript`는 실제 관찰된 음성/자막/화면 문구만 담고, 분석 요약이나 추정 멘트를 대본처럼 채우지 않는다.
  - scene별 고정/반복 자막은 `overlay_text`로 분리하고, 본문 자막 `on_screen_text`와 섞지 않는다.
  - Spring은 `GET /api/v1/projects/{projectId}/benchmark-analysis/scene-transcripts`에서 최신 완료 분석의 장면별 대본을 typed DTO로 노출한다.
  - 기존 `/benchmark-analysis` 응답은 무거운 transcript payload를 포함하지 않고 분석 화면용 primary surface만 유지한다.
  - `planning_workspace_entered` planning message는 pt.2 detail mode 진입 기록이다.
  - `slot_answer`는 pt.1 슬롯 저장 / 경량 병합 대상으로 보고, 답변마다 blueprint / critic / repair pipeline을 실행하지 않는다.
  - pt.2의 `free_text`, `revision_note`, `refresh_request`도 heavy planning을 즉시 실행하지 않는다.
  - heavy planning은 final generation 직전 1회만 실행한다.
- intake payload에는 공통 고정 입력이 포함된다.
  - `faceExposurePlan: string`
    - canonical value: `face-cam | part-shot | voiceover | no-face`
  - `targetDurationSec: number`
    - UI는 bucket 선택형으로 받고 backend에는 대표 초 값으로 보낸다.
  - `shootPlanned: boolean | null`
    - UI 표시/입력창 토글용 legacy nullable field다.
    - AI fact sheet, planning/generation 품질 판단의 canonical field가 아니다.
  - `shootEnvironment: string`
    - 제작 환경 / 사용 가능 소스 조건을 담는 canonical 촬영 제약이다.
  - `coreMaterial: string`
    - 사용자가 이미 가진 제품 정보, 경험, 참고사항, 제약 메모
- backend canonical category enum은 `PRODUCT_PROMOTION`, `INFORMATION`, `REVIEW`, `TUTORIAL`, `VLOG`, `SELF_NARRATIVE`, `CHALLENGE_MEME`, `INTERVIEW_TALK`다.
- AI runtime은 category profile을 위해 canonical category를 prompt variant로 변환한다.
  - `PRODUCT_PROMOTION` -> `product_promotion`
  - `INFORMATION` -> `information`
  - `REVIEW` -> `review`
  - `TUTORIAL` -> `tutorial`
  - `VLOG` -> `daily_vlog`
  - `SELF_NARRATIVE` -> `self_narrative`
  - `CHALLENGE_MEME` -> `challenge_meme`
  - `INTERVIEW_TALK` -> `interview_talk`
- planning bridge는 이를 `filled_slots`, `product_facts`, generation context로 전달한다.
- `shootEnvironment`가 비어 있으면 fixed input completeness에서 follow-up 대상으로 남긴다.
- backend는 `coreMaterial`을 해석하지 않고 원문으로 전달한다.
- 자유서술 선분류는 AI runtime의 category prompt registry가 category variant와 `pt1_text_field_classifier` 목적에 맞는 `*_pt1_text_field_classifier_prompt`를 선택해 호출한다. 결과는 `source_prefill`로 `canonicalSlotState`와 planning artifacts에 보존한다.
- 카테고리별 prompt 파일은 `src/agent/prompts/planning/categories/<category_slug>/`에 둔다. 현재 planning category-specific bundle은 8개 category variant를 모두 가진다.
- 분류에는 규칙 기반 fallback을 사용하지 않는다. LLM 분류 실패 시 누락 슬롯을 pt.1 질문으로 회수한다.
- planning response는 `canonicalSlotState`를 함께 노출한다.
  - `PRODUCT_PROMOTION` PT1 collection slot: `core_subject`, `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `proof_source`, `cta_goal`, `production_constraints`
  - supporting slot: `target_duration_sec`, `face_plan`, `shoot_environment`, `core_material`
  - `readiness_level`: `BLOCKED | INSUFFICIENT | DRAFTABLE | ACTIONABLE | HIGH_CONFIDENCE`
  - `slot_readiness`: LLM-only field-level readiness score. 각 필드는 `score(0~3)`, `level`, `reason`, `needs_follow_up`, `follow_up_goal`을 포함한다.
  - `source_prefill`: LLM-only direct text classification result. `subject_card`와 `slot_prefill`을 포함할 수 있다.
  - `planning_readiness`: LLM-only aggregate readiness. `can_generate_concept`, `can_generate_filming_guide`, `blocking_slots`, `weak_slots`, `strong_slots`, `overall_score`를 포함한다.
  - readiness 평가는 규칙 fallback을 사용하지 않는다. LLM 평가 실패 시 재시도하고, 끝까지 실패하면 해당 planning activity를 실패시킨다.
  - 수정 요청이 들어오면 `reopened_slots`, `priority_slots`, `revision_target_slots`, `requested_values`를 함께 노출해 어떤 슬롯을 다시 확인 중인지 드러낸다.
  - pt.1 질문 카드 surface는 `clarifyingQuestions` 또는 동등한 typed question list로 제공하며, 필요한 필드 수만큼 모두 노출할 수 있어야 한다.
  - pt.1 질문 prompt는 전체 benchmark raw payload가 아니라 benchmark compact context만 사용한다.
  - pt.1 질문 LLM이 정상 JSON을 반환했지만 target slot 일부를 누락하면 누락 slot만 다시 LLM에 요청한다.
    - 재시도 후에도 누락되면 질문 템플릿으로 보강하지 않고 activity 실패로 남긴다.
    - LLM 호출 실패, timeout, 자유서술 classifier 실패도 대체 질문으로 숨기지 않고 activity 실패로 남긴다.
  - pt.2 projection은 `detail_gap_state`, `next_question`, `ready_to_finalize` surface를 읽을 수 있어야 한다.
  - pt.2 질문 문장은 `clarifyingQuestions[0].question`과 `assistantMessage`에 같은 의미로 노출된다.
  - pt.2 사용자 답변은 `question_text`, `raw_answer`, `slot_key`, `question_id`를 포함해 저장되어야 하며 AI worker는 이를 `pt2_context_evidence`로 `canonicalSlotState`에 반영한다.
    - LLM readiness evaluator는 `pt2_context_evidence`를 교차 슬롯 근거로 사용한다.
    - 예: `proof_source` 질문 답변의 "소파 아래 먼지"와 `core_message` 질문 답변의 "손이 닿지 않는 곳까지 관리된다"는 `hook_point`, `production_constraints` 판단에도 쓰일 수 있다.
    - `planning_readiness.can_generate_filming_guide=true`이고 `planning_readiness.blocking_slots=[]`이면 detail-gap loop는 `detail_gap_state.is_sufficient=true`, `remaining_gap_count=0`, `next_question=null`로 종료한다.
    - `weak_slots`는 optional improvement로 취급하며, MVP에서는 weak slot만 남았다는 이유로 다음 질문을 생성하지 않는다.
    - 특정 slot이 LLM score 2 이상이고 pt.2 답변이 1회 이상 있으면, selector는 blocking list에 남아 있어도 같은 slot을 반복 질문하지 않는다.
- generation execution context는 planning 단계의 `canonicalSlotState`를 함께 전달할 수 있다.
- generation strategy / production surface는 `revision_hints`를 함께 노출한다.
  - `reopened_slots`
  - `scene_rewrite_targets`
  - `script_rewrite_targets`
- reference template 제작 방식은 generation execution context에 아래 optional field를 전달한다.
  - `selectedCreationMode: "reference_template"`
  - `referenceTemplatePreparationId: string | null`
  - `referenceTemplate`: 템플릿 준비 결과. 최상위 key는 `displayFramework`, `slots`, `sourceMappings`, `generationContext`다.
  - `referenceTemplateSlotValues`: 최종 생성 시 사용자가 입력한 slot 값 map이다.
  - AI worker는 `referenceTemplate.generationContext`에 `analysisRawPayload` 원문이 들어오면 contract failure로 처리한다.
  - AI worker는 compact reference template context를 generation strategy와 LLM prompt contract에 주입하되, 기존 `guideContent` / `scriptContent` 결과 shape은 유지한다.
- `selectedCreationMode`가 `reference_template`이 아닌 경우 기존 generation 동작을 유지한다.

## Reference intelligence v1

- Individual output is `reference-individual.v1` and preserves dynamic `summary3Lines`, `timeline`, `frameworkSteps`, `importantMoments`, `techniques`, `metricExplanations`, `style`, and `lenses`. It is derived from the saved structured benchmark result and remains compatible with `temporal.benchmark.v3` and `reference_template.v1`.
- Common output is `reference-common.v1` with only `patterns`, `alternatives`, and `sourceSummaries`; `sourceSummaries.frameworkTree` preserves each source's dynamic framework expansion. Common analysis consumes completed saved individual results only and never downloads or re-analyzes media. Beta requires exactly 2 sources; Pro requires exactly 2 through 5.
- Prompt request/response are text-only, use `phase=PHASE_1|PHASE_2|PHASE_3|PHASE_4|PHASE_5`, `questionNumber`, `status`, and `promptText`, and are each capped at 64 KiB canonical UTF-8.
- Current AI activity lock: `fetchReferenceMetadata` (`reference-metadata.v1`), `analyzeIndividualReference` (`reference-individual-analysis.v1`), `analyzeCommonReference` (`reference-common-analysis.v1`), and `generateReferencePrompt` (`reference-prompt-generation.v1`) run on `reference-intelligence-analysis` under `ReferenceIntelligenceAiWorker`.
- Reference V1 metadata input is `reference-metadata.v1` with required internal `referenceAnalysisId`, `sourceId`, URL/platform/video ID, and `durationSec`. A missing or null YouTube duration is resolved through public YouTube Data API `videos.list` metadata; a missing/null Instagram or TikTok duration is resolved through transient local materialization and ffprobe. YouTube Reference V1 then passes the public URL directly to Gemini and never downloads the video or uses a cookie. Probe failure raises `REFERENCE_ANALYSIS_FAILURE` with `code=METADATA_UNAVAILABLE`; a duration over 180 seconds raises the same type with `code=DURATION_EXCEEDED`. Exhausted transient YouTube API failures retain `METADATA_UNAVAILABLE` with `retryable=true`; other metadata failures are non-retryable.
- Reference V1 analysis sets `analysisContext.referenceMode=REFERENCE_V1` and uses the exact internal namespace `projectId=reference-{referenceAnalysisId}` and `benchmarkSubmissionId=reference-{referenceAnalysisId}`. YouTube Shorts, Instagram Reels, and TikTok videos at or below 180 seconds may use transient local/inline materialization. Only the complete persistent source-video and thumbnail asset-builder calls are suppressed; no Supabase/public asset key or receipt is produced.
- Reference V1 analysis canonicalizes `analysisContext.platformType` from the allowed `YOUTUBE|TIKTOK|INSTAGRAM` values, falling back to the nested source platform when the analysis context omits or aliases it. A canonical `YOUTUBE` always uses the public direct Gemini URL path and does not invoke source materialization.
- Terminal Reference V1 Gemini generation failures emit one ID-bound safe worker marker with `reference_failure_stage=GEMINI|VALIDATION`, an allowlisted inner reason, and application attempt. The marker excludes exception text, source URL, prompts, responses, payloads, credentials, cookies, and tracebacks.
- For Reference V1 TikTok local materialization, a configured readable TikTok cookie is passed to `gallery-dl` and then `yt-dlp` before an unauthenticated public fallback pass. Instagram retains its Apify-first materialization policy.
- Reference source failures use `REFERENCE_ANALYSIS_FAILURE` details `{schemaVersion:"reference-analysis-error.v1",code:METADATA_UNAVAILABLE|DURATION_EXCEEDED|SOURCE_UNAVAILABLE,retryable:boolean,referenceAnalysisId,sourceId,durationSec,maxDurationSec}`. Genuine `SOURCE_UNAVAILABLE` is retryable and bounded by three caller attempts; local materialization itself is not that failure. The analysis engine cleans transient materialization in `finally`, and the hourly AI worker reaper removes only `benchmark_sources` and `benchmark_thumbnails` namespaces whose newest entry mtime is `< now-86400s`.
- `HISTORICAL_SUPERSEDED`: the legacy `delete_ai_owned_reference_work_file.v1` / `reference-work-file-delete.v1` receipt contract remains registered for compatibility but is not part of Reference V1. Reference V1 returns no work-file path, public DTO, cleanup receipt, or Supabase deletion request. Malformed/unknown typed failures are mapped by Backend to `INTERNAL`; Backend owns exactly-once credit release/refund after authorization.

## 문서 수정 시 함께 갱신할 곳

- `docs/generated/workflow-signals.md`
- `docs/generated/api-shapes.md`
- backend 저장소의 같은 이름 문서
- `docs/architecture/temporal-workflow-spec.md`
