# Platform Structure

## 목적

- `src/platform` 패키지의 현재 책임을 실제 코드 기준으로 정리한다.
- `src/domain` 패키지는 agent / pipeline / platform이 함께 쓰는 제품 도메인 규칙을 담는다.
- platform의 공식 역할을 `Temporal/API runtime orchestration`으로 제한한다.
- benchmark / planning / generation / contracts / evaluation / workflow support 경계를 다음 리팩터링 기준으로 고정한다.

## Platform의 공식 역할

`src/platform`은 모델 자체나 저수준 파이프라인 구현 패키지가 아니다. 현재 공식 역할은 아래로 제한한다.

- Temporal worker 진입점
- workflow step orchestration
- backend API contract payload shaping
- benchmark / planning / generation runtime composition
- quality / evaluation gate orchestration

Temporal은 제품 lifecycle orchestration의 필수 경계다. benchmark 분석은 Gemini direct 경로로 고정하며, `src/pipeline` 기반 GPU 분석 병렬화는 active runtime에서 제거했다. 자세한 결정은 `architecture/runtime-orchestration-decisions.md`를 따른다.

다음 책임은 `platform` 밖으로 유지하는 것이 맞다.

- 비디오 다운로드 / OCR / scene capture / framebank 같은 legacy media pipeline 세부 구현
- 프롬프트 원문 저장소 자체. YAML prompt bundle은 `src/agent/prompts/{planning,generation}` 하위에 두며, 카테고리별 prompt는 `planning/categories/<category_slug>` 또는 `generation/categories/<category_slug>`에 둔다.
- 범용 util / settings / logger
- 카테고리, 슬롯, 라벨 같은 shared product domain 규칙

## 파일 책임 표

| 파일 | 현재 책임 | 권장 분류 |
| --- | --- | --- |
| `temporal_worker.py` | Temporal worker 부팅, activity 등록, prewarm | orchestration |
| `contracts.py` | backend-Temporal payload 계약 모델, signal/activity 상수 | contracts |
| `runtime_entrypoints.py` | Temporal activity용 planning/generation 상위 진입점과 결과 surface 합성 | orchestration |
| `runtime_surfaces.py` | planning/generation surface view-model 조립 | orchestration |
| `prompt_budgeting.py` | prompt 길이 budget 및 shrink | shared quality |
| `latency_observability.py` | latency trace/observability helper | shared quality |
| `activities/*.py` | activity entrypoint -> runtime orchestration 호출 | orchestration |
| `workflows/*.py` | workflow 상태전이, step policy, persistence payload | orchestration |

## 제품 런타임 vs QA/Harness 구분

## Shared Domain

`src/domain`은 orchestration이 아니라 제품 도메인 규칙을 담는다. 이 패키지는 `agent`, `pipeline`, `platform`이 모두 참조할 수 있다.

현재 파일:

- `src/domain/category_profiles.py`: 카테고리별 label, required slot, priority slot, QA focus, legacy alias 정규화

### 제품 런타임 파일

- `benchmark_runtime.py`
- `planning/planning_llm_engine.py`
- `planning/planning_runtime_bridge.py`
- `planning/pt1_question_engine.py`
- `planning/slot_readiness.py`
- `generation/generation_runtime.py`
- `generation/generation_context.py`
- `generation/generation_context_compactor.py`
- `generation/generation_filming_guide.py`
- `generation/generation_patch.py`
- `generation/generation_variants.py`
- `generation/generation_artifacts.py`
- `contracts.py`
- `runtime_entrypoints.py`
- `runtime_surfaces.py`
- `activities/*`
- `workflows/*`

### QA / Harness 성격이 강한 파일

- `evaluation/benchmark_fixture_library.py`
- `evaluation/evaluation_fixture_sets.py`

### 경계성 파일

- `evaluation/evaluation_policy.py`
- `evaluation/evaluation_trace.py`

이 둘은 제품 런타임에도 사용되지만, 품질 게이트와 평가 스키마를 담기 때문에 `platform/evaluation` 후보로 분리하는 것이 맞다.

## 하위 패키지 후보

