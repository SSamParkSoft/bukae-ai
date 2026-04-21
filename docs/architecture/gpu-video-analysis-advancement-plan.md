# GPU Video Analysis Advancement Plan

이 문서는 `bukae-ai`의 benchmark 영상 분석 엔진을 RTX 2080 Ti 8장 서버 기준으로 고도화하기 위한 상세 설계서다.

핵심 목표는 단순히 GPU 모델을 더 많이 붙이는 것이 아니라, URL로 확보한 원본 영상을 더 촘촘한 근거 단위로 분해하고, 그 근거를 훅/자막/컷/오브젝트/장면/CTA 분석에 안정적으로 연결하는 것이다. 동시에 같은 서버에서 `bukae-backend/worker`의 Celery 기반 영상 인코딩 엔진이 함께 동작할 수 있으므로, 분석 작업과 인코딩 작업이 GPU, CPU, 디스크 I/O, NVENC 세션을 서로 잠식하지 않도록 운영 경계를 함께 설계한다.

## 문서 범위

- 포함
  - `bukae-ai` benchmark 영상 분석 파이프라인 고도화
  - FrameBank 기반 dense frame sampling 설계
  - YOLO / OCR / CLIP / STT / VLM GPU lane 재배치
  - scene 단위 visual evidence 강화
  - shared GPU 서버에서 `bukae-backend/worker` 인코딩 엔진과의 자원 분리 정책
  - 단계별 실행 계획, 설정값, 검증 기준
- 제외
  - 실제 모델 가중치 선택의 최종 고정
  - 유료 API 비용 정책
  - 플랫폼별 저작권/보관 기간 정책의 법무 최종 판단
  - production autoscaling 인프라 구축

## 진행 상태

### 2026-04-21 현재 판정

현재 이 문서는 순수 설계서가 아니라, 구현 완료 범위와 실서버 검증 대기 범위가 함께 들어 있는 실행 기준 문서로 봐야 한다.

| 축 | 현재 상태 | 판단 |
| --- | --- | --- |
| Phase 1 FrameBank | 완료 | FrameBank 생성, object/OCR/CLIP 연동, payload summary까지 코드 반영 완료 |
| Phase 2 GPU actor pool | 구현 완료 / 운영 검증 대기 | reserve/schedulable 계산, lane routing, degraded fallback, topology 진단 스크립트까지 구현됐고 실서버 warmup도 통과했다. 부하 테스트는 MVP 기능 마감 이후 운영 검증으로 남긴다. |
| Phase 3 YOLO timeline/tracking | 완료 | object timeline, scene object summary, tracking flag, deep dive/tab 반영까지 연결 완료 |
| Phase 4 OCR adaptive timeline | 완료 | text event 병합, emphasis, area ratio, number emphasis, subtitle density 반영 완료 |
| Phase 5 Dense CLIP | MVP 완료 / 비교 실험 대기 | batch inference, frame evidence, scene label summary, visual motif clustering까지 구현됐다. SigLIP/OpenCLIP 비교 실험은 후속 품질 검증으로 분리한다. |
| Phase 6 Local VLM | MVP 완료 / 실모델 운영 검증 대기 | keyframe packer, payload/fallback, Gemini API 우선 scene summary 경로가 정리됐다. 3B급 로컬 모델 실측은 후속 운영 검증으로 남긴다. |
| Phase 7 Shared guardrail | 완료 | shared GPU topology check, runtime guardrail, 운영 runbook이 준비됐다. stress automation은 후속 운영 검증용으로만 남겨 둔다. |
| Observability | MVP 완료 / 누적 로그 대기 | benchmark/planning/generation 공통 latency trace와 stage timing 기준이 정리됐다. 남은 일은 실 benchmark 누적 로그 기반 품질 비교다. |

### 후속으로 분리한 항목

- SigLIP/OpenCLIP 후보 비교 실험
- 3B급 로컬 VLM 실측
- 8GPU 반복 benchmark 부하/분산 검증
- 실 benchmark 누적 로그 기반 quality comparison

현재 기능 개발 우선순위에서는 위 항목을 이 문서 안에서 active task로 관리하지 않는다. 필요 시 별도 `docs/plans/active/*` 문서로 다시 연다.

### 최근 실서버 확인 메모

- reserve 운영 예시는 `ANALYSIS_GPU_RESERVE_COUNT=1`, backend worker `GPU_ALLOWED_IDS=7` 조합으로 맞췄다.
- `scripts/check_shared_gpu_topology.py` 기준으로 analysis reserve GPU와 backend worker GPU가 충돌하지 않는 상태를 확인했다.
- `scripts/inspect_analysis_lane_pool.py` 기준으로 vision/audio/clip actor warmup이 성공했고, degraded mode 없이 lane routing metadata가 수집됐다.
- 실제 benchmark 1회는 Temporal + API + AI worker 경로로 end-to-end 완료됐다.
- 다만 현재 단계에서는 부하 테스트를 닫는 것보다 benchmark 기능 완성도와 결과 surface 검증이 우선이다.

### 2026-04-15 1차 구현

