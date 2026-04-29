# Generation Flow

## 목적

generation은 승인된 기획안을 씬 단위의 실행 가능한 산출물로 변환하고, 내부 검수로 결과를 다듬는 단계다.

## 입력

- 승인된 기획안
- 선택된 메시지 방향
- 고정 입력 제약조건
- 카테고리별 구조 규칙
- 레퍼런스 분석 근거
- generation mode

## 처리

1. Scene 구조 설계
  - 훅, 전개, 증거, CTA 배치를 결정한다.
2. 산출물 생성
  - Scene별 대본, 자막 스타일, 촬영 가이드를 작성한다.
3. 근거 연결
  - 각 Scene이 어떤 분석 근거와 사용자 응답을 반영했는지 정리한다.
4. 내부 검수
  - 슬롯 누락, 카테고리 부적합, CTA 불일치, 근거 약화를 점검한다.
5. 보정
  - reviewer / repair loop로 누락이나 모순을 줄인다.

## LLM Context / Cost Policy

generation LLM loop는 deterministic draft를 먼저 만든 뒤, 원본 benchmark/planning payload 전체가 아니라 `generation_context_pack`을 사용한다.

- `grounded_fact_pack`, 사용자 입력, benchmark contract, planning contract, claim safety contract는 compact 후에도 보존한다.
- raw benchmark analysis, deep dive, planning artifacts는 downstream 판단에 필요한 요약과 대표 구조만 전달한다.
- global polish는 guide/script 전체를 다듬되 compact context만 받는다.
- hook/proof/CTA/director polish는 전체 guide/script를 다시 생성하지 않고 `scene_patches`, `filming_guide_patches`만 반환한다.
- patch 결과는 deterministic merge 후 기존 script renderer로 다시 markdown을 만든다.

기본 모델 route는 다음 운영 정책을 따른다.

| 단계 | 기본 route | 기본 모델 | 비고 |
| --- | --- | --- | --- |
| global generation polish | `quality` | `gemini-2.5-flash` | compact context 기반 전체 polish |
| hook/proof/CTA/director targeted polish | `fast` | `gemini-3.1-flash-lite-preview` | patch-only 보정 |
| output reviewer | `review` | `gemini-2.5-pro` | 최종 검수와 corrective action 판단 |
| generation repair | `quality` | `gemini-2.5-flash` | reviewer blocker가 있을 때만 수행 |

운영자는 다음 로그로 prompt 비용과 context 절감 효과를 확인한다.

- `[GenerationContextCompact]`: source context 대비 compact pack 크기, 핵심 fact/contract 수
- `[GenerationRoute]`: prompt별 route/model 선택
- `[GeminiClient] ... usage`: prompt/output/thoughts/cached/billable tokens, cache hit ratio, estimated cost

명시적 context caching은 현재 기본 적용하지 않는다. compaction 이후에도 동일한 대형 prefix가 여러 generation prompt에서 반복되고 `cached_tokens`와 비용 로그상 이득이 명확할 때 재검토한다.

## 출력

- Scene별 대본
- Scene별 자막 스타일
- Scene별 촬영 가이드
- 바이럴 포인트와 산출 근거
- 최종 CTA 문구
- generation quality review
- artifact metadata
