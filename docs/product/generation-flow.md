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

## 출력

- Scene별 대본
- Scene별 자막 스타일
- Scene별 촬영 가이드
- 바이럴 포인트와 산출 근거
- 최종 CTA 문구
- generation quality review
- artifact metadata