- 완료
  - `src/pipeline/framebank.py` 추가
  - hook / transition / body / CTA / cut boundary 기반 sample point 생성
  - FrameBank local JPEG 추출 및 compact payload summary 생성
  - `benchmark_runtime`에 `frame_bank_summary`를 비파괴적으로 연결
  - FrameBank local frame cleanup 추가
  - scene capture가 가능하면 FrameBank frame을 우선 재사용하도록 연결
  - vision lane actor에 FrameBank 기반 batch object detection 경로 추가
  - `benchmark_runtime`가 FrameBank object detection 결과로 object metrics를 보강하도록 연결
  - audio/OCR lane actor에 FrameBank 기반 OCR 경로 추가
  - `benchmark_runtime`가 FrameBank OCR 결과로 OCR/text metrics를 보강하도록 연결
  - `FRAMEBANK_ENABLED=true`일 때 초기 vision task의 legacy video-sampling YOLO 경로 비활성화
  - `FRAMEBANK_ENABLED=true`일 때 초기 audio/OCR task의 legacy low-fps OCR 경로 비활성화
  - clip lane actor에 FrameBank 기반 CLIP 분류 경로 추가
  - `benchmark_runtime`가 `FRAMEBANK_ENABLED=true`일 때 CLIP도 FrameBank evidence를 우선 사용하도록 연결
  - OCR text event를 반복 프레임 기준으로 병합해 start/end/duration 타임라인으로 확장
  - OCR text event에 hook/body/cta emphasis 라벨과 emphasis count를 추가
  - scene breakdown이 OCR duration/emphasis 이벤트를 그대로 반영하도록 확장
  - analysis_evidence_summary가 OCR hook/CTA 자막 요약과 key points를 함께 담도록 확장
  - benchmark deep dive prompt가 OCR timeline summary를 직접 받아 hook/CTA 해석에 쓰도록 연결
  - benchmark deep dive normalize/fallback 단계가 OCR hook/CTA 근거 문장을 결과 본문에 직접 보강하도록 확장
  - CLIP 결과에 frame-level evidence (`clip_frame_evidence`, `clip_evidence_summary`, `representative_frames`)를 함께 남기도록 확장
  - analysis_evidence_summary가 CLIP visual summary를 함께 담도록 확장
  - benchmark deep dive prompt가 CLIP evidence summary를 직접 받아 화면 문법 해석에 쓰도록 연결
  - benchmark deep dive normalize/fallback 단계가 CLIP 시각 근거 문장을 결과 본문에 직접 보강하도록 확장
  - `analysis_gpu_reserve_count`와 `analysis_schedulable_gpu_count` 추가
  - `analysis_schedulable_gpu_ids` / `analysis_reserved_gpu_ids` 계산 추가
  - lane별 actor count override 설정 추가
  - actor pool이 실제 schedulable GPU 수와 topology profile 기준으로 lane count를 계산하도록 확장
  - actor pool이 schedulable GPU id 기준으로 preferred lane affinity plan을 계산하도록 확장
  - vision/audio/clip actor warmup metadata에 assigned GPU / CUDA_VISIBLE_DEVICES / pid / host를 포함하도록 확장
  - actor warmup과 lane 선택 시 GPU routing 로그를 남기도록 확장
  - actor warmup 실패 시 살아남은 lane만 유지하고 degraded mode로 전환하도록 확장
  - vision/audio critical lane이 비면 actor pool 대신 기본 Ray task 경로로 fallback 하도록 확장
  - `analysis_execution`이 reserve를 반영한 schedulable GPU 수 기준으로 병렬/직렬 모드를 결정하도록 수정
  - object detector가 frame-level `object_timeline`을 함께 남기도록 확장
  - benchmark breakdown이 scene별 `object_events`와 `object_summary`를 함께 조립하도록 확장
  - analysis tabs가 hook/structure 카드에서 scene `object_summary`를 직접 노출하도록 확장
  - benchmark deep dive prompt와 fallback enrich가 object timeline summary를 직접 반영하도록 확장
  - analysis_evidence_summary가 object timeline 근거를 key point와 summary line으로 포함하도록 확장
  - `YOLO_TRACKING_ENABLED` / `YOLO_TRACKER` 설정 추가
  - tracking 실험 모드에서 Ultralytics `track()` 경로를 사용하고 object timeline에 `track_ids`를 남기도록 확장
  - tracking 실패 시 기존 YOLO predict batch 경로로 자동 fallback하도록 확장
  - OCR bbox 기반 `area_ratio_max`, `area_ratio_avg`, `text_height_ratio_max`를 text event에 추가
  - OCR 숫자 강조 토큰(`has_number`, `number_tokens`)과 대형 자막 플래그(`large_text`)를 text event에 추가
  - scene evidence / analysis tabs / deep dive prompt / analysis_evidence_summary가 text area와 number emphasis를 직접 반영하도록 확장
  - subtitle density metric이 text event density, screen pressure, large text ratio, number emphasis ratio를 함께 반영하도록 갱신
  - `OCR_ENGINE=easyocr|paddleocr` 설정 추가
  - PaddleOCR가 설치된 환경에서 선택적으로 OCR 엔진 A/B가 가능하도록 optional reader 경로 추가
  - PaddleOCR 요청 후 사용 불가 시 EasyOCR fallback 및 `ocr_engine_requested` / `ocr_engine` / fallback reason 기록 추가
  - lane pool 상태를 JSON으로 덤프하는 `scripts/inspect_analysis_lane_pool.py` 진단 스크립트 추가
  - `status_snapshot()`에 lane plan / affinity / actor routing metadata / reserve 상태를 함께 담도록 확장
  - FrameBank frame별 `quality_score` / `quality_grade` / 품질 지표 요약 추가
  - `frame_bank_summary`가 평균/최고/최저 frame quality와 high-quality frame 수를 노출하도록 확장
  - `CLIP_BATCH_SIZE` 설정 추가 및 CLIP frame inference를 batch 경로로 전환
  - `CLIP_MODEL_NAME` 설정 추가 및 OpenAI CLIP / SigLIP 계열 모델 스위칭 기반 마련
  - FrameBank CLIP 결과가 `scene_label_summaries`와 `visual_motif_clusters`를 함께 생성하도록 확장
  - scene breakdown / analysis tabs / deep dive가 scene-level CLIP label과 motif 요약을 직접 반영하도록 확장
  - `LOCAL_VLM_ENABLED` / `LOCAL_VLM_MODEL_NAME` / `LOCAL_VLM_MAX_KEYFRAMES_PER_SCENE` 설정 추가
  - scene 단위 keyframe packer와 heuristic local VLM payload builder 추가
  - local VLM lane이 꺼져 있거나 backend가 없을 때도 payload를 유지하는 optional fallback 경로 추가
  - OOM/runtime 오류 시 heuristic scene summary로 자동 fallback하는 guardrail 추가
  - FrameBank sampling / payload summary 단위 테스트 추가
  - scene capture의 FrameBank 재사용 단위 테스트 추가
  - FrameBank object detection 단위 테스트 추가
- 운영 안전 결정
  - `FRAMEBANK_ENABLED` 기본값은 `false`로 시작한다.
  - production 서버에서는 기능 검증 기준선이 닫히기 전까지 명시적으로 켜지 않는다.
  - YOLO / OCR은 `FRAMEBANK_ENABLED=true`일 때 legacy 저밀도 경로를 생략하고, runtime의 FrameBank 보강 경로를 단일 소스로 사용한다.
  - CLIP은 `FRAMEBANK_ENABLED=true`일 때 FrameBank local JPEG를 우선 사용하고, 꺼져 있거나 FrameBank가 준비되지 않았을 때만 legacy representative-frame 추출로 fallback한다.
  - 인코딩 reserve는 `ANALYSIS_GPU_RESERVE_COUNT`로 제어하고, production 모드에서만 실제 schedulable GPU 계산에 반영한다.
- 다음 구현 후보
  - 8GPU 서버에서 lane별 actor 분산 검증
  - person/product persistence metric 고도화

## 현재 시스템 요약

### `bukae-ai` 분석 런타임

현재 benchmark runtime은 URL로 원본 영상을 다운로드한 뒤 vision / audio / OCR 분석을 실행하고, CLIP 분류 및 fallback 기반 분석 payload를 조립한다.

현재 확인된 특징은 다음과 같다.

- `analysis_parallel_enabled=true`, `analysis_actor_pool_enabled=true`로 병렬 분석을 지원한다.
- 기본 설정은 `ai_gpu_ids="0,1,2"`, `ai_experiment_gpu_ids="3"`이다.
- 영상 품질 분석 기본값은 `yolo_sample_fps=2`, `ocr_sample_fps=1.0`, `gemini_vision_max_frames=10`이다.
- Ray actor pool은 이제 topology profile과 schedulable GPU 수 기준으로 lane별 actor count를 계산한다.
- lane별 actor count는 override env로 추가 조정할 수 있다.
- reserve를 반영한 `analysis_schedulable_gpu_ids`와 `analysis_reserved_gpu_ids`를 계산한다.
- actor warmup 시 assigned GPU / CUDA_VISIBLE_DEVICES / pid / host 메타데이터를 수집하고, lane 선택 시 routing 로그를 남긴다.
- actor warmup 일부 실패 시 해당 actor만 제외하고 degraded mode로 유지한다.
- vision/audio lane이 완전히 비면 actor pool 경로를 포기하고 기본 Ray task 경로로 자동 fallback 한다.
- YOLO 객체 분석은 batch inference를 지원하고, FrameBank 경로에서는 frame-level object timeline과 scene object summary를 함께 남긴다.
- YOLO 결과는 평균 person/product ratio뿐 아니라 `object_timeline`, `track_ids`, scene object summary까지 만들 수 있다.
- OCR은 기본적으로 EasyOCR을 사용하고, 선택적으로 PaddleOCR A/B를 걸 수 있다. FrameBank를 켠 경우 저밀도 1fps 경로 대신 더 촘촘한 OCR text-event timeline과 화면 점유율/숫자 강조 근거를 남긴다.
- CLIP은 기본적으로 `openai/clip-vit-base-patch32`를 사용하며, FrameBank가 켜져 있으면 representative frame 몇 장만 보는 legacy 경로 대신 local JPEG batch evidence를 우선 사용한다.
- Gemini Vision 심층 분석 함수는 존재하지만 benchmark runtime의 주 경로에서는 fallback 분석을 사용한다.

