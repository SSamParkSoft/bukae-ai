# 레퍼런스 전체 타임라인 보존 및 캡처 수정 계획

## 목표

벤치마크 분석에서 확정된 레퍼런스 영상의 전체 씬 타임라인을 Step3와 Step4에서 변경하지 않고 보존한다. Step4는 전체 길이, 씬 개수, 씬 순서, 씬 경계를 재구성하지 않으며, 각 씬의 실제 원본 시간 범위에서 캡처한다.

## 확정 계약

- 최초 씬 구분은 Gemini가 원본 영상 전체를 보고 결정한다.
- 씬별 최대 길이는 10초지만 10초는 목표 길이가 아니다. 실제 씬은 서로 다른 길이를 가질 수 있다.
- 서버는 전체 구간 포함 여부, 공백, 씬 최대 길이 등 구조적 조건을 검증한다.
- 모델 결과가 유효하지 않으면 Gemini에 재수정을 요청한다.
- 재시도 후에도 유효하지 않으면 명시적으로 실패한다. Python이 씬을 중간 지점에서 임의 분할하지 않는다.
- canonical source는 최초 Gemini raw 응답이 아니라 최종 후처리된 `benchmark_scene_transcripts.scenes`다.
- Step3와 Step4는 canonical scene의 `sceneNumber`, 순서, `timeRange`, 시작·종료 시간을 변경하지 않는다.
- Step3의 LLM은 대본·역할·오버레이 등 의미 필드만 작성하며 canonical scene time을 변경할 수 없다.
- Step4에는 전체 영상 60초 제한을 적용하지 않는다.
- Step4는 씬을 10초로 늘리거나, 10초 단위로 합치거나, 다시 분할하지 않는다.
- 캡처 수는 각 canonical scene의 실제 길이별로 계산하며 씬당 최대 4장이다.
- 사용자 의도에 맞게 정확히 5초인 씬은 3장, 10초인 씬은 4장을 캡처한다.
- 전체 캡처 수는 영상 길이로 미리 고정하지 않는다. 실제 씬 구성에 따라 결정된다.

## 현재 동작과 차이

1. 벤치마크 repair 이후 Python이 긴 씬을 산술적 중간 지점에서 분할하고 재번호를 부여할 수 있다.
2. 초기 Gemini 프롬프트에는 모든 씬이 10초 이하여야 한다는 규칙이 명확하지 않고 repair 프롬프트에만 있다.
3. Step3 runtime과 contract가 여러 위치에서 씬을 16개로 자른다.
4. Step3 adaptation LLM과 사용자 display payload의 `timeRange`가 canonical 시간을 덮어쓸 수 있다.
5. Step4 builder가 전체 타임라인을 최대 60초로 압축하고 모든 씬 범위를 다시 계산한다.
6. output validator가 일반 생성과 레퍼런스 템플릿을 구분하지 않고 60초 초과 결과를 거부한다.
7. 현재 캡처 계산식은 `ceil(duration / 2.5)`이므로 정확히 5초인 씬은 2장이다. 요구사항인 3장과 다르다.

## 구현 계획

### Slice 1. 벤치마크 씬 결정권을 모델에 일원화

**변경 파일**

- `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`
- `src/platform/benchmark/engines/gemini_direct_engine.py`
- `tests/test_gemini_direct_engine_repair_loop.py`

**TDD**

1. 최초 분석 프롬프트에 모든 씬 최대 10초, 전체 원본 타임라인 포함, 장면 의미에 따른 경계 선택 조건이 포함되는 테스트를 추가한다.
2. 잘못된 scene count 또는 10초 초과 씬을 모델 repair로 다시 요청하는 기존 테스트를 유지·강화한다.
3. repair budget을 모두 사용한 뒤 Python이 midpoint scene을 생성하지 않고 명시적으로 검증 실패하는 테스트를 먼저 작성한다.

**구현**

- `_expand_repaired_scenes_for_minimum_count`, `_split_repaired_scene` 계열의 deterministic semantic split fallback을 제거한다.
- 기존 coverage/gap/max-duration/min-count 검증은 유지한다.
- 재시도 소진 시 기존 오류 계층과 로깅 관례에 맞는 명시적 실패를 반환한다.

**완료 조건**

- 최종 canonical scene boundary는 모델 응답과 transcript 정렬 결과로만 구성되고, Python midpoint split은 존재하지 않는다.

### Slice 2. Step3 전체 canonical scene 계약 보존

