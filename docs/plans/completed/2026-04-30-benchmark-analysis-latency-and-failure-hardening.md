# Benchmark Analysis Latency and Failure Hardening Plan

작성일: 2026-04-30  
상태: Completed  
대상 repo: `bukae-ai`  
관련 영역: benchmark video analysis, Ray actor lanes, FrameBank, YOLO/OCR/CLIP, scene summary, grounded deep dive, Temporal activity failure handling

## 1. 배경

현재 benchmark 분석은 URL 입력 후 영상 다운로드, 썸네일 분석, Vision/Audio/OCR 분석, FrameBank, YOLO/OCR/CLIP 보강, scene summary, scene capture, deep dive, 최종 payload assembly를 한 번의 분석 결과로 반환한다.

프론트/API 계약상 지금은 분석 결과를 여러 번 나눠 보내지 않는다. 즉 `analysisRawPayload`, `benchmarkProfile`, `benchmarkDna`, `normalizedAnalysisTabs` 등 화면과 다음 단계에 필요한 정보를 하나의 완료 결과로 저장해야 한다.

따라서 이번 고도화의 목표는 다음이다.

- API 응답 계약은 유지한다.
- 사용자가 보는 최종 결과에 저품질 fallback을 섞지 않는다.
- 핵심 분석 단계가 실패하면 fallback 성공으로 포장하지 않고 작업 실패로 기록한다.
- 초기 운영 단계에서는 retry를 넣지 않고, 실패 stage를 정확히 관측한 뒤 데이터 기반으로 제한 retry를 별도 도입한다.
- 분석 시간은 줄이되, 검증 가능한 근거와 최종 산출물 품질을 낮추지 않는다.
- 최종 분석 결과 payload는 한 번에 저장하되, 프론트 polling용 진행 상태 snapshot은 작게 별도 저장할 수 있다.

## 2. 현재 코드 기준 실행 구조

현재 `src/platform/benchmark/benchmark_runtime.py`의 주요 실행 순서는 다음이다.

1. source download / source asset publish / thumbnail asset publish
2. thumbnail image analysis
3. Ray runtime bootstrap
4. `run_analysis_tasks()`로 Vision lane과 Audio/OCR lane 실행
5. FrameBank 생성
6. FrameBank 기반 object detection
7. FrameBank 기반 OCR
8. CLIP classification
9. metrics / content classification / scene keyframe pack 생성
10. Gemini scene summary 또는 선택적 local VLM backend
11. scene capture publish
12. benchmark profile / DNA / risk report 생성
13. breakdown / normalized tabs 생성
14. grounded deep dive 생성
15. 최종 response assembly

병렬화가 이미 적용된 부분:

- Vision lane과 Audio/OCR lane은 GPU가 2개 이상이면 병렬 실행된다.
- Ray actor pool이 켜져 있으면 Vision, Audio/OCR, CLIP actor를 warmup한다.

아직 병목 가능성이 큰 부분:

- FrameBank 이후 object detection, OCR, CLIP이 순차 실행된다.
- scene summary와 deep dive는 외부 LLM 호출이므로 네트워크 지연에 민감하다.
- Scene Detection fallback은 영상 전체를 여러 번 스캔할 수 있다.
- FrameBank는 sample point마다 random seek를 수행하므로 프레임 수가 많을수록 비용이 커진다.

## 3. 운영 원칙

### 3.1 단일 완료 payload 유지

이번 단계에서는 분석 결과를 부분 완료로 프론트에 보내지 않는다.

유지할 원칙:

- `analysisStatus=COMPLETED`는 화면에 필요한 주요 분석과 다음 planning 단계에 필요한 context가 모두 준비된 상태여야 한다.
- `analysisRawPayload`는 여전히 한 번에 저장한다.
- deep dive나 scene summary를 분리 전송하는 구조는 다음 단계 작업으로 남긴다.
- 단, 내부 구현에서는 병렬 실행과 진행 상태 저장을 사용할 수 있다.

### 3.2 저품질 fallback 성공 금지