이 구조는 초기 대비 크게 개선됐다. 현재 남은 핵심 과제는 8GPU 서버에서 lane 분산이 실제로 균형 있게 동작하는지 검증하는 일과, person/product persistence metric을 더 안정적으로 다듬는 일이며, Dense CLIP / visual embedding 계열 확장은 다음 단계의 계획 작업으로 남아 있다.

### `bukae-backend/worker` 인코딩 런타임

`bukae-backend/worker`에는 Celery 기반 영상 생성/인코딩 엔진이 별도로 존재한다.

현재 확인된 특징은 다음과 같다.

- Celery heavy worker가 영상 작업 큐를 소비한다.
- light worker용 내부 status queue가 분리되어 있어 인코딩 루프가 상태 알림 I/O로 막히지 않도록 설계되어 있다.
- `WORKER_CONCURRENCY`, `SCENE_CONCURRENCY`, `USE_GPU_ACCELERATION`, `GPU_DEVICE_COUNT`, `GPU_ALLOWED_IDS`, `GPU_PRESET`, `NVENC_CQ_TARGET` 설정이 있다.
- GPU 모드에서는 scene 단위 렌더링을 `ThreadPoolExecutor(max_workers=SCENE_CONCURRENCY)`로 병렬 처리한다.
- 각 scene은 task id와 scene index를 기반으로 allowed GPU에 round-robin 배정된다.
- GPU strategy는 FFmpeg `hwaccel=cuda`, `h264_nvenc` 또는 `hevc_nvenc` 인코딩을 사용한다.
- 최종 합성도 GPU strategy가 켜져 있으면 NVENC를 사용할 수 있다.

즉 분석 엔진과 인코딩 엔진이 같은 서버에서 동시에 활성화되면, 다음 자원을 공유한다.

- CUDA device memory
- GPU compute
- NVENC / NVDEC
- CPU thread
- RAM
- temp/cache 디스크 I/O
- Supabase 업로드 대역폭
- RabbitMQ / Temporal worker 처리량

인코딩은 당장은 큰 병목이 아니지만, 실제 서비스에서는 사용자가 촬영가이드/스크립트 이후 결과 영상을 생성할 때 분석 작업과 동시에 발생한다. 따라서 분석 고도화는 인코딩 엔진의 future capacity를 침범하지 않는 방식이어야 한다.

## 문제 정의

### 1. GPU가 충분해도 분석 actor 수가 고정되어 있다

RTX 2080 Ti 8장이 있어도 현재 분석 actor pool은 lane별 1개 actor 수준이다. 이 경우 한 job의 내부 병렬성은 제한적이고, 여러 job이 들어와도 GPU 전체를 균형 있게 쓰기 어렵다.

### 2. 프레임 추출이 분석기마다 반복된다

YOLO, OCR, CLIP, scene capture, thumbnail fallback이 각자 OpenCV 또는 FFmpeg로 영상을 다시 읽는 구조가 되면 CPU decode와 disk I/O가 중복된다.

### 3. 숏폼 훅 구간을 충분히 촘촘히 보지 못한다

숏폼에서 0~3초는 거의 모든 승부가 나는 구간이다. 현재 1~2fps 또는 대표 10장 샘플링으로는 다음 이벤트를 놓칠 수 있다.

- 0.3초만 노출되는 큰 자막
- 첫 컷의 표정/제품/손동작
- hook 문장의 첫 단어와 화면 전환 타이밍
- CTA 이전의 빠른 proof shot
- 컷 전환 직후 시각적 반전

### 4. 분석 결과가 평균 지표로 너무 빨리 축약된다

현재 객체/자막/컷 분석은 의미 있는 원천 데이터를 만들지만, 최종적으로는 평균 컷 길이, 자막 위치 비율, 사람/제품 점유율 같은 summary로 많이 축약된다. 사용자가 분석 페이지에서 “왜 이 영상이 먹혔는지”를 납득하려면 timestamp 기반 evidence가 필요하다.

### 5. 인코딩 엔진과 GPU 예약 정책이 분리되어 있지 않다

`bukae-ai`는 Temporal/Ray 중심이고, `bukae-backend/worker`는 Celery/FFmpeg 중심이다. 둘 다 GPU를 볼 수 있으면 서로의 존재를 모른 채 GPU를 점유할 수 있다. 분석 엔진 고도화 후에는 이 문제가 더 커진다.

## 목표 아키텍처

### 핵심 원칙

1. Decode once, analyze many.
2. Hook window는 가장 촘촘히 본다.
3. 모델별 GPU lane을 명시적으로 분리한다.
4. 평균값보다 timestamp evidence를 먼저 저장한다.
5. 인코딩 엔진을 위한 GPU/NVENC headroom을 남긴다.
6. 모든 고도화는 feature flag와 fallback을 가진다.

### 전체 흐름

```mermaid
flowchart TD
    A["Benchmark URL"] --> B["Download source video"]
    B --> C["Source metadata / thumbnail"]
    B --> D["FrameBank builder"]
    D --> E["Scene detection"]
    D --> F["YOLO object lane"]
    D --> G["OCR lane"]
    D --> H["CLIP/SigLIP embedding lane"]
    B --> I["Audio extraction"]
    I --> J["STT/VAD lane"]
    E --> K["Scene visual event builder"]
    F --> K
    G --> K
    H --> K
    J --> K
    K --> L["Local VLM scene summarizer"]
    L --> M["Gemini / planning-grade synthesis"]
    C --> N["Thumbnail analysis"]
    K --> O["Analysis tabs payload"]
    N --> O
    O --> P["Backend persistence"]
```

## FrameBank 설계

### 역할

FrameBank는 benchmark 원본 영상에서 분석용 프레임을 한 번만 추출하고, 모든 분석기가 같은 frame id와 timestamp를 기준으로 결과를 붙이게 하는 공통 evidence layer다.

### 생성 시점

원본 영상 다운로드와 MP4 정규화가 완료된 직후, vision/audio 분석 실행 전에 생성한다.

### 샘플링 정책

초기 권장값은 다음과 같다.

| 구간 | 기본 샘플링 | 목적 |
| --- | ---: | --- |
| 0~3초 | 8fps | 훅, 첫 문장, 첫 자막, 첫 제품/얼굴 노출 분석 |
| 3~5초 | 6fps | 훅에서 본문 전환 분석 |
| 5초 이후 | 2fps | 본문 구조, 자막 밀도, 제품 반복 노출 분석 |
| 컷 경계 전후 | boundary당 2~4장 | 전환 프레임, 반전, proof shot 캡처 |
| CTA 후보 구간 | 4fps | 저장/구매/팔로우 유도 문구 탐지 |

짧은 영상은 최소 샘플 수를 보장한다.

- 15초 이하: 최소 48장
- 30초 이하: 최소 72장
- 60초 이하: 최소 120장

단, production latency를 위해 hard cap을 둔다.

- 기본 cap: 180장
- high quality mode cap: 360장
- debug/eval cap: 제한 없음 또는 720장

### FrameBank record

```json
{
  "frameId": "frame_000123",
  "timestampSec": 2.733,
  "sourceFrameIndex": 82,
  "sceneNumber": 1,
  "samplingReason": ["hook_dense", "cut_after"],
  "localPath": "temp/{jobId}/framebank/frame_000123.jpg",
  "width": 720,
  "height": 1280,
  "quality": {
    "blurScore": 0.12,
    "brightness": 0.58,
    "blackFrame": false
  },
  "publicUrl": null,
  "storageKey": null
}
```

