# Agent Conversation Simulation Report

작성일: 2026-03-26

## 목적

`bukae-ai`의 인터뷰형 에이전트가 실제 사용자와 대화하듯 자연스럽게 굴러가는지 점검했다.
이번 점검은 GPU 서버나 실 LLM 품질 평가가 아니라, 현재 코드베이스만으로 확인 가능한 대화 흐름 품질에 집중했다.

검토 기준은 아래 3가지다.

1. 질문 순서가 사람 입장에서 납득되는가
2. 짧거나 애매한 답변을 안전하게 처리하는가
3. 브리프 확인 단계에서 사용자의 수정 요청을 자연스럽게 다시 workflow로 되돌리는가

## 읽은 핵심 코드

- `src/agent/workflow.py`
- `src/agent/nodes/interviewer_node.py`
- `src/agent/interview_slots.py`
- `tests/test_workflow.py`
- `tests/test_workflow_conversation_regression.py`

## 점검 방법

### 1. 기존 회귀 자산 확인

기존 `tests/test_workflow.py`에는 이미 아래 대화형 핵심 로직이 단위 테스트로 존재했다.

- resume 시 질문 모드 복원
- answer confirmation 생성 및 수락
- brief review 승인
- brief review 수정 요청
- final confirm note 수집
- claim safety 해소
- product name 추출

즉, 토대는 이미 있었다.

### 2. 실제 대화 시나리오를 새 회귀 테스트로 추가

이번 점검에서는 단일 함수 테스트를 넘어서, 실제 대화처럼 이어지는 시나리오를 새 테스트로 묶었다.

추가 파일:

- `tests/test_workflow_conversation_regression.py`

추가한 시나리오는 아래 3개다.

1. 상품홍보 온보딩이 `상품명 -> 핵심 메시지 -> 해결 문제` 순서로 자연스럽게 이어지는지
2. 애매한 짧은 답변이 바로 저장되지 않고 확인 질문으로 한 번 더 안전하게 거르는지
3. 브리프 확인 단계에서 수정 요청이 슬롯 오염 없이 `reopen`으로 처리되는지

주의:

- 현재 로컬 환경에는 `GEMINI_API_KEY`가 없어서 live extractor 경로는 검증할 수 없다.
- 따라서 `product_name`, `core_message`처럼 LLM extractor 의존도가 있는 구간은 회귀 테스트에서 stubbed interpretation으로 고정했고,
  이번 보고서의 초점도 “실제 대화 흐름과 상태 전이”에 맞췄다.

## 시나리오별 결과

### 시나리오 A: 상품홍보 온보딩

의도:

- 사용자가 상품홍보 영상을 만든다고 했을 때, 에이전트가 먼저 제품 정체를 묻고
- 그 다음 핵심 메시지를 묻고
- 이후 문제 제기용 product detail 질문으로 넘어가는지 확인

관찰 결과:

1. 첫 질문은 `phase1_product`로 시작했고, 질문도 `상품 이름이나 제품 종류를 알려주세요.`로 자연스러웠다.
2. 사용자가 `클린봇 로봇청소기`라고 답하면 `filled_slots.product_name`에 정상 반영됐다.
3. 다음 질문은 다시 `phase1_product`에서 `한마디로 기억하게 만들 포인트를 알려주세요.`로 이어졌다.
4. 핵심 메시지를 채운 뒤에는 `phase2_product_detail`로 전환되며 `사람들이 가장 답답해하는 순간을 한 가지로 말해 주세요.`가 나왔다.

판정:

- 흐름은 매우 안정적이다.
- 최소한 상품홍보 초반 인터뷰는 사람이 보기에도 납득 가능한 순서로 구성돼 있다.

### 시나리오 B: 애매한 답변 처리

의도:

- 사용자가 `얼굴이 나와도 괜찮은지 알려주세요.`라는 질문에 `응 그럴거야`처럼 짧고 애매하게 답했을 때
- 시스템이 이를 바로 확정하지 않고 확인 질문을 한 번 더 요청하는지 확인

관찰 결과:

1. 답변 직후 workflow는 바로 다음 단계로 가지 않았다.
2. `answer_confirm` 모드로 전환되었고, `얼굴 노출` 의미를 확인하는 질문이 다시 생성됐다.
3. 사용자가 `네`라고 답하면 그제서야 `filled_slots.face_plan = 얼굴 노출`로 반영됐다.
4. `pending_confirmation`도 비워져서 상태가 깔끔하게 정리됐다.

판정:

- 이 부분은 실무적으로 꽤 좋다.
- 특히 짧은 긍정/부정 답변을 바로 슬롯에 꽂지 않고 확인 라운드를 거치는 점이 대화 안정성에 크게 기여한다.

### 시나리오 C: 브리프 확인 후 수정 요청

의도:

- 사용자가 브리프 요약을 보고 `타겟은 30대 맞벌이 부부로 바꿔줘`처럼 수정 요청을 보냈을 때
- 기존 슬롯을 함부로 덮어쓰지 않고, 피드백으로만 기록해 재기획 단계로 돌리는지 확인

관찰 결과:

1. `brief_review_done`는 `False`로 유지됐다.
2. `brief_review_feedback`에 사용자의 수정 요청이 그대로 남았다.
3. 기존 `filled_slots.target_audience`는 즉시 바뀌지 않았다.
4. 인터뷰 모드는 비워지고, workflow가 다음 재검토 단계로 이어질 수 있는 형태로 정리됐다.

판정:

- 이 흐름도 좋다.
- 브리프 수정 요청을 단순 슬롯 답변으로 오해하지 않는 점이 특히 중요하다.

## 총평

현재 인터뷰형 에이전트는 “실제 대화처럼 기본적으로 잘 굴러간다” 쪽에 가깝다.

특히 좋은 점:

- 질문 순서가 목적 중심으로 잘 정렬돼 있다.
- 애매한 답변을 confirmation으로 한 번 더 잡아준다.
- brief review와 final confirm이 일반 슬롯 수집과 섞이지 않는다.
- `trace_log`, `current_interview_mode`, `pending_confirmation` 같은 상태 모델이 비교적 분명하다.

현재 기준 종합 평가는 아래와 같다.

- 대화 상태 전이 안정성: 8.5/10
- 사용자 답변 해석 안정성: 8/10
- 질문 톤의 실무감: 8/10
- 멀티턴 자연스러움: 7.5/10

## 이번 점검에서 드러난 구조적 한계

### 1. 이름은 batch인데 실제로는 한 번에 한 슬롯씩 묻는 경우가 많다

`interviewer_node.py`와 `interview_slots.py`를 보면 `phase1_batch`와 `phase2_content`라는 이름이 있지만,
실제 `determine_question_slots()`와 `_select_mode_from_prioritized_slots()`는 대부분 `[:1]`만 선택한다.

즉, 설계 문서나 프롬프트 이름은 배치 인터뷰를 지향하지만,
현재 체감은 “짧고 좋은 단문 질문을 한 번에 하나씩 던지는 방식”에 더 가깝다.

이건 나쁜 건 아니지만, 아래처럼 분명한 trade-off가 있다.

- 장점: 사용자는 답하기 쉽다
- 단점: 전체 인터뷰 턴 수가 늘어난다

### 2. 질문 품질은 좋지만, 아직 완전히 사람 같은 압축 대화는 아니다

지금 질문은 대체로 친절하고 이유 설명도 붙어 있다.
다만 실제 현업 고급 상담형 에이전트처럼 보이려면, 이미 받은 답을 더 많이 참조해
`지금까지 들은 기준으로 보면 이런 선택지가 맞아 보여요` 같은 문맥 반영형 질문이 더 늘어날 필요가 있다.

### 3. 배치 질문 프롬프트와 실제 노드 구현 간의 차이가 있다

`src/agent/prompts/interviewer_prompt.yaml`은 번호형 다중 질문을 지향한다.
하지만 현재 노드 구현은 대부분 단일 슬롯 질문 템플릿으로 굴러간다.

즉, 프롬프트 문서의 이상형과 런타임 실제 동작 사이에 미세한 불일치가 있다.

## 추천 후속 작업

우선순위 순서로 정리하면 아래와 같다.

1. `phase1_batch`, `phase2_content`를 진짜 멀티-slot 질문으로 부분 복원한다.
2. 이미 채워진 `filled_slots`, `product_facts`, `creative_brief_review`를 더 적극 활용해서 질문 문맥화를 강화한다.
3. confirmation 질문도 더 자연스럽게 다듬는다.
   - 예: `제가 이해한 건 얼굴 노출이라는 뜻이에요.`보다 사용자 말투를 더 반영한 확인 문장
4. 이번에 추가한 시나리오 회귀 테스트를 기준선으로 두고, 향후 질문 톤 변경 시 반드시 함께 검증한다.

## 후속 구현 결과