기존 코드에는 실패 시 heuristic/fallback payload를 만들어 파이프라인을 이어가는 구간이 있다. 이 방식은 운영 안정성에는 유리하지만, 사용자가 보는 결과 품질을 낮출 수 있다.

새 정책:

- 화면에 노출되는 핵심 분석값은 fallback으로 성공 처리하지 않는다.
- 핵심 분석값이 비어 있거나 품질 계약을 만족하지 못하면 즉시 `FAILED`로 종료한다.
- 실패 메시지는 사용자에게 “분석 생성에 실패했습니다. 다시 시도해 주세요.” 수준으로 단순화하고, 내부 로그에는 stage, error type, payload key를 남긴다.

핵심 분석값:

- `benchmarkProfile`
- `benchmarkDna`
- `normalizedAnalysisTabs`
- `analysisEvidenceSummary`
- `generationValidationContext`
- `benchmarkBreakdown`
- `scene_captures` 또는 scene evidence를 대체할 수 있는 명확한 visual evidence

### 3.3 초기 정책은 retry 없는 fail-fast다

초기 고도화에서는 retry를 넣지 않는다. 먼저 fallback 성공을 차단하고, 어느 stage에서 실제 실패가 발생하는지 정확히 관측한다.

이유:

- retry가 들어가면 실제 장애 stage와 실패율이 흐려질 수 있다.
- 유료 사용자에게 저품질 fallback 결과를 성공으로 제공하는 것보다 명확한 실패가 낫다.
- retry는 비용과 처리 시간을 늘리므로, 실제 회복률이 높은 오류에만 나중에 붙여야 한다.

즉시 실패 대상:

- source URL이 비어 있음
- 다운로드 권한 없음 / 비공개 영상 / 삭제 영상
- 영상 파일 손상
- 필수 schema validation 실패
- FrameBank가 비어 있어 핵심 visual evidence가 없는 상태
- normalized tab 생성 결과가 비어 있음
- 핵심 field에 fallback/heuristic source가 들어간 상태
- Required stage에서 빈 결과 또는 품질 gate 실패가 발생한 상태

향후 retry 도입 후보:

- Gemini API timeout / 5xx / quota burst
- Supabase upload transient failure
- 영상 다운로드 일시 실패
- Ray actor task 일시 실패
- Frame read 일부 실패

단, retry는 stage별 실측 회복률을 본 뒤 별도 작업으로 도입한다.

## 4. 목표

### 4.1 latency 목표

현 단계 목표:

- benchmark 분석 평균 시간을 20~35% 줄인다.
- 단일 요청 payload 계약은 유지한다.
- 영상 분석 품질 저하 없이 순차 대기 시간을 줄인다.

우선 측정 기준:

- `benchmark_stage_timings[].latency_ms`
- stage별 P50/P90/P95
- Ray actor lane별 처리 시간
- LLM 호출별 elapsed_ms
- 실패 전까지의 stage별 총 시간

### 4.2 품질 목표

- fallback heuristic 결과가 최종 사용자 화면에 성공 결과로 노출되지 않게 한다.
- 분석 결과가 비었거나 약한 경우 성공보다 실패가 낫다.
- 실패는 polling에서 즉시 알 수 있는 상태로 저장한다.
- 내부 운영자는 어느 stage에서 실패했는지 바로 추적할 수 있어야 한다.

### 4.3 운영 목표

- 실패율을 stage별로 볼 수 있게 한다.
- 분석이 오래 걸리는 원인을 로그만으로 판단할 수 있게 한다.
- `COMPLETED`와 `FAILED`의 의미를 제품/운영/프론트가 동일하게 이해하게 한다.

## 5. 제안 아키텍처

### 5.1 Stage contract 도입

각 benchmark stage는 아래 공통 계약을 가져야 한다.

```python
{
    "stage": "frame_bank_object_enhancement",
    "required": True,
    "status": "COMPLETED|FAILED|SKIPPED",
    "latency_ms": 1234,
    "attempt": 1,
    "max_attempts": 1,
    "failure_category": "",
    "error_type": "",
    "error_message": "",
    "quality_gate": {
        "passed": True,
        "reason": "",
        "required_keys": ["object_timeline"],
        "missing_keys": []
    }
}
```

