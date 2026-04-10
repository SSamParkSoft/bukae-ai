# Fixture Strategy

## 문서 목적

- 하네스가 어떤 fixture 세트로 런타임 계약을 검증할지 정의한다.

## fixture 분류

- benchmark fixture
  - 정상 URL 대체용
  - 빠른 회귀 검사용
- category fixture
  - 상품 홍보형
  - 정보 전달형
  - 자기서사형
  - 브이로그형
- degraded analysis fixture
  - OCR 약함
  - STT 약함
  - 둘 다 약함
- revision fixture
  - brief revision note 포함
  - generation feedback 포함

## 최소 권장 세트

1. `fixture://product-hook-proof-fastcut`
  - benchmark happy path
2. product promotion fixed-input fixture
  - proof / CTA / duration 검증
3. self-story fixture
  - hook / story direction / target reaction 검증
4. degraded OCR fixture
  - text empty but visual/audio retained
5. generation feedback fixture
  - corrective action을 planning revision으로 되돌리는 검증

## fixture 선정 원칙

- 한 fixture는 한 실패 원인만 대표하게 만든다.
- category 차이는 fixture 레벨에서 분리한다.
- fallback fixture는 hard failure와 degraded success를 구분할 수 있어야 한다.
- revision fixture는 user note와 reviewer corrective action을 함께 포함하는 편이 좋다.
