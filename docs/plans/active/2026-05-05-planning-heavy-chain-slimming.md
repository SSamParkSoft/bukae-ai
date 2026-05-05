# Planning Heavy Chain Slimming

## 배경

`finalize_planning`은 최종 기획안 / brief / generation blueprint를 만드는 지점이다.

기존 full planning LLM chain은 아래 단계를 실행할 수 있었다.

1. reference forensics
2. selection policy
3. angle explorer
4. angle judge
5. blueprint builder
6. quality critic
   - selection critic
   - originality critic
   - production critic
   - hook critic
   - proof critic
   - CTA critic
   - brand voice critic
   - critic arbitration
7. blueprint repair
8. quality critic recheck
9. execution polish
10. clarifying question polish
11. slot readiness evaluator

이 구조는 검수 밀도는 높지만 MVP의 상품홍보 베타 목표에는 과하다.

현재 목표는 고난도 심사 리포트가 아니라, 레퍼런스 구조와 사용자 입력을 반영한 촬영 가능한 4씬 기획안을 빠르게 만드는 것이다.

## 변경 목표

- `PRODUCT_PROMOTION` finalize는 fast standard planner를 기본 경로로 고정한다.
- full heavy planning chain은 명시적으로 켠 경우에만 실행한다.
- heavy chain을 켜더라도 7개 critic fan-out 대신 compact critic을 기본으로 쓴다.
- finalize에서는 추가 질문 충분성 평가용 slot readiness LLM을 기본으로 실행하지 않는다.
- repair loop 기본값은 0으로 낮춘다.

## 신규 / 변경 설정

```env
PLANNING_LLM_FAST_FINALIZE_ENABLED=true
PLANNING_LLM_FORCE_PRODUCT_PROMOTION_FAST_FINALIZE=true
PLANNING_LLM_HEAVY_CHAIN_ENABLED=false
PLANNING_LLM_COMPACT_CRITIC_ENABLED=true
PLANNING_LLM_FINALIZE_READINESS_ENABLED=false
PLANNING_LLM_REPAIR_MAX=0
```

운영 기본값은 위와 같다.

품질 실험이나 내부 디버깅에서 full chain을 다시 켜려면:

```env
PLANNING_LLM_HEAVY_CHAIN_ENABLED=true
PLANNING_LLM_REPAIR_MAX=1
```

기존 7개 critic fan-out까지 되살리려면:

```env
PLANNING_LLM_COMPACT_CRITIC_ENABLED=false
```

## 구현 내용

### 1. Product promotion fast finalize 강제

`planning_mode=finalize`이고 category가 `PRODUCT_PROMOTION`이면 핵심 슬롯 일부가 약해도 fast standard planner를 사용한다.

이 경로는 다음 artifact를 deterministic하게 만든다.

- reference dimension cards
- selection policy
- winning angle
- evidence pack
- 4 scene storyboard rewrite plan
- filming guide blueprint
- script blueprint
- quality scores
- planning trace

### 2. Heavy chain opt-in

fast finalize 조건에 맞지 않고 `PLANNING_LLM_HEAVY_CHAIN_ENABLED=false`이면 heavy LLM chain을 실행하지 않는다.

이 경우 runtime bridge의 기본 planning output으로 수렴한다.

### 3. Compact critic

heavy chain이 켜져 있어도 기본 critic은 `planning_quality_critic` 1회로 처리한다.

기존 7개 critic + arbitration은 `PLANNING_LLM_COMPACT_CRITIC_ENABLED=false`일 때만 실행한다.

### 4. Finalize readiness skip

`finalize_planning`은 질문 충분성 평가 단계가 아니라 최종 생성 단계다.

따라서 기본값에서는 `_attach_llm_slot_readiness`를 실행하지 않는다.

## 기대 효과

- PT1 이후 finalize까지의 불필요한 LLM 호출 수 감소
- full chain으로 잘못 떨어지는 케이스 감소
- generation 전 기획 단계 대기 시간 감소
- PT2 질문/충분성 평가와 최종 기획 생성 책임 분리

## 검증

```bash
cd /Users/sehyeon/bukae/bukae-ai
./venv/bin/python -m unittest tests.test_planning_llm_engine
./venv/bin/python -m unittest tests.test_runtime_entrypoints
./venv/bin/python -m unittest discover -s tests
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python scripts/check_runtime_contracts.py
```