효과:

- 현재 `benchmark_stage_timings`가 단순 timing 중심이라면, 앞으로는 품질 gate와 실패 원인까지 포함한다.
- Temporal activity 실패 시 마지막으로 성공한 stage와 실패 stage를 알 수 있다.

### 5.2 Required / Optional stage 분리

모든 stage가 같은 중요도를 갖지 않는다. fallback 금지 정책을 적용하려면 stage 등급을 먼저 나눠야 한다.

| Stage | 등급 | 실패 시 정책 |
| --- | --- | --- |
| source download | Required | 실패 |
| thumbnail asset publish | Optional | 실패해도 분석 계속 가능 |
| thumbnail analysis | Optional+ | 실패 시 unavailable 가능. 단 핵심 분석 완료에는 영향 없음 |
| scene detection | Required | 실패 |
| STT/VAD | Required for audio-bearing video | 오디오 없음은 성공. 오디오 있는데 실패하면 실패 |
| FrameBank | Required when enabled | 실패 |
| object detection | Required | 실패 |
| OCR | Required for text analysis | 실패. 단 자막 없는 영상은 empty success 가능 |
| CLIP | Required | 실패 |
| content classification | Required | 실패 |
| Gemini scene summary / optional local VLM backend | Required | 실패 |
| scene capture publish | Optional+ | 일부 실패 허용 여부 별도 정책. 전체 0장이면 실패 검토 |
| benchmark profile/DNA | Required | 실패 |
| normalized tabs | Required | 실패 |
| grounded deep dive | Required under current single payload contract | 실패 |
| response assembly | Required | 실패 |

`Optional+`는 사용자 화면 품질에 영향을 주지만, 핵심 분석 자체는 완성될 수 있는 단계다. 이 등급은 운영 정책에 따라 Required로 승격할 수 있다.

### 5.3 Low-quality fallback 제거 방식

코드에서 fallback을 즉시 제거하면 장애가 크게 증가할 수 있다. 단계적으로 바꾼다.

1. fallback payload에 `qualitySource=fallback|heuristic|llm|deterministic`를 붙인다.
2. final assembly 전 quality gate에서 `fallback` 또는 `heuristic`이 핵심 필드에 들어갔는지 검사한다.
3. 핵심 필드가 fallback이면 즉시 `BenchmarkAnalysisQualityError`를 발생시켜 activity를 실패시킨다.
4. Spring persistence는 실패 상태와 사용자 안내 메시지를 저장한다.

이렇게 하면 내부 복구용 fallback은 유지하되, 사용자에게 저품질 결과가 성공으로 나가는 것을 막을 수 있다.

### 5.4 내부 병렬화 유지

API 응답은 한 번에 보내더라도 내부 병렬화는 적극적으로 사용한다.

가장 먼저 적용할 대상:

- FrameBank 이후 object detection
- FrameBank 이후 OCR
- FrameBank 이후 CLIP classification

현재는 이 셋이 순차 실행된다. 개선 후에는 Ray ObjectRef를 동시에 생성하고 한 번에 회수한다.

목표 실행 형태:

```python
object_ref = pool.submit_object_detection_from_frame_bank(...)
ocr_ref = pool.submit_ocr_from_frame_bank(...)
clip_ref = pool.submit_clip_from_frame_bank(...)

enhanced_objects, enhanced_ocr, clip_result = ray.get([object_ref, ocr_ref, clip_ref])
```

현재 `AnalysisLanePool`의 public method는 내부에서 즉시 `ray.get()`을 호출한다. 따라서 async submit method를 추가해야 한다.

필요한 API:

- `submit_clip_classification_from_frame_bank()`
- `submit_object_detection_from_frame_bank()`
- `submit_ocr_from_frame_bank()`
- `collect_framebank_enhancements()`

### 5.5 진행 상태 snapshot 도입

최종 분석 결과 payload는 단일 저장을 유지한다. 대신 프론트 polling이 현재 진행 단계를 알 수 있도록 작은 progress snapshot을 별도로 저장한다.