위 추천 항목 중 1번과 4번을 이번 라운드에서 실제로 반영했다.

### 반영한 코드

- `src/agent/interview_slots.py`
- `src/agent/nodes/interviewer_node.py`
- `src/agent/workflow.py`
- `tests/test_interview_slots.py`
- `tests/test_interviewer_node.py`
- `tests/test_workflow.py`
- `tests/test_workflow_conversation_regression.py`

### 구현 내용

1. `phase1_batch`가 실제 batch처럼 동작하도록 슬롯 번들링 로직을 추가했다.
   - 이전: 대부분 한 번에 1개 슬롯만 질문
   - 이후: 상황에 따라 `target_duration_sec + target_audience + narration_type` 같은 묶음을 한 턴에 질문

2. `phase2_content`도 multi-slot bundle을 지원하도록 확장했다.
   - `style_preference + cta_intent` 같이 같이 물어도 되는 항목은 한 번에 묶을 수 있게 했다.

3. 질문 문장을 번호형 블록으로 바꿨다.
   - 예: `① 원하는 길이`, `② 타겟 시청자`, `③ 나레이션 방식`
   - 이 덕분에 사용자는 복붙형으로 답하기 쉬워졌고, 파서도 더 안정적으로 slot mapping이 가능해졌다.

4. resume 복원 로직도 같이 보강했다.
   - 다중 질문에서 `current_target_slots`가 비어 있어도, 질문 문구를 다시 읽어 슬롯을 복원할 수 있게 했다.
   - 특히 복원 순서를 질문 등장 순서대로 유지하게 바꿔서 번호형 답변이 잘못된 슬롯에 꽂히지 않도록 했다.

5. 실제 멀티턴 시뮬레이션 회귀를 추가했다.
   - batch 질문 발행
   - 번호형 답변 수집
   - 여러 슬롯 동시 반영
   - 이후 다음 질문 단계 전환
   까지 한 흐름으로 검증하게 했다.

### 체감상 좋아진 점

- 질문 턴 수가 줄어든다.
- 사용자는 “하나씩 캐묻는 봇”보다 “필요한 것만 묶어 묻는 기획 어시스턴트”처럼 느끼게 된다.
- 번호형 답변과 파서의 궁합이 좋아서 실제 운영 시 입력 안정성도 높다.

### 이번 라운드 검증 결과

실행한 테스트:

- `./venv/bin/python -m unittest tests.test_interview_slots`
- `./venv/bin/python -m unittest tests.test_interviewer_node`
- `./venv/bin/python -m unittest tests.test_workflow`
- `./venv/bin/python -m unittest tests.test_workflow_conversation_regression`
- `./venv/bin/python -m unittest discover -s tests`

최종 결과:

- `235 tests OK`

제약도 남아 있다.

- 로컬 환경에 `GEMINI_API_KEY`가 없어서 live extractor 품질은 아직 확인하지 못했다.
- 따라서 이번 라운드 검증은 batch 대화 구조와 상태 전이 안정성 중심이다.

## 후속 구현 결과 2차

첫 번째 배치 복원 이후, 바로 이어서 질문 문맥 반영력을 더 끌어올렸다.
핵심은 “여러 슬롯을 한 번에 묻는다”에서 멈추지 않고, “이미 들은 정보를 기억한 채 묻는다”로 한 단계 더 올리는 것이었다.

### 상세 task list

1. `phase1_batch` 질문이 이미 확보한 상품명과 핵심 메시지를 반영하도록 개선
2. `phase2_content` 질문이 상품명, 메시지, 타겟 시청자를 반영하도록 개선
3. 다중 질문 intro와 guide 문장을 더 자연스럽게 재구성
4. 관련 회귀 테스트 추가
5. 전체 테스트로 부작용 확인

### 실제 반영 내용

- `src/agent/nodes/interviewer_node.py`
  - `filled_slots`, `product_facts`를 질문 생성기로 전달
  - `phase1_batch`와 `phase2_content`에 contextual intro/context lead 추가
  - 상품명, 핵심 메시지, 타겟 시청자를 반영하는 helper 추가
- `tests/test_interviewer_node.py`
  - 상품명/메시지 반영 batch 질문 회귀 추가
  - 상품명/메시지/타겟 반영 content 질문 회귀 추가

### 체감 효과

- 질문이 더 이상 “빈 슬롯만 묻는 봇”처럼 보이지 않고, 앞서 들은 정보를 이어 받아 다음 결정을 돕는 기획 파트너처럼 보이기 시작했다.
- 특히 상품홍보 플로우에서 `상품명 -> 핵심 메시지 -> 촬영 설정`으로 넘어갈 때 대화 연결감이 크게 좋아졌다.