**변경 파일**

- `src/platform/reference_template/contracts.py`
- `src/platform/reference_template/runtime.py`
- `tests/test_reference_template.py`

**TDD**

1. 현실적인 3분/high-cut fixture(최소 36~50개 canonical scene)를 넣었을 때 display framework, adaptation drafts, adapted scenes, generation context에 모든 씬이 남는 테스트를 추가한다.
2. Step3 LLM이 다른 `timeRange`를 반환해도 canonical timeline의 값이 유지되는 adversarial 테스트를 추가한다.
3. 사용자가 대본을 수정하거나 일부 표시 필드를 제출해도 canonical `sceneNumber/timeRange`가 유지되는 테스트를 추가한다.
4. 누락·중복·알 수 없는 scene number가 조용히 삭제되지 않고 기존 validation convention에 맞게 실패하는 테스트를 추가한다.

**구현**

- `_PROMPT_SCENE_LIMIT=16`, `MAX_DISPLAY_SCENES=16`, `MAX_SCENE_ADAPTATION_DRAFTS=16` 및 관련 slice를 제거한다.
- 프롬프트 컨텍스트 크기는 씬 삭제가 아니라 씬별 의미 필드 compacting으로 관리한다. 36~50씬 fixture의 실제 모델 입력·출력 토큰 수와 configured model limit을 기록해 실행 가능한 상한을 확인한다.
- `_normalize_llm_scene_adaptation_drafts`는 LLM `timeRange`를 신뢰하지 않고 canonical timeline의 range를 사용한다.
- `_coerce_user_display_framework`도 base canonical time을 우선하며 사용자 입력으로 덮어쓰지 않는다.
- scene set의 1:1 대응을 검증한다.

**완료 조건**

- Step3 입력 canonical scene 수와 Step3 출력 scene 수가 동일하고 모든 시간 범위가 동일하다.

### Slice 3. Step4 전체 길이와 씬 범위 보존

**변경 파일**

- `src/platform/generation/reference_template_filming_guide_builder.py`
- `src/utils/artifact_validation.py`
- `src/platform/generation/generation_output_builder.py`
- `tests/test_reference_template.py`
- `tests/test_artifact_validation.py`

**TDD**

1. 16개 × 5초 canonical scene이 60초가 아니라 전체 80초로 유지되는 테스트로 기존 압축 테스트를 교체한다.
2. 첫 씬과 마지막 씬을 포함한 모든 `time_range`가 입력과 동일한지 비교한다.
3. 내부에서 설정된 trusted reference-template validation context에서는 80초 결과가 validation을 통과하는 테스트를 추가한다.
4. 일반 생성의 80초 결과는 기존 15~60초 정책에 따라 계속 실패하는 회귀 테스트를 추가한다.
5. 일반 생성 결과가 timeline-preservation meta를 위조해도 80초 검증을 우회할 수 없는 trust-boundary 회귀 테스트를 추가한다.

**구현**

- reference-template 두 builder 경로에서 `min(60, ...)` 제한과 `_fit_reference_template_scene_durations()` 호출을 제거한다.
- `target_duration_sec`는 canonical timeline의 실제 종료 시간 또는 보존된 전체 길이를 사용한다.
- `GenerationOutputBuilder`가 생성 결과 자체가 아닌 trusted `validation_context`에 reference-template strategy/preservation flag를 설정한다.
- artifact validation은 trusted validation context가 reference-template임을 확인할 때만 양수 전체 길이를 허용한다. 모델 또는 guide가 반환한 `meta`는 예외 판단에 사용하지 않는다.
- 일반 생성의 15~60초 제한은 유지한다.

**완료 조건**

- Step4 scene count/range/전체 길이가 Step3 canonical timeline과 동일하다.

### Slice 4. 원본 씬별 캡처 개수와 위치 보장

**변경 파일**

- `src/platform/generation/reference_captures.py`
- `tests/test_generation_reference_captures.py`

**TDD**

1. 정확히 5초인 씬은 3장, 10초인 씬은 4장을 반환하는 테스트를 추가한다.
2. 60초 이후의 씬(예: 90~95초)이 원본 영상의 90초 이후 FFmpeg timestamp로 캡처되는 테스트를 추가한다.
3. 서로 다른 길이의 씬을 섞어 전체 캡처 수가 각 씬별 합산으로 결정되는 테스트를 추가한다.
4. 캡처 timestamp가 각 canonical scene의 half-open 범위 `start <= timestamp < end` 안에 있고 씬 간 시간 범위를 넘나들지 않는지 검증한다.
5. AI hint가 정확히 `end`와 일치할 때 거부되거나 endpoint epsilon만큼 내부로 보정되어 다음 씬 프레임을 캡처하지 않는 테스트를 추가한다.