권장 응답 필드:

```json
{
  "analysisStatus": "PROCESSING",
    "analysisProgress": {
    "stage": "frame_bank",
    "stageLabel": "영상 핵심 프레임을 추출하고 있습니다.",
    "stageIndex": 5,
    "stageTotal": 16,
    "percent": 38,
    "startedAt": "2026-04-30T12:00:00",
    "updatedAt": "2026-04-30T12:01:12",
    "elapsedMs": 72123,
    "lastCompletedStage": "vision_audio_lanes"
  }
}
```

저장 위치 후보:

- 1차 구현은 `benchmark_submissions.progress_detail`에 project/submission 기준 latest snapshot을 저장한다.
- `benchmark_analyses`는 완료 결과를 담는 테이블로 유지한다.
- 이후 stage별 상세 이력이 필요해지면 `benchmark_analysis_progress` 별도 테이블을 검토한다.

진행 상태 갱신 방식:

- 1차 구현은 제출 직후 `queued`, 실패 시 `FAILED` progress snapshot을 저장한다.
- workflow가 아는 큰 단계는 `updateBenchmarkProgress` persistence activity로 DB에 저장한다.
- Python benchmark runtime 내부 stage는 `activity.heartbeat()`와 구조화 로그로 먼저 노출한다.
- Python 내부 stage를 프론트 polling DB snapshot까지 실시간으로 연결하려면 stage split 또는 별도 progress ingest endpoint가 필요하다.
- 프론트는 기존 `GET /api/v1/projects/{projectId}/benchmark-analysis` polling 응답에서 `analysisProgress`를 읽는다.
- 최종 완료 시 `analysisStatus=COMPLETED`, `analysisProgress=null` 또는 final summary로 전환한다.
- 실패 시 `analysisStatus=FAILED`, `analysisProgress.failureStage`, `analysisProgress.failureCategory`, `analysisProgress.userMessage`를 제공한다.

주의:

- stage마다 DB write를 너무 자주 하면 오히려 비용이 커진다.
- stage 시작/완료 단위, 또는 최소 3~5초 throttle을 둔다.
- progress는 사용자 안내용이며, 최종 결과 데이터의 source가 되어서는 안 된다.

### 5.6 Quality gate 도입

최종 성공 전 필수 필드를 검증한다.

필수 gate 예시:

```python
required_gates = [
    assert_non_empty("benchmark_profile"),
    assert_non_empty("benchmark_dna"),
    assert_non_empty("benchmark_breakdown"),
    assert_normalized_tabs_ready(["thumbnail", "hook", "structure"]),
    assert_generation_validation_context_ready(),
    assert_no_core_fallback_sources(),
]
```

실패 예시:

- `normalized_analysis_tabs.structure.status != "ready"`
- `benchmark_profile`이 빈 dict
- `benchmark_breakdown.scenes`가 비어 있음
- `total_cuts <= 0`
- `analysis_evidence_summary`가 비어 있음
- scene summary payload status가 fallback인데 scene summary가 Required인 설정

## 6. 구체 최적화 계획

### Phase 1. 관측 강화와 진행 상태 노출

목표: 병목을 정확히 보고, fallback이 어디서 섞이는지 확인한다.

작업:

- `benchmark_stage_timings`에 `attempt`, `required`, `quality_source`, `quality_gate_passed` 추가
- 각 analyzer 결과에 `inference_source`, `quality_source` 표준화
- FrameBank 후처리 stage별 latency를 분리 기록
- LLM scene summary와 deep dive에 prompt length, image count 기록
- 실패 시 `failure_category`, `stage` 기록
- `analysisProgress` API surface 추가
- benchmark 분석 시작 시 `PROCESSING` 상태 row 또는 progress row 생성
- stage 시작/완료 시 progress snapshot 갱신
- `GET /benchmark-analysis` pending 응답에도 현재 stage를 포함

완료 기준:

- 운영 로그만으로 가장 느린 stage TOP 3를 알 수 있다.
- fallback/heuristic이 최종 payload에 섞였는지 알 수 있다.
- 프론트 polling 화면에서 현재 분석 단계와 대략적인 진행률을 표시할 수 있다.

