# 2026-04-16 Analysis Hardening Rollout

Status: completed
Completed at: 2026-04-21

## 완료 요약

- Local VLM payload surface, Dense CLIP 비교 로그 포맷, benchmark stage latency 표준화가 구현/문서 기준으로 닫혔다.
- Local VLM은 독립 actor lane 운영이 아니라 Gemini API 우선 scene summary와 heuristic fallback을 유지하는 MVP 경로로 정리했다.
- GPU 운영 부하/품질 비교 실측은 기능 마감 이후 별도 운영 검증으로 분리한다.

## 기준 문서

- source of truth: `docs/architecture/gpu-video-analysis-advancement-plan.md`
- 이 문서는 설계 복사본이 아니라, 실제 구현/검증 진행 상황을 실행 관점에서 정리하는 보조 작업 로그다.

## 목표

- GPU analysis advancement plan에서 아직 덜 닫힌 축만 추려서 실제 실행 순서로 관리한다.
- 특히 `Local VLM`, `Dense CLIP 비교 로그`, `Observability 마감`을 코드와 문서 기준으로 함께 정리한다.

## 현재 판단

### 이미 닫힌 축

- FrameBank 생성 및 payload surface
- GPU actor pool warmup / routing / reserve guardrail
- YOLO object timeline / scene object summary
- OCR adaptive text-event timeline
- shared GPU topology / runtime guardrail

### 아직 덜 닫힌 축

1. Local VLM
2. Dense CLIP 후속 비교 실험
3. benchmark observability 마감

## 남은 작업 묶음

### Wave 1. Local VLM 현실화

- [x] scene keyframe packer와 payload surface 존재 확인
- [x] heuristic fallback / disabled path 존재 확인
- [x] runtime 연결 여부 확인
- [x] payload에 execution mode / model family / latency / scene-keyframe 통계 추가
- [x] benchmark 로그에서 Local VLM on/off 비교에 필요한 핵심 필드 표준화
- [x] SmolVLM2 / Qwen2.5-VL 계열 POC 기준 payload shape 고정
- [x] 실제 모델 inference POC 또는 backend adapter 도입

### Wave 2. Dense CLIP 실험 마감

- [x] frame-bank batch CLIP / scene label / motif clustering 구현 확인
- [x] OpenAI CLIP vs SigLIP/OpenCLIP 비교 실험 경로 정리
- [x] 실제 benchmark 품질 비교 로그 포맷 정의

### Wave 3. Observability 마감

- [x] benchmark/planning/generation 공통 `latency_trace` surface 확인
- [x] benchmark 내부 stage 세그먼트 분해
- [x] analysis 고도화 경로(FrameBank, OCR, CLIP, Local VLM) latency를 비교 가능한 기준으로 표준화

## 이번 턴 작업 로그

- `gpu-video-analysis-advancement-plan.md`와 실제 구현을 다시 대조했다.
- Local VLM은 “부분 완료”가 맞지만, 현재 상태는 실모델 scene summarizer라기보다 heuristic fallback 중심이라는 점을 확인했다.
- Local VLM payload와 runtime log를 on/off 비교 가능한 형태로 보강하는 작업부터 시작한다.
- benchmark runtime이 `download_and_publish`, `thumbnail_analysis`, `analysis_tasks`, `frame_bank`, `clip_classification`, `local_vlm`, `deep_dive`, `response_assembly` 등 stage latency를 raw payload에 기록하도록 확장했다.
- Local VLM이 frame cleanup 전에 실행되도록 순서를 조정했고, SmolVLM2/Qwen2.5-VL 계열 adapter plan / scene prompt packet 계약을 payload에 고정했다.
- Local VLM payload에 model-family별 `adapterRequests`를 추가해 실제 backend 실행 직전 request shape를 Qwen2.5-VL / SmolVLM / InternVL 기준으로 표준화했다.
- benchmark stage timing에 taxonomy(`phase`, `capability`, `comparison_axis`, `comparison_lane`)를 붙였고, `frame_bank_object_enhancement` / `frame_bank_ocr_enhancement`를 분리해 FrameBank/OCR/CLIP/Local VLM latency를 동일 축에서 비교할 수 있게 정리했다.
- Dense CLIP result에 `clip_comparison_plan`과 `clip_quality_log`를 추가해 OpenAI CLIP baseline 대비 SigLIP/OpenCLIP 후보 비교 경로와 실제 quality 비교 로그 포맷을 고정했다.
- 제출 우선 전략으로 scene summary provider를 `gemini_api` 우선 경로로 전환했고, 실패 시 heuristic fallback으로 동일 payload contract를 유지하도록 정리했다.

## 메모

- 현재 actor pool은 `vision/audio/clip`만 독립 lane으로 운영한다.
- Local VLM은 payload 통합은 되어 있지만 독립 actor lane으로 분리된 상태는 아니다.
- 따라서 단기 우선순위는 “배선 추가”보다 “상태 해석 가능성 + 비교 로그 표준화”가 더 높다.