**구현**

- 요구된 경계값을 만족하도록 씬별 capture limit 계산을 조정한다. 기준 후보는 `min(4, floor(duration / 2.5) + 1)`이며 0초·부동소수점 경계 처리를 테스트로 고정한다.
- 캡처 window는 변경되지 않은 Step4 canonical scene `time_range`를 사용한다.
- timestamp 검증은 종료점을 포함하지 않는 half-open 구간으로 바꾸고, fallback sampling도 종료 경계 프레임을 선택하지 않도록 한다.
- FFmpeg 추출과 업로드 흐름은 유지한다.

**완료 조건**

- 5초=3장, 10초=4장이고, 60초 이후 원본 구간도 정확히 캡처된다.

### Slice 5. 통합 검증 및 장시간 영상 안전성 확인

**검증 명령**

```bash
./venv/bin/python -m unittest tests.test_reference_template tests.test_gemini_direct_engine_repair_loop
./venv/bin/python -m pytest -q tests/test_generation_reference_captures.py tests/test_artifact_validation.py
./venv/bin/python -m unittest discover -s tests
```

**수동/스모크 검증**

- 60초 초과 레퍼런스 fixture로 Step3 scene count/range와 Step4 scene count/range를 비교한다.
- 60초 이후 장면의 실제 캡처 파일이 올바른 원본 프레임인지 확인한다.
- 실제 ffmpeg가 설치된 환경에서 장시간 영상 캡처를 실행한다.
- 장면 수 증가에 따른 payload 크기, Supabase 업로드 수, 실행시간, director-comment enrichment 비용을 기록한다.

## 현재 확인된 실행 환경

- 저장소 venv: Python 3.11.15, pytest 9.0.3
- ffmpeg: 8.0.1
- 시스템 Python 3.9.6에는 pytest가 없으므로 저장소 `venv`를 사용한다.
- 현재 worktree는 깨끗하지만 branch가 `feat/history-credit-mvp`이며 upstream이 삭제된 상태다.
- 구현 전 규칙에 따라 `develop` 최신화 후 새 task branch를 생성해야 한다.

## 기존 테스트 기준선

- capture + artifact 관련 39개 테스트는 통과했다.
- reference + repair 관련 48개 중 1개가 기존 상태에서도 실패한다.
- 기존 실패: `test_requests_repair_when_sub_forty_second_video_is_over_compressed`
- 차이: progress percentage 실제 `[84, 88, 92]`, 기대 `[82, 84, 88]`
- 구현 변경과 무관한 baseline failure로 분리 기록하며, 원인을 확인하지 않고 이번 변경의 성공으로 오인하지 않는다.

## 리스크와 비범위

- 장시간 영상은 `씬 수 × 최대 4장`까지 캡처와 업로드가 증가한다. 이번 요구사항에서는 임의의 전체 캡처 상한을 추가하지 않는다.
- 비용·시간 문제가 관찰되면 씬을 삭제하지 않고 별도의 제품 정책으로 캡처 예산을 논의한다.
- transcript alignment가 canonical benchmark scene의 경계를 일부 조정하는 현재 동작은 유지한다. 보존 기준은 이 후처리가 끝난 최종 `benchmark_scene_transcripts.scenes`다.
- generic generation의 15~60초 제한은 변경하지 않는다.
- frontend/backend/PDF가 60초 또는 16씬을 가정하는지는 통합 전에 별도로 계약 점검한다. 해당 저장소 수정은 현재 AI 작업 범위에 포함하지 않는다.

## 구현 전 Git 절차

1. `git status`와 사용자 변경을 다시 확인한다.
2. 현재 untracked plan 파일을 보존한 상태에서 `develop`으로 전환되는지 확인하고, 충돌 가능성이 있으면 먼저 안전하게 보존한다.
3. `develop`으로 전환하고 최신 `origin/develop`을 pull한다.
4. `develop`에서 전용 task branch를 생성한다.
5. stale `feat/history-credit-mvp` branch에서는 구현을 시작하지 않는다.
6. 각 slice별 TDD·구현·검증 후 한국어 convention에 맞춰 의미 있는 커밋을 생성한다.