### 저장 정책

모든 프레임을 영구 업로드하지 않는다.

- 전체 FrameBank JPEG는 temp에만 둔다.
- scene 대표 캡처, thumbnail fallback, 문제 디버깅 프레임만 Supabase에 업로드한다.
- 분석 결과에는 frame id와 timestamp를 저장한다.
- public URL이 필요한 UI evidence만 별도 업로드한다.

### 중복 제거

프레임이 매우 유사하면 perceptual hash 또는 CLIP embedding 거리로 중복을 제거한다.

- hook 구간은 중복 제거를 약하게 적용한다.
- 본문 구간은 중복 제거를 강하게 적용한다.
- OCR 후보 프레임은 중복 제거에서 제외할 수 있다.

## GPU Lane 설계

### 8장 서버 기본 배치

실서비스 전 초기 권장 배치는 다음과 같다.

| GPU | 주 역할 | 비고 |
| ---: | --- | --- |
| 0 | YOLO/Object lane A | batch object detection |
| 1 | YOLO/Object lane B 또는 tracking | 동시 job 또는 dense mode |
| 2 | OCR lane | EasyOCR/PaddleOCR |
| 3 | STT/VAD lane | faster-whisper |
| 4 | CLIP/SigLIP embedding lane A | batch embedding |
| 5 | CLIP/SigLIP embedding lane B | 동시 job 또는 eval |
| 6 | Local VLM experimental lane | Qwen2.5-VL/InternVL 후보 |
| 7 | Encoding reserve 또는 burst lane | backend worker 보호용 |

초기에는 `GPU 7`을 인코딩 reserve로 두는 것을 권장한다. 분석 고도화가 실제 서비스 트래픽과 만났을 때 가장 위험한 것은 분석 작업이 모든 GPU를 점유해 generation 결과 영상 인코딩이 밀리는 것이다.

### 운영 모드

#### Mode A: Analysis-first staging

QA / 벤치마크 분석 품질 실험용이다.

```env
AI_GPU_IDS=0,1,2,3,4,5,6,7
AI_EXPERIMENT_GPU_IDS=6,7
GPU_ALLOWED_IDS=0,1,2,3,4,5,6,7
```

장점은 실험이 빠르다. 단점은 backend worker와 충돌을 직접 관찰해야 한다.

#### Mode B: Shared production

분석과 인코딩이 같은 서버에서 함께 돈다는 전제의 운영 모드다.

```env
AI_GPU_IDS=0,1,2,3,4,5
AI_EXPERIMENT_GPU_IDS=6
GPU_ALLOWED_IDS=7
USE_GPU_ACCELERATION=true
SCENE_CONCURRENCY=1 또는 2
```

장점은 인코딩이 굶지 않는다. 단점은 분석 throughput이 조금 줄어든다.

#### Mode C: Queue-aware dynamic allocation

중기 목표다. backend worker queue depth와 Temporal/Ray queue depth를 보고 reserve GPU를 동적으로 바꾼다.

- generation queue가 비어 있으면 GPU 7을 analysis burst lane으로 임시 사용한다.
- generation job이 들어오면 GPU 7을 인코딩 전용으로 되돌린다.
- long-running VLM job은 preemption이 어렵기 때문에 GPU 7에는 배치하지 않는다.

## Ray Actor Pool 확장안

### 현재 문제

actor pool이 GPU 수와 무관하게 lane별 actor 1개 수준으로 생성된다. Ray는 actor/task에 `num_gpus`를 부여해 accelerator scheduling을 할 수 있으므로, 현재 구조를 GPU count 기반으로 확장해야 한다.

참고: Ray 공식 문서는 task/actor가 `num_gpus` 같은 accelerator resource를 요구하도록 설정할 수 있음을 설명한다.

### 목표 actor 구성

```python
vision_actor_count = settings.vision_actor_count
ocr_actor_count = settings.ocr_actor_count
stt_actor_count = settings.stt_actor_count
clip_actor_count = settings.clip_actor_count
vlm_actor_count = settings.vlm_actor_count
```

초기 기본값:

```env
VISION_ACTOR_COUNT=2
OCR_ACTOR_COUNT=1
STT_ACTOR_COUNT=1
CLIP_ACTOR_COUNT=2
VLM_ACTOR_COUNT=0
```

VLM은 처음부터 켜지 말고, FrameBank/YOLO/OCR/CLIP이 안정화된 뒤 `VLM_ACTOR_COUNT=1`로 연다.

### actor 라우팅 원칙

- 한 actor는 가능한 한 한 종류의 무거운 모델만 들고 있는다.
- 한 actor가 여러 모델을 들고 VRAM을 장시간 점유하지 않는다.
- model warmup은 서버 시작 후 즉시 또는 first request에서 명시적으로 수행한다.
- GPU OOM 발생 시 actor를 재시작하고 job은 degrade mode로 이어간다.

## YOLO/Object 분석 고도화

### 현재 한계

현재 YOLO 분석은 다음 항목 중심이다.

- person 평균 화면 점유율
- product proxy로 cell phone 평균 화면 점유율
- person detected frame ratio
- max person ratio

이것은 얼굴 노출 여부, 제품 등장 타이밍, 화면 구성, proof shot 분석에는 부족하다.

### 변경 방향

1. `yolov8n.pt`를 유지한 baseline과 `yolo11s.pt`, `yolo11m.pt` 후보를 A/B 테스트한다.
2. FrameBank 프레임을 batch로 묶어 추론한다.
3. COCO class 전체를 저장하되, product relevance mapping을 별도 후처리한다.
4. scene별 object timeline을 만든다.
5. Ultralytics tracking mode로 BoT-SORT / ByteTrack을 실험한다.

### batch inference

현재처럼 `model(frame)`을 반복하지 않고, FrameBank에서 만든 이미지 list를 batch로 넣는다.

```python
results = model.predict(
    source=batch_frames,
    device=gpu_id,
    imgsz=640,
    batch=16,
    verbose=False,
)
```

batch size는 RTX 2080 Ti 11GB 기준으로 시작값을 보수적으로 둔다.

- detect small model: 16~32
- detect medium model: 8~16
- segment model: 4~8
- pose model: 4~8

### output

```json
{
  "objectTimeline": [
    {
      "frameId": "frame_000045",
      "timestampSec": 1.5,
      "sceneNumber": 1,
      "objects": [
        {
          "className": "person",
          "confidence": 0.91,
          "bbox": [120, 80, 920, 1600],
          "areaRatio": 0.52,
          "trackId": 3
        }
      ]
    }
  ],
  "sceneObjectSummary": [
    {
      "sceneNumber": 1,
      "dominantObjects": ["person", "cell phone"],
      "personPresenceRatio": 0.83,
      "maxPersonAreaRatio": 0.61,
      "productPresenceRatio": 0.42,
      "firstProductAppearanceSec": 2.1
    }
  ]
}
```

### 분석 관점

이 데이터로 다음 문장을 근거 기반으로 만들 수 있다.

- “초반 1.2초에 얼굴이 화면 절반 이상을 차지해 신뢰감을 먼저 만든다.”
- “제품은 2.1초에 처음 등장하고, 4.0초부터 화면 중앙에 고정된다.”
- “CTA 직전 2개 컷에서 손과 제품이 함께 등장해 사용 장면을 증명한다.”

## OCR/Text 분석 고도화