### `platform/benchmark`

- `benchmark/benchmark_runtime.py`
- `benchmark/engine_resolver.py`
- `benchmark/engines/gemini_direct_engine.py`
- `benchmark/normalizers/gemini_frontend_analysis.py`
- `benchmark/source_materializer.py`
- `benchmark/apify_social_video_uri.py`
- `benchmark/gemini_video_inputs.py`
- `benchmark/trusted_video_download.py`
- `benchmark/gemini_files_fallback.py`

Benchmark transcript pipeline은 기존 Benchmark 호환 경계다. Reference V1은 이 pipeline을 호출하지 않고 원본 영상 단일 Gemini 호출을 사용한다.

- source materialization은 `source.webm`과 `muted_ocr.webm`을 같은 benchmark submission asset 폴더에 만든다.
- Instagram/TikTok external-URI feature flag가 활성화되면 source materializer는 로컬 작업 디렉터리 대신 trusted Apify HTTPS URI와 duration/KVS cleanup metadata를 반환한다. Instagram은 `videoUrl`, TikTok은 `videoMeta.downloadAddr` 우선 및 `mediaUrls[0]` 대체 규칙을 가진다.
- `gemini_direct_engine.py`는 social URI에 한해 direct `FileData` 입력, retryable failure 뒤 한 번의 refreshed URI, 그 뒤 한 번의 bounded download와 serialized Gemini Files fallback을 조정한다. 일반 YouTube/local candidate retry 및 분석 parser/schema validator는 이 전환과 독립적으로 유지한다.
- `apify_social_video_uri.py`는 TikTok KVS record handle 검증과 best-effort cleanup을, `trusted_video_download.py`는 최대 byte 제한 streaming download를, `gemini_files_fallback.py`는 upload/unlink/provider-file-delete lifecycle을 담당한다. URI와 credential은 runtime log/persistence surface에 포함하지 않는다.
- Reference V1은 speech probe, subtitle OCR, narration prompt를 사용하지 않고 원본 영상 단일 Gemini 호출에서 unified transcript를 생성한다.
- scene orchestration은 canonical `frameworkStages`와 `transcriptSegments`를 검증하는 경계만 담당한다.

### `platform/reference_ideation` — 2026-09-07

- `reference_ideation/runtime.py`: 두 핵심 요약에서 네 기획을 생성하는 프롬프트·검증·LLM 호출 조합. 기존 `reference_intelligence/ideation.py`의 내용 그대로 이동했다.
- `reference_ideation/activities.py`: `analyzeReferenceIdeation` 전용 Temporal 진입점. 기존 activity envelope와 attempt helper를 유지한다.
- 일반분석 실행과 과거 Common 결과 validator/read-only prompt 변환은 `reference_intelligence`/`activities/reference_intelligence_activities.py`에 보존한다. Common 신규 생성 activity와 전용 generator는 제거하며, 기획 생성은 일반분석 실행 함수를 호출하지 않는다.
- 활성 activity는 `analyzeReferenceIdeation`으로 한정하고, `reference-intelligence-analysis` queue와 일반분석 등록은 유지한다. 과거 Common 실행을 되살리는 등록·entrypoint·문서는 남기지 않는다.

### `platform/planning`

- `planning/planning_llm_engine.py`
- `planning/planning_runtime_bridge.py`
- `planning/pt1_question_engine.py`
- `planning/pt1_question_profiles.py`
- `planning/slot_readiness.py`

### `platform/generation`

- `generation/generation_runtime.py`
- `generation/generation_context.py`
- `generation/generation_context_compactor.py`
- `generation/generation_filming_guide.py`
- `generation/generation_patch.py`
- `generation/generation_variants.py`
- `generation/generation_artifacts.py`

### `platform/contracts`

- `contracts.py`
- `workflows/persistence_payloads.py`
- `workflows/models.py`

### `platform/evaluation`

- `evaluation/evaluation_policy.py`
- `evaluation/evaluation_trace.py`
- `evaluation/evaluation_fixture_sets.py`
- `evaluation/benchmark_fixture_library.py`