### 2차 검증 결과

- `./venv/bin/python -m unittest tests.test_interviewer_node`
- `./venv/bin/python -m unittest tests.test_workflow`
- `./venv/bin/python -m unittest discover -s tests`

결과:

- `237 tests OK`

## 후속 구현 결과 3차

이번 라운드에서는 사용자 체감상 가장 “기계적”으로 느껴질 수 있는 구간 두 곳을 손봤다.

1. 애매한 짧은 답변 뒤의 `answer_confirm`
2. 기획 브리프를 승인받는 `brief_review`

### 상세 task list

1. `answer_confirm` 문장을 raw answer 기반의 짧은 맥락 문장으로 재구성
2. 확인 질문에 상품명/핵심 메시지를 일부 반영
3. `AI_TTS`, `직접녹음`, `얼굴 노출` 같은 내부값을 사람 친화 표현으로 함께 제시
4. `brief_review`에 product-aware intro 추가
5. `brief_review`에 추천 각도, 예상 훅, must-keep signal, risk line을 같이 노출
6. “승인되면 바로 다음 제작 단계로 넘어간다”는 next-step 문구 추가
7. 새 대화 품질 회귀 테스트 추가
8. 전체 테스트로 회귀 확인

### 실제 반영 파일

- `src/agent/workflow.py`
  - `_build_answer_confirmation_question()` 고도화
  - 확인 질문용 context/value helper 추가
- `src/agent/nodes/interviewer_node.py`
  - `_build_brief_review_question()` 고도화
  - brief review intro/strategy/risk helper 추가
- `tests/test_workflow.py`
  - contextual confirmation 질문 회귀 추가
- `tests/test_interviewer_node.py`
  - brief review 질문이 추천 각도/훅/리스크를 드러내는지 회귀 추가
- `tests/test_workflow_conversation_regression.py`
  - planner처럼 보이는 brief review 질문 회귀 추가

### 대표 변화 예시

이전 confirmation:

- `제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요.`

이후 confirmation:

- `클린봇 로봇청소기 기준으로 보면, 방금 답변은 'ai로'로 들었어요.`
- `지금은 'AI 보이스' 쪽으로 이해했어요.`
- `제가 이해한 건 나레이션 방식이(가) 'AI_TTS'라는 뜻이에요.`

이전 brief review:

- 요약 + 승인 요청 중심

이후 brief review:

- 상품명 기준 intro
- 추천 방향 설명
- 예상 훅 제안
- 꼭 살릴 signal 노출
- 제작 전 risk line 노출
- 승인 시 다음 제작 단계로 바로 넘어간다는 안내

### 체감 효과

- `answer_confirm`가 단순 재확인 문장보다 “내 답을 이해하고 다시 확인하는” 느낌에 가까워졌다.
- `brief_review`는 더 이상 단순 승인 단계가 아니라, 작은 planner pitch처럼 읽히기 시작했다.
- 사용자는 “왜 이 방향을 추천하는지”를 질문 없이도 어느 정도 읽을 수 있게 됐다.

### 3차 검증 결과

실행한 테스트:

- `./venv/bin/python -m unittest tests.test_interviewer_node`
- `./venv/bin/python -m unittest tests.test_workflow`
- `./venv/bin/python -m unittest tests.test_workflow_conversation_regression`
- `./venv/bin/python -m unittest discover -s tests`

결과:

- `240 tests OK`

## 현재 종합 평가

초기 평가와 비교하면 현재 에이전트는 확실히 더 사람답게 굴러간다.

- 대화 상태 전이 안정성: `8.5 -> 8.8`
- 사용자 답변 해석 안정성: `8.0 -> 8.2`
- 질문 톤의 실무감: `8.0 -> 8.8`
- 멀티턴 자연스러움: `7.5 -> 8.5`

특히 좋아진 포인트는 아래와 같다.

- batch 질문이 실제로 batch처럼 동작한다
- 앞선 답변을 기억한 채 다음 질문을 던진다
- confirmation이 더 맥락 있고 덜 기계적이다
- brief review가 planner pitch처럼 보인다

## 아직 남은 과제

1. confirmation 자체를 더 슬롯별로 다르게 만들기
   - 예: `face_plan`은 촬영 구도 언어로, `narration_type`은 톤/편집 언어로