### 현재 한계

EasyOCR을 GPU로 쓰고 있지만 `ocr_sample_fps=1.0`이면 숏폼의 빠른 자막을 놓칠 수 있다. 또한 현재 text event는 start/end duration이 아니라 특정 timestamp 이벤트 중심이다.

### 변경 방향

1. FrameBank를 OCR 후보 프레임 기준으로 재사용한다.
2. hook 구간 OCR fps를 높인다.
3. OCR 결과를 text event timeline으로 병합한다.
4. 텍스트 크기, 위치, 화면 점유율, 강조 숫자를 계산한다.
5. PaddleOCR/PP-OCR 계열을 후보로 A/B 테스트한다.

### 샘플링

```env
OCR_HOOK_FPS=6
OCR_BODY_FPS=2
OCR_CTA_FPS=4
OCR_CONFIDENCE_THRESHOLD=0.4
OCR_DEDUP_WINDOW_SEC=1.0
```

### text event 병합

같은 텍스트가 연속 프레임에서 발견되면 하나의 event로 병합한다.

```json
{
  "textTimeline": [
    {
      "text": "이거 모르면 손해입니다",
      "startSec": 0.32,
      "endSec": 1.28,
      "durationSec": 0.96,
      "zone": "center",
      "areaRatio": 0.18,
      "confidence": 0.87,
      "emphasis": {
        "hasNumber": false,
        "largeText": true,
        "repeated": false
      }
    }
  ]
}
```

### 분석 관점

- hook subtitle density
- CTA subtitle exposure time
- number emphasis
- top/mid/bottom layout
- silent viewing readability
- subtitle rhythm against cut rhythm

## CLIP / SigLIP / Embedding 분석 고도화

### 현재 한계

CLIP은 최대 10장 대표 프레임만 본다. 이 방식은 빠르지만 장면별 의미 변화와 반복 포맷을 보기 어렵다.

### 변경 방향

1. FrameBank 전체 또는 scene 대표 프레임 전체를 batch embedding한다.
2. `openai/clip-vit-base-patch32` baseline을 유지한다.
3. OpenCLIP / SigLIP 계열을 후보로 둔다.
4. 영상 전체 category 1개가 아니라 scene별 semantic label을 만든다.
5. reference similarity / visual motif clustering에 사용한다.

### output

```json
{
  "visualEmbeddingSummary": {
    "model": "openai/clip-vit-base-patch32",
    "frameCount": 128,
    "sceneClusters": [
      {
        "clusterId": "product_demo",
        "sceneNumbers": [2, 3, 4],
        "keywords": ["product close-up", "hand demo", "text overlay"]
      }
    ],
    "categoryScores": {
      "product-promo": 0.74,
      "tutorial": 0.18,
      "vlog": 0.08
    }
  }
}
```

## STT / Audio 분석 고도화

### 현재 한계

faster-whisper는 `large-v3-turbo`, CUDA FP16으로 사용 중이다. 다만 `word_timestamps=False`라 자막/OCR/컷과 단어 단위 정렬이 어렵다.

### 변경 방향

1. 전체 영상은 segment timestamp로 유지한다.
2. hook window와 CTA 후보 구간만 word timestamp를 선택적으로 켠다.
3. batched transcription 또는 VAD filter를 실험한다.
4. OCR text와 transcript를 alignment해 “화면 자막과 실제 말”의 일치도를 만든다.

### output

```json
{
  "speechTimeline": [
    {
      "startSec": 0.12,
      "endSec": 1.9,
      "text": "이거 진짜 써보면 바로 압니다",
      "cps": 8.4,
      "isHookCandidate": true
    }
  ],
  "speechTextAlignment": {
    "ocrTranscriptOverlapRatio": 0.72,
    "hookFirstSentence": "이거 진짜 써보면 바로 압니다"
  }
}
```

## Local VLM / Gemini Synthesis 설계

### 판단

처음부터 모든 프레임을 Gemini Vision으로 보내는 것은 비용, latency, frame cap 측면에서 비효율적이다. 더 좋은 구조는 로컬 GPU 모델이 장면별 시각 요약을 만들고, Gemini 또는 deep-dive LLM이 그 요약을 기획 관점으로 정리하는 것이다.

### 후보

- Qwen2.5-VL 3B 또는 7B
- InternVL 계열
- MiniCPM-V 계열
- Gemini Vision API는 final synthesis 또는 fallback으로 사용

### 2080 Ti 제약

RTX 2080 Ti는 VRAM이 11GB 수준이므로 7B VLM을 FP16으로 무리하게 올리기보다 다음 조건으로 시작한다.

- 3B급 VLM 우선
- 4bit / 8bit quantization 검토
- 한 번에 scene 1개 또는 keyframe 4~8장만 입력
- VLM actor는 처음엔 1개만
- OOM 시 자동 fallback

### VLM task

- scene caption
- hook visual reason
- product/subject visibility
- visual contradiction
- “그대로 베끼면 안 되는 점”
- shot guide 후보

### output

```json
{
  "sceneVisualSummaries": [
    {
      "sceneNumber": 1,
      "summary": "첫 장면은 중앙 큰 자막과 제품 클로즈업으로 문제를 즉시 제기한다.",
      "hookContribution": "문제 제기와 결과 암시가 동시에 보인다.",
      "visibleEvidenceFrameIds": ["frame_000004", "frame_000011"]
    }
  ]
}
```

## Scene Visual Event Builder

모든 lane 결과는 scene 단위로 다시 합쳐야 한다.

### input

- FrameBank
- cuts / scenes
- YOLO object timeline
- OCR text timeline
- CLIP embedding summary
- STT segments
- VLM scene summaries
- scene capture URLs

### output

```json
{
  "sceneVisualEvents": [
    {
      "sceneNumber": 1,
      "startSec": 0.0,
      "endSec": 2.4,
      "sceneType": "hook",
      "capture": {
        "imageUrl": "https://...",
        "frameId": "frame_000011",
        "timestampSec": 0.36
      },
      "visualEvidence": [
        "0.32초에 중앙 대형 자막이 등장",
        "0.48초에 제품 클로즈업이 화면 42%를 차지",
        "1.20초에 첫 전환으로 문제 상황을 강조"
      ],
      "textEvidence": [
        {
          "text": "이거 모르면 손해입니다",
          "startSec": 0.32,
          "endSec": 1.28,
          "zone": "center"
        }
      ],
      "objectEvidence": [
        {
          "className": "cell phone",
          "firstSec": 0.48,
          "maxAreaRatio": 0.42
        }
      ],
      "audioEvidence": {
        "firstSentence": "이거 진짜 써보면 바로 압니다",
        "cps": 8.4
      }
    }
  ]
}
```

## 분석 페이지 payload 목표

분석 화면은 최종적으로 아래 3개 또는 4개 탭을 안정적으로 렌더링해야 한다.

- 썸네일/커버 분석
- 훅 분석
- 영상 구조 분석
- 댓글 반응 분석

단, 댓글은 공식/안정 수집 경로가 확정될 때까지 준비중 또는 비활성 상태로 둔다.

### 훅 분석 고도화 필드

```json
{
  "hook": {
    "durationSec": 3.0,
    "openingType": "문제 제기 후 제품 데모",
    "emotionTrigger": "손해 회피",
    "pacing": "초반 고밀도",
    "viewerPositioning": "문제를 겪고 있는 잠재 구매자",
    "visualHook": "중앙 대형 자막과 제품 클로즈업",
    "firstSentence": "이거 진짜 써보면 바로 압니다",
    "why": "첫 1초 안에 문제와 해결 대상을 동시에 제시해 스크롤 정지를 유도한다.",
    "evidence": [
      "0.32초 중앙 대형 자막 노출",
      "0.48초 제품 클로즈업 첫 등장",
      "1.20초 문제 상황 컷 전환"
    ]
  }
}
```