## 2026-04-21 정리 상태

- `src/platform/*.py` compatibility shim은 저장소 내부 사용처가 0인 상태에서 제거했다.
- canonical import는 `src.platform.benchmark.*`, `src.platform.planning.*`, `src.platform.generation.*`, `src.platform.evaluation.*`, `src.domain.category_profiles`로 통일한다.
- 외부 스크립트/과거 브랜치 호환이 필요하면 shim 재도입이 아니라 import migration으로 처리한다.

## `planning_llm_engine.py` stage 책임 분해

현재 stage 흐름은 아래와 같다.

1. `reference_forensics`
- benchmark / deep dive / intake context에서 참고 차원을 추출한다.

2. `selection_policy`
- 무엇을 빌리고 무엇을 피할지 선택 원칙을 만든다.

3. `angle_explorer`
- 여러 creative angle 후보를 만든다.

4. `angle_judge`
- winning angle과 brief review를 선택한다.

5. `blueprint_builder`
- evidence pack, storyboard rewrite, filming guide blueprint, script blueprint를 만든다.

6. `quality_critic`
- selection/originality/production/hook/proof/cta/brand voice를 병렬 critic으로 심사한다.

7. `blueprint_repair`
- critic blocker가 있으면 blueprint를 수리한다.

8. `quality_critic_recheck`
- repair 이후 blocker를 재평가한다.

9. `execution_polish`
- 실행 세부를 보강한다.

10. `clarifying_question_polish`
- follow-up 질문을 보정한다.

평가:

- 이 파일은 현재 `planning candidate generation + judging + QA + repair + question override`를 모두 갖고 있다.
- 기능상 문제는 없지만 stage 수가 많고 수정 축이 다양하다.
- 다음 분리 후보는 `planning_candidate_engine`, `planning_quality_critic`, `planning_question_polish` 3갈래다.

## `pt1_question_engine.py`와 `slot_readiness.py` 경계

### `pt1_question_engine.py`

- user intake 요약
- benchmark compact context 조립
- 자유서술 텍스트 1회 분류
- slot state 계산
- PT1 질문 생성 / LLM 누락 슬롯 재시도 / hydrate

즉, 질문 설계와 질문 surface 책임이다.

### `slot_readiness.py`

- 이미 채워진 slot과 context summary를 기반으로
- LLM-only readiness score와 planning readiness를 평가한다.

즉, 질문 생성기가 아니라 readiness evaluator다.

### 경계 결론

- `pt1_question_engine.py`는 “무엇을 물어볼지”를 결정한다.
- `slot_readiness.py`는 “지금 정보로 기획을 진행해도 되는지”를 판단한다.
- 현재 경계는 의미상 맞다. 다만 `pt1_question_engine.py`가 readiness 호출까지 직접 들고 있어 orchestration이 두꺼운 편이다.
- 다음 단계에서는 `PT1QuestionOrchestrator`와 `TextFieldClassifier`를 분리하면 더 명확해진다.

## rename 후보

### `runtime_entrypoints.py`

문제:

- 파일명이 너무 넓다.
- 실제로는 아무 runtime logic이나 다 들어 있는 파일이 아니라 planning/generation 결과 진입점이다.

후보:

- `project_runtime_orchestrator.py`
- `planning_generation_runtime.py`
- `activity_runtime_orchestrator.py`

가장 보수적인 후보는 `project_runtime_orchestrator.py`다.

### `runtime_surfaces.py`

현재 의미는 “runtime surface view-model builder”라서 비교적 맞다.
이 파일은 기존 `runtime_logic.py`에서 이름만 정리된 orchestration 진입점이다.

## 현재 결론

- `src/platform`은 이미 기능 축별 묶음이 보이지만, 파일이 루트에 평평하게 쌓여 있어서 책임 파악 비용이 크다.
- 지금 단계에서 바로 물리 이동까지 하지 않아도 된다.
- 먼저 문서 기준을 고정하고, 이후 `benchmark / planning / generation / evaluation / contracts / orchestration` 하위 패키지로 천천히 옮기는 것이 안전하다.
