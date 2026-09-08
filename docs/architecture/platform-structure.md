# Platform Structure

## 현재 책임

`src/platform`은 Temporal/API orchestration, provider 실행 조합, 계약/검증과 결과 조립을 담당한다. LLM client/prompt는 src/agent, 공유 category 규칙은 src/domain에 둔다.

## 일반분석과 ideation

- activities/reference_intelligence_activities.py: metadata와 일반분석, 기존 read-only prompt helper.
- benchmark/benchmark_runtime.py 및 engines/gemini_direct_engine.py: 일반분석이 사용하는 async Gemini 실행. 프로젝트 benchmark 전용 branch는 제거했다.
- benchmark/source_materializer.py, Apify/URI/Files/download helper: 일반분석 source 획득/cleanup을 위해 유지.
- benchmark/thumbnail_assets.py: Reference private thumbnail 경로 유지.
- benchmark/visual_motion_analysis.py: generation이 사용하는 compact_visual_motion_beats 유지.
- reference_ideation/runtime.py 및 activities.py: 두 핵심 요약으로 네 기획 생성. 일반분석 함수를 호출하지 않는다.
- reference_intelligence/contracts.py: V3/ideation과 과거 Common closed 결과의 검증/read-only 변환. 신규 Common 실행은 없다.

## Template/planning/generation

- reference_template: template 준비/정규화.
- planning/category_context.py: generation에서도 사용하는 category context.
- planning/planning_llm_engine.py 및 bridge/state/readiness: template finalize가 재사용하므로 유지.
- planning/pt1_question_profiles.py: 이름과 달리 남은 세 상수는 planner bridge가 사용한다.
- agent/interview_slots.py: shared extractor/label/review helper만 유지.
- agent/prompt_registry.py: readiness 목적만 유지. 질문 prompt 26개와 PT1/PT2 engine은 제거했다.
- generation: 기존 generation/variant/guide/artifact/QA와 template scene 전체길이 처리 유지.
- runtime_entrypoints.py: retained planning 결과와 generation wrapper. PT2 detail 및 benchmark 재수출 제거.
- runtime_surfaces.py: planner/generation 공용 surface 유지.

## Worker와 workflow

temporal_worker.py는 일반분석/ideation worker와 ProjectWorkflow worker를 함께 실행한다. ProjectWorkflow 및 generation/template 활동을 유지한다. template용 intake/planning은 공유 경계이며 non-template 질문을 실행하지 않는다.

workflows의 공용 queue/state, timeout/retry/cancel, planning/generation persistence는 남는다. benchmark/brief 실행과 PT1/PT2 분기만 제거한다. 폐기된 signal은 rejection-only이며 새 실행을 예약하지 않는다.

## 변경 안전성

폴더명/과거 기능명만으로 공유 모듈을 삭제하지 않는다. test_pt1_question_engine.py에도 retained readiness 검증이 남는다. 과거 결과 읽기를 구버전 실행과 혼동하지 않는다. 기존 Temporal history/cutover는 배포 전에 별도로 확인한다.
