# Platform Structure

## 현재 책임

`src/platform`은 Temporal/API orchestration, provider 실행 조합, 계약/검증과 결과 조립을 담당한다. LLM client/prompt는 src/agent, 공유 category 규칙은 src/domain에 둔다.

## 일반분석과 ideation

- activities/reference_intelligence_activities.py: metadata와 일반분석. 미사용 prompt activity/helper는 제거했다.
- benchmark/benchmark_runtime.py 및 engines/gemini_direct_engine.py: 일반분석이 사용하는 async Gemini 실행. 프로젝트 benchmark 전용 branch는 제거했다.
- benchmark/source_materializer.py, Apify/URI/Files/download helper: 일반분석 source 획득/cleanup을 위해 유지.
- benchmark/video_transfer_storage.py: 활성 social Files API 전송의 전용 디스크 자리·파일 잠금·공간 검사·잔여 파일 정리. engine/Files helper는 이 수명 경계를 사용하고 temporal_worker는 시작 검증과 주기 청소를 소유한다.
- 신규 stored thumbnail의 프레임 추출/upload는 제거했다. AI completion의 `privateThumbnail`은 `schemaVersion=reference-analysis-thumbnail.v1`, `thumbnailStorageKey=null` shape를 유지한다.
- benchmark/visual_motion_analysis.py: generation이 사용하는 compact_visual_motion_beats 유지.
- reference_ideation/runtime.py 및 activities.py: 두 핵심 요약으로 네 기획 생성. 일반분석 함수를 호출하지 않는다.
- reference_intelligence/contracts.py: V3/ideation과 과거 Common closed 결과의 검증/read-only 변환. 신규 Common 실행은 없다.

## 폐기와 공유 경계

planning/generation leaf·readiness·reference-template·프롬프트·설정·전용 테스트와 project serializer/ack helper까지 제거했다. 과거 Common/result closed validator와 현재 source/storage/SDK는 보존한다. 미사용 prompt DTO/텍스트 변환과 cleanup receipt helper는 제거했다.

## Worker

`temporal_worker.py`는 workflow 없이 reference 활동 세 개만 등록한다. `ProjectWorkflow`, planning/generation 활동과 `runtime_entrypoints.py`는 제거했다. source auth health, reconnect supervisor, metrics, engine `finally` cleanup과 namespace reaper는 유지한다.

기존 project job 실패를 허용하며 replay/대기 호환은 요구하지 않는다. DB와 과거 result schema는 삭제하지 않는다.
