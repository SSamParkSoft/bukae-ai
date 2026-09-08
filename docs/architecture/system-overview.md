# System Overview

> 2026-09-08 폐기 경계: 아래 인터뷰·PT1/PT2·project benchmark·brief 실행 설명은 과거 기록이며 현재 구현/검증 지시가 아니다. 현재 실행 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 유지하는 generation/template 및 과거 데이터의 읽기 계약까지 폐기한 것은 아니다.

## 목적

`bukae-ai`는 크리에이터를 위한 인터뷰형 숏폼 기획 에이전트의 실행 저장소다. 레퍼런스 영상의 멀티모달 분석 결과, 사용자의 고정 입력, 대화형 인터뷰 응답을 결합해 기획안과 씬별 산출물을 만든다.

## 사용자 기준 6단계

1. URL 입력 및 멀티모달 분석
2. 고정 입력 수집
3. 대화형 기획 보조
4. 조건부 꼬리질문
5. 기획안 생성
6. 산출물 생성 및 검수

## AI 런타임 기준 내부 매핑

- 레퍼런스 영상 분석
  - Gemini direct video analysis로 레퍼런스 영상의 핵심 구조를 추출한다.
  - 훅, 스토리 구조, CTA, 자막 밀도, 컷 리듬, 얼굴 노출, 제품 노출 방식 같은 근거 포인트를 만든다.
- 고정 입력 반영
  - 카테고리, 얼굴 노출 방식, 길이, 촬영 토글, 조건부 촬영 환경, 핵심 소재를 실행 제약조건으로 묶는다.
  - `shootPlanned`는 UI 토글 상태로 읽고, 실제 planning 품질 기준은 `shootEnvironment`와 `coreMaterial`을 더 중요하게 본다.
  - 사용자가 이미 갖고 있는 아이디어는 별도 2.5단계 seed field가 아니라 planning pt.1 질문 카드와 pt.2 대화에서 수집한다.
- 슬롯 충족형 인터뷰
  - `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`을 우선 수집한다.
  - 카테고리별 우선 슬롯과 LLM 기반 누락 슬롯 재시도 전략을 적용한다.
- 기획안 합성
  - 채워진 슬롯과 분석 근거를 합쳐 한 줄 기획 요약, 훅, 전체 흐름, 바이럴 포인트, CTA 방향을 만든다.
- 산출물 생성
  - Scene별 대본, 자막 스타일, 촬영 가이드를 생성한다.
- 내부 검수
  - 산출물이 슬롯, 카테고리 제약, 분석 근거와 모순되지 않는지 재검토한다.

## 운영 토폴로지

- AWS `api-server`가 workflow start, signal, persistence worker를 맡는다.
- GPU 서버의 `bukae-ai` worker가 `project-lifecycle` queue를 소비하며 분석, 인터뷰, 기획안, 산출물 생성을 실행한다.
- 사용자는 workflow history를 직접 읽지 않고 backend projection/API를 통해 상태를 본다.
- Temporal은 project lifecycle 안정성을 위한 필수 orchestration layer다.
- benchmark 분석은 Gemini direct 경로로 처리하며, `bukae-ai` worker는 benchmark 분석 때문에 Ray/GPU actor를 띄우지 않는다.
- 자세한 판단 기준은 `architecture/runtime-orchestration-decisions.md`를 따른다.

## 핵심 파일

- `src/platform/temporal_worker.py`
- `src/platform/workflows/project_workflow.py`
- `src/platform/benchmark_runtime.py`
- `src/platform/runtime_entrypoints.py`
- `src/platform/planning_runtime_bridge.py`
- `src/platform/generation_runtime.py`
