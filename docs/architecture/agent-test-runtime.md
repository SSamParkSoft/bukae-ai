# Agent Test Runtime

`agent-test`는 backend 정적 페이지이지만, 이 저장소는 그 흐름을 위한 AI activity와 failure surface를 제공한다.

## 문서 목적

- 하네스가 `agent-test` 화면에서 어떤 AI 런타임 계약을 검증해야 하는지 정리한다.

## 검증 대상

- 분석 결과가 projection surface로 전달되는지
- 슬롯 인터뷰 질문과 꼬리질문이 생성되는지
- 기획안 승인 후 산출물 생성으로 자연스럽게 넘어가는지
- 단계별 failure source가 일관되게 분류되는지

## 확인 포인트

- benchmark fixture와 실제 URL 모두 처리 가능한가
- 고정 입력 이후 슬롯 인터뷰 질문이 자연스럽게 이어지는가
- 기획 방향 제안과 기획안 버전이 안정적으로 생성되는가
- generation 결과가 Scene별 preview와 QA surface를 채우는가
- failure source가 benchmark / intake / planning / generation으로 올바르게 분류되는가