### Phase 2. FrameBank 후처리 병렬화

목표: API payload는 유지하면서 내부 처리 시간을 줄인다.

작업:

- `AnalysisLanePool`에 submit 계열 method 추가
- `benchmark_runtime.py`에서 object/OCR/CLIP을 동시에 submit
- 세 결과를 한 번에 collect
- 각 결과마다 독립 quality gate 적용
- 한 stage만 실패해도 Required이면 전체 분석 실패

주의:

- GPU가 2개 이하인 경우 병렬화가 오히려 느릴 수 있다.
- `analysis_schedulable_gpu_count`, lane plan, actor count를 보고 병렬 실행 여부를 결정한다.
- clip actor가 없으면 CLIP을 vision lane에 억지로 태우지 않는다. 이 경우 설정 오류로 보고 실패 또는 degraded policy를 명시한다.

완료 기준:

- FrameBank 후처리 구간이 `object + ocr + clip` 합산 시간이 아니라 `max(object, ocr, clip)`에 가까워진다.

### Phase 3. FrameBank 샘플링 최적화

목표: 분석 품질을 유지하면서 불필요한 프레임 추출 비용을 줄인다.

작업:

- `framebank_max_frames` 운영 기본값 재검토
- hook/transition/CTA는 유지하고 body sampling을 낮춘 profile 추가
- 영상 길이별 dynamic sample cap 도입
- cut boundary가 너무 많은 영상은 boundary sampling cap 적용

제안 profile:

| Profile | Max frames | Hook FPS | Transition FPS | Body FPS | CTA FPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| quality | 160 | 8 | 6 | 2 | 4 |
| balanced | 100 | 6 | 4 | 1 | 3 |
| fast | 72 | 5 | 3 | 0.75 | 2 |

현재 운영은 `balanced`부터 검증한다.

완료 기준:

- FrameBank decode time 감소
- OCR/YOLO/CLIP 입력 frame 수 감소
- normalized tabs 품질 저하 없음

### Phase 4. Scene Detection fallback 최적화

목표: 컷 감지가 어려운 영상에서 전체 스캔 반복을 줄인다.

작업:

- fallback threshold 단계 축소 옵션 추가
- 영상 길이, 플랫폼, 초기 감지 결과 기반 adaptive fallback path 정책 도입
- `ContentDetector(27) -> ContentDetector(12) -> AdaptiveDetector` 형태의 short path 테스트
- fallback 횟수와 감지 scene 수를 stage timing에 기록

완료 기준:

- scene detection worst-case latency 감소
- total cuts 품질이 기존 대비 허용 범위 내 유지

### Phase 5. LLM stage 실패 정책 강화

목표: Gemini scene summary / grounded deep dive가 실패했을 때 저품질 결과를 성공으로 보내지 않는다.

작업:

- scene summary payload status가 `fallback_heuristic`, `partial_fallback`, `oom_fallback`인 경우 core quality gate에서 차단
- Gemini scene summary 실패 시 즉시 실패
- deep dive는 cache HIT 우선, MISS 호출 실패 시 즉시 실패
- schema validation 실패 시 즉시 실패
- 최종 실패 시 `BenchmarkAnalysisQualityError` 발생

주의:

- 모든 영상에서 scene summary를 Required로 둘지 결정해야 한다.
- 현재 단일 payload 계약에서는 deep dive도 Required로 볼 수 있다.
- 이후 분리 전송 구조가 생기면 deep dive는 enrichment로 내릴 수 있다.

완료 기준:

- fallback scene summary가 사용자 화면에 성공 결과로 노출되지 않는다.
- 실패 시 사용자에게 다시 시도 가능한 실패 상태가 표시된다.

### Phase 6. Spring/Temporal 실패 계약 정리

목표: Python worker 실패가 Spring API에서 명확한 상태로 보이게 한다.

필요한 상태:

- `ANALYSIS_IN_PROGRESS`
- `ANALYSIS_COMPLETED`
- `ANALYSIS_FAILED`

Python failure payload:

```json
{
  "failureCategory": "analysis_quality_gate_failed",
  "stage": "scene_summary",
  "userMessage": "분석 생성에 실패했습니다. 다시 시도해 주세요.",
  "debugSummary": "scene_summary returned fallback_heuristic",
  "qualitySource": "fallback_heuristic"
}
```

Spring 저장 원칙:

- 실패도 반드시 DB에 상태로 남긴다.
- 프론트 polling은 실패 상태를 받으면 spinner를 멈춘다.
- benchmark도 사용자가 새 분석 시도를 할 수 있는 action을 명확히 제공한다.

## 7. 사용자 화면 정책

### 7.1 성공 화면

성공 화면에는 검증된 결과만 표시한다.

성공 조건:

- 필수 analyzer 결과 존재
- normalized tabs ready
- benchmark profile/DNA ready
- failure 없음
- 핵심 필드에 fallback/heuristic source 없음

### 7.2 실패 화면

실패 화면은 원인을 과도하게 노출하지 않는다.

권장 문구:

```text
분석 생성에 실패했습니다.
일시적인 영상 처리 또는 AI 분석 오류일 수 있습니다. 다시 시도해 주세요.
```

운영자용 debug 정보는 API 내부 필드 또는 관리자 로그에서만 확인한다.

### 7.3 부분 결과 노출 금지

이번 단계에서는 다음을 하지 않는다.

- 썸네일만 먼저 보여주기
- hook tab만 먼저 보여주기
- deep dive 없이 완료 처리하기
- heuristic summary를 성공 결과처럼 보여주기

## 8. 리스크와 대응

### 리스크 1. 실패율 증가

fallback 성공을 막으면 초기에는 실패율이 증가한다.

대응:

- 먼저 quality gate를 shadow mode로 기록한다.
- 1~2일 로그로 false positive를 확인한다.
- 이후 hard fail로 전환한다.

### 리스크 2. 병렬화로 GPU 메모리 압박 증가

YOLO/OCR/CLIP 병렬 실행은 GPU 메모리를 동시에 사용한다.

대응:

- actor lane별 GPU affinity를 지킨다.
- schedulable GPU가 부족하면 순차 실행으로 fallback하지 말고 `parallel_disabled_due_to_gpu`로 명시 기록한다.
- 운영 profile별 병렬 정책을 둔다.

### 리스크 3. 단일 payload 요구로 deep dive 지연 지속

deep dive가 Required이면 전체 완료 시간이 계속 길 수 있다.

대응:

- cache HIT율을 높인다.
- prompt compact를 적용한다.
- grounding query 수를 제한한다.
- 다음 단계에서 enrichment 분리 전송을 별도 프로젝트로 진행한다.

### 리스크 4. 품질 gate가 너무 엄격함

실제 좋은 결과도 실패 처리될 수 있다.

대응:

- gate를 `shadow -> warning -> hard fail` 순서로 적용한다.
- 운영 dashboard에서 gate별 fail count를 본다.

## 9. 구현 체크리스트

### Phase 1. Observability and Progress

- [x] `BenchmarkStageTrace` 타입 정의
- [x] stage timing에 `attempt`, `required`, `quality_source`, `quality_gate` 추가
- [x] fallback/heuristic source 표준 필드 추가
- [x] LLM scene summary/deep dive prompt length 로그 추가
- [x] scene summary 로그/품질 gate 표현을 LocalVLM 중심에서 SceneSummary 중심으로 정리
- [x] 최종 payload에 `analysisQualityTrace` 추가
- [x] `analysisProgress` 응답 필드 정의
- [x] PROCESSING progress 저장 모델 결정
- [x] workflow-level benchmark progress persistence activity 추가
- [x] analysis-runtime 내부 stage별 heartbeat/log progress sink 추가
- [x] analysis-runtime 내부 stage별 DB progress persistence sink 추가
- [x] `GET /benchmark-analysis` polling 응답에 progress 포함

DB progress sink는 Spring internal ingest API와 worker 설정 기반 callback으로 연결한다.