### 영상 구조 분석 고도화 필드

```json
{
  "structure": {
    "overview": "상품홍보형 숏폼으로, 문제 제기 후 데모와 proof shot을 빠르게 연결한다.",
    "storyStructure": "hook -> problem -> demo -> proof -> cta",
    "editingPoints": "초반 3초는 0.8초 내외 컷으로 압축하고, 데모 구간은 제품 손동작을 중심으로 반복한다.",
    "targetAudience": "해당 문제를 빠르게 해결하고 싶은 모바일 쇼핑 잠재 구매자",
    "viralPoints": [
      "손해 회피형 첫 문장",
      "제품 클로즈업 proof shot",
      "짧은 자막 반복"
    ],
    "trendContext": "텍스트 주도형 상품 데모 숏폼 문법과 맞닿아 있다.",
    "ctaStrategy": "마지막 2초에 저장/구매 전환 문구를 화면 중앙에 노출한다."
  }
}
```

## Shared GPU 서버 운영 설계

### 자원 충돌 시나리오

분석 엔진과 인코딩 엔진이 같은 서버에서 돌 때 주요 충돌은 다음과 같다.

| 충돌 영역 | 원인 | 증상 |
| --- | --- | --- |
| CUDA memory | YOLO/OCR/CLIP/VLM actor가 VRAM 상주 | FFmpeg NVENC 실패, VLM OOM |
| GPU compute | batch inference와 FFmpeg hwaccel 동시 실행 | 분석 latency 증가, 렌더링 지연 |
| NVENC session | scene 병렬 렌더링과 최종 합성 | FFmpeg encoder init 실패 |
| CPU thread | OpenCV decode, FFmpeg filter graph, Celery threads | 전체 서버 load 상승 |
| disk I/O | FrameBank JPEG, scene render temp, source video | temp dir 병목 |
| network I/O | Supabase upload, source asset download | worker task timeout |

### 원칙

1. 인코딩은 사용자에게 “최종 결과물 생성”으로 체감되므로 production에서는 GPU reserve를 둔다.
2. 분석은 degraded mode가 가능하지만 인코딩 실패는 사용자 경험이 크게 깨진다.
3. VLM은 가장 무거우므로 인코딩 reserve GPU에 올리지 않는다.
4. Celery `SCENE_CONCURRENCY`와 Ray actor count의 합이 GPU 수보다 커지지 않게 한다.
5. NVENC 사용량은 GPU memory보다 별도로 관찰한다.

### 권장 production split

초기 production split:

```text
GPU 0-5: bukae-ai analysis
GPU 6: bukae-ai experiment / fallback-disabled lane
GPU 7: bukae-backend worker encoding reserve
```

backend worker:

```env
USE_GPU_ACCELERATION=true
GPU_ALLOWED_IDS=7
SCENE_CONCURRENCY=1
GPU_PRESET=p4
NVENC_CQ_TARGET=25
```

AI worker:

```env
AI_GPU_IDS=0,1,2,3,4,5
AI_EXPERIMENT_GPU_IDS=6
VISION_ACTOR_COUNT=2
OCR_ACTOR_COUNT=1
STT_ACTOR_COUNT=1
CLIP_ACTOR_COUNT=2
VLM_ACTOR_COUNT=0
```

### generation surge mode

사용자가 generation을 많이 실행하는 시간대에는 AI 분석을 보수적으로 낮춘다.

```env
VISION_ACTOR_COUNT=1
OCR_ACTOR_COUNT=1
STT_ACTOR_COUNT=1
CLIP_ACTOR_COUNT=1
VLM_ACTOR_COUNT=0
FRAMEBANK_BODY_FPS=1
FRAMEBANK_MAX_FRAMES=120
```

### analysis quality mode

오프피크 또는 내부 QA에서는 분석 품질을 올린다.

```env
VISION_ACTOR_COUNT=2
OCR_ACTOR_COUNT=1
STT_ACTOR_COUNT=1
CLIP_ACTOR_COUNT=2
VLM_ACTOR_COUNT=1
FRAMEBANK_HOOK_FPS=8
FRAMEBANK_BODY_FPS=3
FRAMEBANK_MAX_FRAMES=360
```

### 장기 분리안

서비스 트래픽이 늘면 물리/프로세스 분리를 검토한다.

- 같은 서버 내 프로세스 분리
  - `bukae-ai`: GPU 0-5
  - `bukae-backend/worker`: GPU 6-7
- 서버 분리
  - analysis server: Ray/Temporal worker
  - rendering server: Celery/FFmpeg/NVENC worker
- queue 분리
  - benchmark analysis queue
  - generation encoding queue
  - status/light queue

## 설정 추가안

### `bukae-ai`

```env
FRAMEBANK_ENABLED=false
FRAMEBANK_HOOK_FPS=8
FRAMEBANK_TRANSITION_FPS=6
FRAMEBANK_BODY_FPS=2
FRAMEBANK_CTA_FPS=4
FRAMEBANK_MAX_FRAMES=180
FRAMEBANK_HIGH_QUALITY_MAX_FRAMES=360

VISION_ACTOR_COUNT=2
OCR_ACTOR_COUNT=1
STT_ACTOR_COUNT=1
CLIP_ACTOR_COUNT=2
VLM_ACTOR_COUNT=0

YOLO_MODEL_NAME=yolo11s.pt
YOLO_BATCH_SIZE=16
YOLO_BATCH_SIZE=16
YOLO_TRACKING_ENABLED=false
YOLO_TRACKER=bytetrack.yaml

OCR_ENGINE=easyocr
OCR_HOOK_FPS=6
OCR_BODY_FPS=2
OCR_BATCH_SIZE=8

CLIP_MODEL_NAME=openai/clip-vit-base-patch32
CLIP_BATCH_SIZE=32
CLIP_DENSE_EMBEDDING_ENABLED=true

LOCAL_VLM_ENABLED=false
LOCAL_VLM_MODEL_NAME=
LOCAL_VLM_MAX_KEYFRAMES_PER_SCENE=6
```

### `bukae-backend/worker`

```env
USE_GPU_ACCELERATION=true
GPU_ALLOWED_IDS=7
SCENE_CONCURRENCY=1
WORKER_CONCURRENCY=1
GPU_PRESET=p4
NVENC_CQ_TARGET=25
```

추후 generation 트래픽 증가 시:

```env
GPU_ALLOWED_IDS=6,7
SCENE_CONCURRENCY=2
```

단 이 경우 `bukae-ai`의 `AI_EXPERIMENT_GPU_IDS`에서 6을 제거해야 한다.

## Observability

### 분석 job metric

- `analysis.framebank.frame_count`
- `analysis.framebank.decode_ms`
- `analysis.yolo.batch_size`
- `analysis.yolo.latency_ms`
- `analysis.ocr.latency_ms`
- `analysis.clip.latency_ms`
- `analysis.vlm.latency_ms`
- `analysis.gpu.id`
- `analysis.fallback.used`
- `analysis.scene_visual_event.count`

### 인코딩 job metric

- `encoding.gpu.id`
- `encoding.scene_concurrency`
- `encoding.ffmpeg.return_code`
- `encoding.nvenc.codec`
- `encoding.scene_render_ms`
- `encoding.final_concat_ms`
- `encoding.upload_ms`
- `encoding.retry.count`

### shared resource metric