2. reopened slot과 추가 batch slot의 균형 더 다듬기
   - 지금은 수정 요청 슬롯을 우선으로 묻지만, 필요 슬롯을 함께 묶어 물을지 단독으로 물을지에 대한 세밀한 정책은 더 다듬을 수 있다
3. live LLM 조건에서 extractor 해석과 batch 답변 파싱이 실제로 얼마나 자연스럽게 맞물리는지 검증하기

## 후속 구현 결과 4차

이번 라운드에서는 위 남은 과제 중 2번을 실제로 반영했다.
핵심 목표는 `브리프 수정 요청이 그냥 메모로 끝나지 않고, 다음 질문 우선순위와 내용까지 바꾸는 것`이었다.

### 상세 task list

1. brief review feedback 문장에서 어떤 슬롯을 다시 열어야 하는지 구조적으로 분석
2. 분석 결과를 상태에 저장해 delta planner가 재사용하도록 연결
3. reopened slot이 기존 filled 값이 있어도 다시 `open`으로 보이도록 decision model 보강
4. reopened slot을 다음 질문 우선순위 최상단으로 올리기
5. 다음 질문 문장에 “방금 수정 요청한 내용”이 드러나도록 반영
6. 회귀 테스트 추가
7. 전체 테스트로 안정성 확인

### 실제 반영 파일

- `src/agent/interview_slots.py`
  - `analyze_brief_review_feedback()` 추가
  - `open_decisions` normalization에 `reopened`, `requested_value` 보존 추가
  - `build_decision_cards()`가 reopened decision을 `open`으로 유지하도록 보강
- `src/agent/workflow.py`
  - brief review feedback 수신 시 `brief_review_feedback_analysis` 저장
  - 슬롯 답변이 들어오면 reopened slot을 해소하는 상태 정리 로직 추가
  - snapshot/hydration에 새 상태 필드 반영
- `src/agent/nodes/analyzer_node.py`
  - delta planner가 feedback analysis를 읽어 reopened slot을 다시 열도록 보강
  - reopened slot을 우선순위 최상단으로 배치
  - reason에 수정 요청 value를 직접 반영
- `src/agent/nodes/interviewer_node.py`
  - batch follow-up 질문에 brief review 수정 요청 문맥이 보이도록 guide 문장 보강

### 바뀐 사용자 체감

이전:

- 사용자가 `타겟은 30대 맞벌이 부부로 바꿔줘`라고 말해도
- 시스템은 feedback text만 들고 있고
- 다음 질문이 style/CTA 같은 다른 항목으로 먼저 새어 나갈 수 있었다

이후:

- 시스템이 `target_audience`를 reopened slot으로 구조화해서 기억한다
- delta planner가 해당 슬롯을 실제 open decision으로 재계산한다
- interviewer가 다음 턴에서 그 수정 요청을 우선으로 다시 묻는다
- 질문 문장 안에도 `브리프 리뷰에서 타겟 시청자 방향을 '30대 맞벌이 부부' 쪽으로 바꾸고 싶다고 했어요` 같은 맥락이 드러난다

즉, 이제는 “수정 요청을 이해했다”가 상태와 질문 둘 다에서 보인다.

### 4차 검증 결과

실행한 테스트:

- `./venv/bin/python -m unittest tests.test_interviewer_node`
- `./venv/bin/python -m unittest tests.test_workflow`
- `./venv/bin/python -m unittest tests.test_analyzer_node`
- `./venv/bin/python -m unittest tests.test_workflow_conversation_regression`
- `./venv/bin/python -m unittest discover -s tests`

결과:

- `243 tests OK`

### 이번 라운드 평가

이번 변경으로 가장 좋아진 건 “에이전트가 수정 요청을 진짜 일감으로 받아들이는 느낌”이다.

- 이전에는 `feedback memory`
- 이제는 `feedback -> reopened slot -> delta plan -> next question`

이 연결이 생기면서, 대화형 에이전트의 실무감이 한 단계 더 올라갔다.

## 결론

현재 상태의 에이전트는 “실제 대화처럼 전혀 안 굴러가는 수준”을 확실히 넘었다.
이제는 기본 안정성을 넘어서, `실무형 기획 에이전트처럼 느껴지는 대화`에 가까워지고 있다.

이번 3차까지의 결론:

`잘 굴러간다.`
그리고 이제는 `상당히 그럴듯하게 굴러간다.`
다만 `실제 LLM 환경에서의 문장 품질과 해석 일관성`은 아직 최종 확인이 남아 있다.