- Spring: `POST /api/internal/project-runtime/projects/{projectId}/benchmark-submissions/{benchmarkSubmissionId}/progress`
- Spring token env: `APP_INTERNAL_WORKER_PROGRESS_TOKEN`
- Python worker env:
  - `BENCHMARK_PROGRESS_DB_SINK_ENABLED=true`
  - `BUKAE_API_INTERNAL_BASE_URL=https://<api-host>`
  - `BUKAE_API_INTERNAL_TOKEN=<APP_INTERNAL_WORKER_PROGRESS_TOKEN과 동일>`
  - `BENCHMARK_PROGRESS_DB_SINK_TIMEOUT_SECONDS=2.0`
- 정책: progress 저장 실패는 분석 파이프라인을 실패시키지 않고 warning 로그만 남긴다. 분석 실패/성공 판정은 quality gate와 required stage 실패 정책이 담당한다.

### Phase 2. Parallel FrameBank Enhancements

- [x] `AnalysisLanePool.submit_*` method 추가
- [x] object/OCR/CLIP FrameBank enhancement 병렬 submit
- [x] `ray.get([...])` collect 함수 추가
- [x] GPU 수 부족 시 병렬화 비활성 이유 로그
- [x] stage별 quality gate 적용

### Phase 3. FrameBank Sampling

- [x] `framebank_profile` 설정 추가
- [x] profile별 FPS/max frame 계산
- [x] cut boundary sampling cap 추가
- [x] frame count와 downstream 품질 비교 테스트

### Phase 4. Scene Detection

- [x] scene detection fallback profile 추가
- [x] fallback 시도 횟수와 algorithm 기록
- [x] short fallback path 실험
- [x] total cuts regression fixture 추가

### Phase 5. Failure Hardening

- [x] 핵심 필드 fallback/heuristic hard fail gate 추가
- [x] `BenchmarkAnalysisQualityError` 추가
- [x] failure payload 표준화
- [x] Temporal activity 실패 시 Spring persistence failure 상태 저장 확인
- [x] Required stage 실패 시 즉시 pipeline fail 처리

### Phase 6. Tests

- [x] FrameBank 병렬 collect unit test
- [x] quality gate unit test
- [x] fallback source가 core field에 있으면 실패하는 test
- [x] progress snapshot response test
- [x] analysis-runtime progress callback unit test
- [x] required stage fail-fast test
- [x] fixture benchmark happy path regression
- [x] failure status persistence integration test

## 10. 권장 구현 순서

1. Stage trace와 quality source를 먼저 넣는다.
2. Spring/프론트 polling용 progress surface를 추가한다.
3. 실패 상태 persistence와 spinner 종료 계약을 먼저 닫는다.
4. Quality gate는 shadow mode로 시작한다.
5. fallback hard fail을 켠다.
6. FrameBank 후처리 병렬화를 구현한다.
7. 10~20개 benchmark fixture로 stage별 latency를 비교한다.
8. FrameBank sampling profile을 조정한다.
9. Scene detection fallback 최적화를 적용한다.

## 11. 성공 기준

기능 기준:

- 단일 payload 계약 유지
- 핵심 fallback 결과의 사용자 노출 차단
- 실패 시 명확한 failure 상태 저장
- polling 중 현재 분석 stage 표시
- benchmark normalized tabs 품질 유지

성능 기준:

- FrameBank 후처리 구간 latency 30% 이상 감소
- 전체 benchmark 분석 P50 20% 이상 감소
- P95에서 timeout 또는 long-tail 감소

운영 기준:

- 실패 stage를 로그에서 즉시 확인 가능
- fallback source가 어디서 발생했는지 추적 가능
- 최종 실패 원인 확인 가능

## 12. 이번 계획에서 제외하는 것

- 분석 결과를 프론트에 단계별로 분리 전송하는 구조
- deep dive를 background enrichment로 분리하는 구조
- 프론트 UI 대규모 변경
- 모델 교체만으로 품질/시간 문제를 해결하는 접근
- heuristic/fallback 결과를 사용자에게 성공 결과로 노출하는 정책
- 초기 버전에서 자동 retry를 넣는 접근