- GPU utilization
- GPU memory used
- NVENC utilization
- NVDEC utilization
- CPU load average
- temp disk free
- temp write throughput
- queue depth
- job wait time

## Failure / Fallback 정책

### FrameBank 실패

- 원본 video capture가 실패하면 기존 OpenCV/scene capture 방식으로 fallback한다.
- FrameBank 일부 프레임 손상은 skip한다.
- 최소 프레임 수 미달이면 degraded analysis로 표시한다.

### YOLO 실패

- object timeline 없이 OCR/STT/CLIP 기반 분석을 계속한다.
- 분석 payload에는 `objectAnalysisStatus="unavailable"`을 표시한다.

### OCR 실패

- transcript 기반 자막 추정으로 fallback한다.
- 분석 payload에는 OCR confidence가 낮음을 표시한다.

### CLIP 실패

- content classifier와 metadata 기반 category fallback을 사용한다.

### VLM 실패

- VLM은 optional이다.
- 실패해도 Gemini/fallback summary로 분석을 계속한다.

### 인코딩 reserve 충돌

- backend worker에서 FFmpeg NVENC init 실패 또는 OOM이 감지되면 retry한다.
- 같은 시점에 AI lane scale-down이 가능하도록 운영 runbook을 둔다.
- 장기적으로는 generation queue depth가 일정 기준 이상이면 VLM lane을 자동으로 끈다.

## 실행 로드맵

### Phase 0. 운영 계측과 부하 테스트

현재 상태: `[보류]`

이 단계는 기능 개발 마감 후에 진행한다. 현재 우선순위는 benchmark 분석 기능 완성도와 결과 surface 검증이다.

- [보류] production 서버의 `nvidia-smi dmon` 또는 DCGM metric 수집
- [보류] benchmark analysis 10개 샘플 latency 측정
- [보류] backend encoding sample 10개 latency 측정
- [보류] analysis + encoding 동시 실행 stress test
- [x] `AI_GPU_IDS`, `GPU_ALLOWED_IDS`, `SCENE_CONCURRENCY` 현재값 문서화
- [x] GPU reserve 운영 모드 결정

완료 기준:

- 부하 테스트 재개 시 분석 단독, 인코딩 단독, 동시 실행의 p50/p95 latency가 기록되어 있다.
- 어떤 GPU를 analysis와 encoding이 쓰는지 명확하다.

### Phase 1. FrameBank 도입

- [x] `src/pipeline/framebank.py` 추가
- [x] hook/body/boundary sampling 정책 구현
- [x] frame quality score 구현
- [x] scene capture가 FrameBank frame을 재사용하도록 변경
- [x] FrameBank temp cleanup 정책 추가
- [x] 분석 payload에 `frame_bank_summary` 추가
- [x] YOLO batch input을 FrameBank 기반으로 부분 전환
- [x] OCR input을 FrameBank 기반으로 부분 전환

완료 기준:

- 기존 분석 결과와 하위 호환된다.
- FrameBank를 켠 경우 `analysisRawPayload.frame_bank_summary`가 생성된다.
- object metrics는 FrameBank batch detection 결과로 보강된다.
- OCR/text metrics는 FrameBank OCR 결과로 보강된다.
- 동일 영상에서 YOLO/OCR/CLIP이 같은 frame id를 기준으로 결과를 내는 완전 통합은 Phase 3~5에서 완료한다.

### Phase 2. GPU actor pool 확장

- [x] actor count 설정 추가
- [x] Ray actor pool을 lane별 count 기반으로 생성
- [x] GPU id routing 로그 추가
- [x] actor warmup 실패 시 degraded mode 처리
- [ ] 8GPU 서버에서 lane별 actor 분산과 반복 benchmark 기능 검증 기록

완료 기준:

- reserve GPU와 backend worker GPU가 충돌하지 않는다.
- balanced profile 기준 expected actor 수와 lane routing metadata가 일관되다.
- GPU 7 reserve 모드에서 backend encoding이 정상 실행된다.

실행 준비 상태:

- `scripts/inspect_analysis_lane_pool.py`로 현재 lane plan, preferred GPU, 실제 assigned GPU, reserve 충돌 여부를 한 번에 점검할 수 있다.
- 아직 체크박스를 닫지 않은 이유는 실제 8GPU production 서버에서 warmup 이후 반복 benchmark 실행 기록을 충분히 남기지 않았기 때문이다.

실서버 검증 절차:

1. 분석 워커를 reserve 포함 production 설정으로 기동한다.
2. 아래 명령으로 lane pool 스냅샷을 먼저 확인한다.

```bash
cd /home/bukae/bukae-ai
ANALYSIS_WORKER_MODE=production \
AI_GPU_IDS=0,1,2,3,4,5,6,7 \
AI_EXPERIMENT_GPU_IDS= \
ANALYSIS_GPU_RESERVE_COUNT=1 \
./venv/bin/python scripts/inspect_analysis_lane_pool.py
```

3. 출력 JSON에서 다음 항목을 우선 확인한다.

- `status.schedulable_gpu_ids`가 `[0,1,2,3,4,5,6]`인지
- `status.reserved_gpu_ids`가 `[7]`인지
- `checks.reserved_gpu_conflicts`가 빈 배열인지
- `checks.assigned_actor_total`이 `status.lane_plan`의 합과 일치하는지
- `checks.preferred_gpu_mismatches`가 비정상적으로 많지 않은지
- `status.degraded_mode`가 `false`인지

4. 이후 실제 benchmark job을 3~5개 연속으로 흘리면서 lane metadata와 benchmark 완료 로그를 함께 본다.

판정 기준:

- warmup 직후 reserve GPU가 actor assigned 목록에 나타나지 않는다.
- 분석 job 수행 중 lane metadata의 preferred/assigned GPU가 일관되다.
- balanced profile에서 actor 수가 schedulable GPU 수보다 적을 수 있으므로, `schedulable_gpu_coverage_complete=false`만으로 실패 판정을 내리지 않는다.
- degraded mode 없이 vision/audio lane이 유지된다.

### Phase 3. YOLO batch / tracking

- [x] FrameBank batch input으로 YOLO 변경
- [x] `YOLO_BATCH_SIZE` 설정 추가
- [x] object timeline 저장
- [x] scene object summary 저장
- [x] analysis tabs / deep dive object timeline 근거 반영
- [x] ByteTrack/BoT-SORT tracking 실험 flag 추가
- [x] 기존 person/product ratio와 하위 호환

완료 기준:

- 초반 3초 product/person/face proxy 타임라인이 분석 결과에 들어간다.
- batch inference가 단건 inference보다 처리량이 높다.

### Phase 4. OCR adaptive timeline

- [x] hook/body/CTA OCR sampling 분리
- [x] text event duration 병합
- [x] text area ratio 계산
- [x] number emphasis 추출
- [x] PaddleOCR A/B 옵션 추가
- [x] subtitle density metric 갱신

완료 기준:

- 빠르게 지나가는 자막을 기존보다 더 많이 잡는다.
- UI에서 scene별 자막 evidence를 보여줄 수 있다.

### Phase 5. Dense CLIP / visual embedding

- [x] FrameBank batch CLIP inference 구현
- [x] CLIP batch size 설정
- [x] scene별 semantic label 생성
- [x] visual motif clustering 추가
- [ ] SigLIP/OpenCLIP 후보 모델 실험
- [ ] 실제 benchmark 기준 scene semantic 품질 비교 로그 축적

완료 기준:

- 영상 전체 category뿐 아니라 scene별 visual semantic summary가 생성된다.
- 기본 CLIP 기준선과 대체 모델 실험 결과가 비교 가능하게 남아 있다.

