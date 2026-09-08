# Fixed Input Schema

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

## 목적

고정 입력은 대화형 planning 전에 반드시 잠가야 하는 초기 제약조건이다. 이 값들은 질문 우선순위, category별 질문 템플릿, 산출물 현실성을 결정한다.

분석 단계에서는 category나 제작 조건을 묻지 않는다. 분석 결과를 보여준 뒤, 기획 프리세팅 단계에서 아래 값을 받는다.

## 현재 UI 기준 필수 입력

- 카테고리
  - 상품 홍보형
  - 정보 전달형
  - 후기/리뷰형
  - 브이로그형
  - 자기서사형
  - 챌린지/밈 활용형
  - 인터뷰/토크형
  - 튜토리얼형
- 얼굴 노출 방식
  - 얼굴 포함 직접 출연
  - 손/신체 일부만 등장
  - 목소리만 사용
  - 화면 녹화나 자료 위주
- 목표 영상 길이
  - 15초 이내
  - 15~30초
  - 30~45초
  - 45~60초
- 촬영 환경 설정
  - planning과 generation에서 실제 제작 조건을 제한하는 canonical 촬영 제약이다.
  - UI는 `shootPlanned` 토글로 입력 영역을 열 수 있지만 yes/no 자체는 AI 판단 기준이 아니다.
  - 예: 집, 사무실, 매장, 야외, 차 안, 학교, 화면 녹화, 기존 사진/자료 위주
- 핵심 소재 / 참고사항
  - 사용자가 이미 가진 제품 정보, 경험, 보여주고 싶은 포인트, 제약 메모

## 현재 UI 기준 받지 않는 항목

- 플랫폼 선택 필드
- 별도 아이디어 seed 필드
- 별도 초기 seed textarea

이 값들은 지금 단계의 필수 입력이 아니다. 필요한 경우 planning pt.1 질문 카드나 pt.2 대화에서 보완한다.

## 활용 규칙

- 카테고리는 category별 질문 매트릭스 라우팅 키로 사용한다.
- 얼굴 노출 방식은 훅 방식, shot 구성, 촬영 가이드 제한으로 사용한다.
- 길이는 scene 수와 cut rhythm 제약으로 사용한다.
- `shootPlanned`는 UI helper로만 유지한다.
- `shootEnvironment`는 실제 제작 가능 범위를 제한하는 핵심 supporting constraint다.
- `coreMaterial`은 planning pt.1 질문 생성 전 LLM 선분류 대상이다.
- 자유서술 선분류는 `product_promotion_pt1_text_field_classifier_prompt` LLM 호출만 canonical source다.
- 분류 결과는 `source_prefill.subject_card`, `source_prefill.slot_prefill`로 정규화하고 `canonicalSlotState.source_prefill` / planning artifacts에 보존한다.
- 규칙 기반 분류 fallback은 사용하지 않는다. LLM 분류가 실패하면 planning activity를 실패 처리한다.

## 현재 runtime bridge 메모

- `shoot_planned`는 AI normalized fact sheet와 generation context에서 사용하지 않는다.
- `shoot_environment`는 촬영 조건의 단일 canonical slot이다.
- `shoot_environment`가 비어 있으면 planning에서 중요 follow-up slot으로 남길 수 있다.
- `core_material`은 원문으로 보존하고, 해석된 상품 정보/슬롯 후보는 `source_prefill`만 사용한다.
- generation context는 fact sheet 값이 비어 있으면 LLM이 만든 `source_prefill.subject_card`와 `source_prefill.slot_prefill`을 보조 입력으로 사용한다.
- 초기 아이디어나 만들고 싶은 방향은 별도 고정 입력 seed가 아니라 pt.1 질문 카드와 pt.2 대화에서 수집한다.
- 현재 AI 슬롯 모델은 고정 입력 전체를 독립 인터뷰 슬롯으로 다루지 않고, planning runtime의 supporting constraint로 먼저 읽는다.
