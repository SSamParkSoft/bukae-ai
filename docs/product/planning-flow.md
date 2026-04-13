# Planning Flow

## 목적

planning은 자유대화가 아니라 슬롯 충족형 인터뷰를 통해 기획 완성에 필요한 정보를 모으고, 그 결과를 기획안으로 합성하는 단계다.

## 입력

- 레퍼런스 영상 멀티모달 분석 결과
- 카테고리
- 얼굴 노출 방식
- 목표 길이 구간
- 촬영 / 제작 환경
- 업로드 플랫폼
- 사용자 인터뷰 응답
- 최신 산출물 피드백

## planning 전에 고정할 입력

- category
  - backend canonical enum
    - `PRODUCT_PROMOTION`
    - `REVIEW`
    - `TUTORIAL`
    - `VLOG`
    - `PERSONAL_BRANDING`
    - `VENUE_PROMOTION`
    - `ENTERTAINMENT`
  - AI runtime alias normalization
    - `TUTORIAL` -> `INFORMATION_TUTORIAL`
    - `VLOG` -> `DAILY_VLOG`
    - `VENUE_PROMOTION` -> `EVENT_PROMOTION`
- face exposure mode
  - `face-cam`
  - `part-shot`
  - `voiceover`
  - `no-face`
- target duration bucket
  - `15초 이내`
  - `15~30초`
  - `30~45초`
  - `45~60초`
- upload platforms
- `shootEnvironment`
  - 촬영 여부를 묻지 않고 사용 가능한 환경 / 소스 조건을 직접 받는다.
- 고정 입력 단계는 분석 요약을 다시 보여준 뒤 선택형-first로 잠근다.
- 사용자가 이미 가진 초기 아이디어가 있으면 planning seed로 함께 저장한다.

## 분석 결과 -> 질문 handoff

- planning 질문은 분석 결과를 본 뒤 시작한다.
- 첫 질문 전에 아래 분석 근거를 요약해 보여준다.
  - 훅 요약
  - 스토리 구조
  - 자막 스타일
  - 말투/나레이션 스타일
  - 컷 리듬
- 질문은 가능하면 `이 레퍼런스는 왜 이렇게 동작하는지`를 먼저 설명하고, 그다음 사용자 의도를 묻는다.

## 처리

### 1. Discovery

- 카테고리별 필수 슬롯을 로드한다.
- 현재 채워진 슬롯과 비어 있는 슬롯을 계산한다.
- 분석 근거를 바탕으로 다음 질문 후보를 만든다.
- 제안형 선택지를 우선 만들고 `직접 입력`을 마지막 옵션으로 남긴다.
- 기본 질문 순서는 아래를 따른다.
  1. `hook_point`
  2. `story_direction`
  3. `core_message`
  4. `target_reaction`
  5. `cta_goal`
- 단, category에 따라 첫 질문 슬롯은 다를 수 있다.
  - 자기서사형 / 브이로그형: 후킹, 스토리 방향, 성취/반전 포인트, 원하는 반응
  - 상품 홍보형 / 후기형 / 리뷰형: 강조할 장점, 사용자 경험/후기 포인트, 신뢰 vs 구매욕구, CTA
  - 정보 전달형 / 튜토리얼형: 핵심 메시지, 전개 방식, 정보성 반응, 저장/공유/팔로우 CTA

### 2. Conditional follow-up

- 답변이 비어 있거나 추상적이면 꼬리질문을 생성한다.
- 같은 슬롯에 대해 최대 2회까지 보완 질문을 허용한다.
- fallback 분석 경로일 때는 질문 전략을 남은 신호에 맞게 바꾼다.
- 슬롯별 종료 기준은 아래처럼 본다.
  - `hook_point`: 어필 포인트가 명확한가
  - `story_direction`: 과정/전개 방식이 정해졌는가
  - `core_message`: 한 줄 메시지가 있는가
  - `target_reaction`: 원하는 시청자 반응이 있는가
  - `cta_goal`: 행동 유도가 정해졌는가
- CTA가 이미 고정 입력에서 충분히 정해진 경우 planning에서는 방향 재확인만 하고 다음 슬롯으로 넘어갈 수 있다.

### 3. Synthesis

- 필수 슬롯이 충분히 채워지면 기획 방향 제안을 만든다.
- 한 줄 기획 요약, 핵심 후킹 문구, 전체 영상 흐름, 유도 반응, CTA 방향을 만든다.
- 이후 brief와 generation에 바로 연결 가능한 기획안 버전을 만든다.

## 필수 슬롯

- `hook_point`
- `story_direction`
- `core_message`
- `target_reaction`
- `cta_goal`

## 출력

- 기획 방향 제안
- 기획안 요약
- 바이럴 포인트
- 핵심 후킹 문구
- 전체 영상 흐름
- 승인 또는 보정 가능한 기획안 버전
