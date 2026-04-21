# Legacy Surface Cleanup

Status: completed
Started: 2026-04-21
Owner: bukae-ai

## 목적

구조 정리 이후 남아 있는 legacy 표기, compatibility shim, 호환 DTO, agent graph 계층을 분류하고 제거 가능한 항목부터 정리한다.

## 원칙

- 제품 플로우를 깨는 계약 필드는 즉시 삭제하지 않는다.
- 사용처가 없는 helper, 로그 명칭, 캐시 산출물은 바로 정리한다.
- compatibility shim은 사용처 0 확인 후 제거하며, 이번 라운드에서 정리 완료했다.
- `src/agent`는 prompt/LLM/runtime support 저장소로 유지하고, 삭제된 legacy graph/nodes 기준 서술은 갱신한다.

## 1. 즉시 제거

- [x] 미사용 `to_legacy_creative_brief` helper를 삭제한다.
- [x] `legacy_thumbnail_url` source 명칭을 현재 의미에 맞게 바꾼다.
- [x] FrameBank 로그의 `legacy_yolo`, `legacy_ocr` 명칭을 현재 의미에 맞게 바꾼다.
- [x] `__pycache__` 산출물을 정리한다.

## 2. 호환 유지

- [x] `src/platform/*.py` compatibility shim 사용처가 남아 있는지 점검한다.
- [x] shim은 내부 사용처 0 확인 후 제거했다.
- [x] `shootPlanned`는 UI helper로만 유지하고, `shoot_planned`는 AI canonical fact sheet/generation context에서 제거한다.
- [x] `workspace_entered`, `pt1_complete`는 PT1 -> PT2 신규 계약에서 제거하고 `planning_workspace_entered`로 수렴한다.

## 3. 후속 전환

- [x] `src/agent/nodes/*` legacy graph node와 신규 platform runtime의 장기 관계를 결정한다.
- [x] `src/agent/planning_schema*.py`를 bridge 계층으로 유지할지 platform planning 하위로 옮길지 결정한다.
- [x] compatibility shim 제거 계획을 runtime cleanup으로 승격하고 실제 제거까지 완료했다.
- [ ] prompt store `src/agent/prompts`를 유지할지 domain별 하위 디렉터리로 나눌지 결정한다.
- [ ] `runtime_entrypoints.py`를 benchmark/planning/generation orchestration 패키지로 더 쪼갤지 결정한다.

## 현재 남은 legacy/임시성 항목

- `shootPlanned` / `shoot_planned`: UI helper 외의 canonical AI 계약에서는 사용하지 않는다.
- `workspace_entered` / `pt1_complete`: 신규 계약에서는 제거하고 `planning_workspace_entered`만 유지한다.
- `src/agent/prompts/*`: 현재는 active prompt bundle 저장소로 쓰이며, domain별 분리 여부만 남았다.
- `src/platform/runtime_entrypoints.py`: legacy는 아니지만 이름 정리를 마쳤고, 추가 물리 분해 여부만 남았다.

## 최소 검증

- `./venv/bin/python -m ruff check src/pipeline src/platform/generation`
- `./venv/bin/python -m unittest tests.test_generation_context tests.test_benchmark_runtime`
- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python scripts/check_runtime_contracts.py`