참고:

- `clip_frame_evidence`, `clip_evidence_summary`, `representative_frames`는 이미 구현되어 있다.
- 이 단계의 핵심 구현인 batch inference, scene-level semantic labeling, motif clustering은 이미 반영됐다.
- 남은 일은 모델 대체 실험과 실제 benchmark 품질 비교 기록이다.

### Phase 6. Local VLM 실험

- [x] local VLM actor flag 추가
- [x] scene keyframe packer 구현
- [ ] 3B 모델로 기능 기준 POC 검증
- [x] VLM scene summary payload 추가
- [x] OOM fallback 구현
- [ ] shared GPU 모드에서 VLM on/off 비교 로그 축적

완료 기준:

- VLM이 꺼져 있어도 전체 분석이 정상 작동한다.
- VLM이 켜진 경우 scene visual summary 품질이 개선된다.

실행 원칙:

- Local VLM은 benchmark 전체를 직접 해석하는 메인 엔진이 아니라, scene keyframe pack을 읽고 시각 사실을 짧게 요약하는 보조 lane으로만 사용한다.
- 최종 전략 해석, deep dive, planning-grade synthesis는 기존 상위 LLM이 계속 담당한다.
- 처음부터 파인튜닝하지 않는다. 먼저 prompt + keyframe packing + eval set으로 품질을 검증한다.
- video 전체 dense frame을 그대로 넣지 않고, scene당 2~6장 keyframe만 압축해서 전달한다.

타당성 판단:

- 가능성은 충분하다. 2026-04-15 기준 공개 모델 중 Qwen2.5-VL 3B 계열과 SmolVLM2 2.2B 계열은 이미지/비디오 입력을 공식 지원하고, 2080 Ti급 단일 GPU에서도 scene summarizer 용도로는 현실적인 크기다.
- 다만 이 모델들을 benchmark 전체 분석 엔진으로 쓰면 latency와 VRAM 압박이 커지고, 숏폼 기획 문맥 해석 품질도 상위 LLM보다 떨어질 가능성이 높다.
- 따라서 로컬 VLM의 책임은 "화면에 무엇이 반복되는지", "씬 분위기와 장면 전환이 어떤지", "제품/인물/텍스트가 어떻게 배치되는지" 같은 visual fact extraction으로 제한한다.
- "왜 이게 바이럴인지", "어떤 기획 질문으로 이어질지", "우리 영상에 어떻게 적용할지" 같은 전략적 판단은 Gemini/상위 planning LLM에서 계속 처리한다.

권장 도입 순서:

1. SmolVLM2 2.2B 또는 동급 소형 모델로 scene summarizer POC를 만든다.
2. scene당 2~6장 keyframe을 묶어 visual summary payload를 생성한다.
3. latency / VRAM / summary 품질이 기준을 넘을 때만 Qwen2.5-VL 3B 계열로 상향 실험한다.
4. eval set에서 이득이 확인되기 전까지 7B 이상, 파인튜닝, production default enable은 보류한다.

### Phase 7. Shared production guardrail

- [x] backend worker GPU reserve env 문서화
- [x] analysis/encoding 동시 stress test 자동화 골격 준비
- [x] generation queue depth 기반 수동 runbook 작성
- [x] VLM lane disable switch 운영 문서화
- [x] temp/cache 용량 alert 추가

완료 기준:

- 분석 고도화 후에도 backend worker 인코딩 실패율이 증가하지 않는다.

운영 runbook:

1. VLM lane을 즉시 내릴 때는 아래처럼 환경변수만 바꿔 worker를 재기동한다.

```bash
LOCAL_VLM_ENABLED=false
LOCAL_VLM_MODEL_NAME=
```

2. temp/cache 압박을 먼저 확인할 때는 아래 스크립트를 사용한다.

```bash
cd /home/bukae/bukae-ai
./venv/bin/python scripts/check_runtime_guardrails.py --min-free-gb 20 --max-cache-gb 10
```

3. 경고가 뜨면 우선순위는 아래 순서다.

- `framebank` / `deep_dive_cache` 정리
- `LOCAL_VLM_ENABLED=false`로 VLM lane 비활성화
- reserve GPU 정책과 analysis burst를 다시 축소

현재 구현 메모:

- `scripts/check_runtime_guardrails.py`는 temp dir free space, tracked cache 크기, Local VLM 모델 설정 누락 여부를 보고 경고 시 exit code `2`를 반환한다.
- 이 스크립트는 cron/healthcheck에 붙일 수 있는 최소 경보 장치로 사용한다.
- `scripts/check_shared_gpu_topology.py`는 `bukae-ai/.env`와 `../bukae-backend/worker/.env`를 함께 읽어 reserve overlap, backend concurrency, Local VLM 운영 위험을 점검한다.
- `scripts/run_shared_gpu_stress_test.py`는 analysis command와 encoding command를 겹쳐 실행하고 `nvidia-smi` 샘플을 JSON으로 남기는 공통 stress automation 골격이다.
- 운영 상세는 `docs/architecture/shared-gpu-operations.md`에 정리한다.

## 검증 시나리오

### 분석 품질

- 상품 홍보형 10개
- 자기서사형 10개
- 브이로그형 10개
- 튜토리얼형 10개
- 자막 고밀도 영상 10개
- 얼굴 미노출 영상 10개

각 영상에서 확인할 항목:

- hook first 3 seconds evidence가 실제 영상과 맞는가
- OCR이 주요 자막을 놓치지 않는가
- object timeline이 제품/사람 등장 타이밍을 맞추는가
- scene capture가 검은 화면/전환 프레임이 아닌가
- structure analysis가 단순 영어 enum을 그대로 노출하지 않는가

### 성능

- 단일 benchmark 반복 성공 여부
- 3~5개 benchmark 연속 실행 시 기능 안정성
- 결과 payload와 로그 surface 일관성
- GPU memory peak
- temp disk peak

### 안정성

- 원본 다운로드 실패
- 썸네일 없음
- OCR 모델 로딩 실패
- YOLO OOM
- VLM OOM
- Supabase 업로드 실패
- backend FFmpeg NVENC 실패

## 공식 참고 자료

- Ray accelerator scheduling: `https://docs.ray.io/en/latest/ray-core/scheduling/accelerators.html`
- Ultralytics predict mode: `https://docs.ultralytics.com/modes/predict/`
- Ultralytics track mode: `https://docs.ultralytics.com/modes/track/`
- faster-whisper: `https://github.com/SYSTRAN/faster-whisper`
- PaddleOCR: `https://www.paddleocr.ai/main/en/index.html`
- Qwen2.5-VL Transformers: `https://huggingface.co/docs/transformers/en/model_doc/qwen2_5_vl`
- vLLM supported multimodal models: `https://docs.vllm.ai/en/latest/models/supported_models.html`
- NVIDIA DALI video decoder: `https://docs.nvidia.com/deeplearning/dali/user-guide/docs/operations/nvidia.dali.fn.decoders.video.html`

## 최종 판단

이 고도화의 1순위는 VLM 모델을 바로 붙이는 것이 아니다. 먼저 FrameBank와 GPU lane 구조를 잡아야 한다. 그래야 YOLO, OCR, CLIP, VLM, Gemini가 모두 같은 timestamp evidence 위에서 말하게 된다.

분석 엔진은 촘촘해지고, 인코딩 엔진은 reserve GPU와 concurrency 제한으로 보호되어야 한다. 이 두 조건이 동시에 만족되어야 실제 서비스에서 “분석은 깊고, 생성은 밀리지 않는” 구조가 된다.
