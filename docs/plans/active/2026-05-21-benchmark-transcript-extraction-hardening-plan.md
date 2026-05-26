# Benchmark Transcript Extraction Hardening Plan

## 작업일자

- 2026-05-21

## 배경

인스타그램 벤치마크 분석에서 메인 benchmark 분석은 성공했지만, 별도 transcript extraction이 `MAX_TOKENS` 또는 timeout으로 실패했다.

## 현재 진행 상태

- 2026-05-21 로컬 구현 완료
- 2026-05-21 GPU worker 반영 완료
- 2026-05-21 worker 재시작 완료
- GPU host 원격 검증 완료
- output token 제한 하향 없음
- prompt 반복 억제, normalizer repetition guard, `MAX_TOKENS` trace 세분화까지 구현
- 운영 transcript extraction 재관찰 대기 중

관측 로그:

- `project_id=beab2425-f48b-4de4-92c0-11445e5e31d8`
  - 18.878초, 7.9MB 인스타 영상
  - benchmark `generateContent`는 200 OK, 최종 `INTAKE_READY`
  - transcript extraction은 200 OK 응답을 받았지만 `finish_reason=MAX_TOKENS`
  - `full_spoken_transcript`에서 `2분 뒤에 가고` 류의 문장이 반복되며 JSON이 잘림
- `project_id=6b07d651-da88-4a31-a7e5-e651aa4d02a4`
  - 13.442초, 2.5MB 인스타 영상
  - benchmark `generateContent`는 200 OK, 최종 `INTAKE_READY`
  - transcript extraction은 45초 timeout

현재 패치로 transcript 실패는 benchmark 전체 실패로 전파되지 않는다. 남은 문제는 scene transcript 품질과 안정성이다.

배포/검증 결과:

- Local validation:
  - `py_compile`: pass
  - transcript/source 관련 targeted tests: `Ran 15 tests`, `OK`
  - broader related tests: `Ran 65 tests`, `OK`
  - full unit test suite: `Ran 437 tests`, `OK (skipped=5)`
  - `git diff --check`: pass
- GPU validation:
  - `py_compile`: pass
  - transcript/source 관련 remote tests: `Ran 15 tests`, `OK`
  - Temporal worker 재시작 및 registration 완료

## 현재 구조

- Prompt: `src/platform/benchmark/prompts/gemini_transcript_extraction_prompt.py`
- Runtime call: `src/platform/benchmark/engines/gemini_direct_engine.py`
- Normalizer/scene merge: `src/platform/benchmark/transcript_extraction.py`
- Output target: `benchmark_scene_transcripts.scenes[].spoken_transcript`

수정 전 transcript prompt는 다음 성격이 강했다.

- 실제 발화와 화면 텍스트를 최대한 빠짐없이 구조화
- 전체 발화를 `full_spoken_transcript`에 누락 없이 이어 쓰기
- 발화가 길면 여러 segment로 분리
- 반복 음성, 중복 자막, 불확실한 음절에 대한 압축 규칙은 없음
- `full_spoken_transcript`, `segments[].text` 길이 제한 없음
- 출력 상한은 기본 `BENCHMARK_TRANSCRIPT_EXTRACTION_MAX_OUTPUT_TOKENS=12000`

## 원인 분석

### 1. "누락 없이" 규칙이 반복 발화에서 폭주를 유도함

수정 전 prompt는 `전체 발화는 full_spoken_transcript에 누락 없이 이어 씁니다.`라고 되어 있었다. 짧은 밈/릴스에서 같은 음절이나 문장이 반복되면 모델은 이를 축약하지 않고 모두 복사하려고 했다.

특히 음성이 불명확하거나 배경음/효과음/짧은 반복 구간이 섞이면, 모델은 실제 발화와 리듬/후렴/반복음을 구분하지 못하고 같은 phrase를 계속 이어 쓰는 경향이 생긴다.

### 2. full transcript와 segment가 같은 정보를 중복 보유함

현재 스키마는 `full_spoken_transcript`와 `segments[].text`를 모두 요구한다. 모델은 같은 텍스트를 전체 필드와 segment 필드에 이중으로 출력해야 한다. 긴 발화나 반복 발화에서는 이 중복이 token 사용량을 빠르게 키운다.

실제 로그에서도 `candidates_token_count=11986`로 출력 상한에 거의 도달했다.

### 3. 반복 collapse 규칙이 없음

반복이 실제 콘텐츠인 경우에도 사용자에게 필요한 것은 대개 다음 둘 중 하나다.

- 정확히 몇 번 반복했는지보다 "반복되는 구호/후렴"이라는 사실
- scene별 대표 발화 또는 화면 텍스트

하지만 수정 전 prompt는 반복을 압축하지 말라는 방향으로 읽혔다. 따라서 `2분 뒤에 가고` 같은 구문이 수십 회 이상 생성될 수 있었다.

### 4. transcript extraction이 STT가 아니라 멀티모달 생성임

Gemini는 여기서 전용 STT 엔진처럼 deterministic하게 타임코드별 음성을 뽑는 것이 아니라, 영상 입력을 보고 JSON을 생성한다. 따라서 불명확한 음성이나 반복 구간에서 hallucinated repetition 또는 over-transcription이 생길 수 있다.

이 문제는 파일 크기와 직접 비례하지 않는다. 2.5MB, 7.9MB처럼 작은 영상에서도 발생할 수 있다.

### 5. timeout이 너무 일괄적임

현재 transcript timeout은 45초다. 13초 영상에서도 timeout이 발생했다. 이는 영상 길이보다 Gemini 쪽 멀티모달 처리 지연, 동시 요청 부하, 모델 상태의 영향을 받는다.

timeout 자체는 안전하게 처리되고 있지만, transcript 품질을 기대하는 API 관점에서는 성공률이 낮아질 수 있다.

### 6. 사후 normalizer가 반복/폭주를 제어하지 않음

`normalize_benchmark_transcript_payload`는 segments 정렬, text 필터링, dedupe 정도만 수행한다. 한 segment 안에서 반복된 문장이나 `full_spoken_transcript` 폭주는 감지하지 않는다.

따라서 모델이 반복 문장을 완성된 JSON으로 반환하더라도 그대로 프론트에 노출될 수 있다.

## 목표

1. 메인 benchmark 성공률은 유지한다.
2. transcript extraction 실패는 계속 non-blocking으로 둔다.
3. scene transcript는 "사용자가 읽을 수 있는 실제 발화/화면 텍스트"를 우선한다.
4. 반복 음성은 무한 복사하지 않고 의미 단위로 축약한다.
5. Gemini 5xx, timeout, MAX_TOKENS, malformed JSON을 서로 구분해 관측 가능하게 만든다.

## 제안 설계

### 1단계: Prompt와 schema를 폭주 방지형으로 변경

Prompt 규칙 추가:

- 같은 문장/구가 2회 이상 반복되면 최대 2회까지만 쓰고 `[반복]`으로 표시한다.
- 리듬성 반복, 효과음, 의미 없는 중얼거림은 SPEECH segment로 무한 생성하지 않는다.
- 불명확한 반복은 `confidence=PARTIAL`, `notes="반복 발화로 축약"`으로 처리한다.
- `full_spoken_transcript`는 segments 기반 reference 필드로 취급하고, API 표시 품질은 scene별 segment를 우선한다.
- 각 `segments[].text`는 같은 phrase를 3회 이상 반복하지 않도록 지시한다.
- 출력 token 상한을 낮춰서 해결하지 않는다. 정상적인 긴 나레이션을 자르지 않기 위해 prompt/normalizer에서 반복 폭주만 제어한다.
- 화면 텍스트도 동일 문구 반복은 1회만 둔다.

Schema에 추가할 수 있는 필드:

- `is_repeated`: boolean
- `repeat_count_estimate`: number 또는 null
- `compression_note`: string

단, 프론트 DTO를 바꾸지 않는 요구가 있었으므로 API 응답 DTO에는 영향 없이 내부 transcript payload에만 유지한다.

### 2단계: full_spoken_transcript 의존도 낮추기

현재 scene transcript 생성에는 실제로 `segments`가 핵심이다. `full_spoken_transcript`는 저장/디버그용으로만 두고, scene API는 `segments` 기반으로만 만든다.

정책:

- `full_spoken_transcript`가 비정상적으로 길거나 반복률이 높으면 무시하고 segments로 재구성한다.
- `full_spoken_transcript`는 최종 API 노출보다 raw/debug payload 성격으로 둔다.

### 3단계: 사후 반복 감지 normalizer 추가

Normalizer에서 아래 조건을 감지한다.

- 같은 4자 이상 phrase가 5회 이상 반복
- 같은 문장이 3회 이상 연속
- 전체 unique character ratio가 낮음

처리:

- 반복 segment는 `A A A A A` 대신 `A [반복]`으로 축약
- 동일 text segment는 시간 범위를 병합
- 폭주한 full transcript는 segments 기반으로 재생성
- 감지 결과를 `transcript_extraction.repetition_guard` trace에 기록

### 4단계: MAX_TOKENS 복구 전략

현재는 transcript JSON이 잘리면 실패 처리만 한다. 개선안:

- `finish_reason=MAX_TOKENS`이고 JSON 파싱 실패면 transcript는 버리되, 메인 benchmark의 기존 scene_transcript를 유지한다.
- 선택적으로 1회 repair prompt를 보낸다.
  - 입력: 잘린 응답 전문이 아니라 failure summary와 "짧게 다시 출력" 지시
  - max output: 3000
  - segment 수 제한: 20

초기에는 repair를 바로 켜지 않고, prompt/normalizer 방어 후에도 실패율이 높으면 추가한다.

### 5단계: timeout 정책 조정

현재 45초 timeout은 benchmark 전체를 막지 않으므로 안전하다. 다만 사용자가 scene transcript를 기대하는 경우 성공률이 부족할 수 있다.

제안:

- 기본 timeout은 60초로 상향
- 60초 초과 시 실패 처리 유지
- timeout 실패는 별도 metric으로 집계

출력 token 제한을 낮추는 방식은 사용하지 않는다. 반복 폭주가 시작되면 낮은 한도는 JSON을 더 빨리 자를 뿐이고, 정상적으로 긴 나레이션이 있는 영상도 실패시킬 수 있다. 따라서 output cap은 충분히 크게 유지하거나 모델 기본값에 맡기는 방향을 우선 검토한다.

### 6단계: 관측성 강화

추가 trace 필드:

- `transcript_status`: success, failed, timeout, max_tokens, repetition_guarded
- `finish_reason`
- `response_char_count`
- `candidate_token_count`
- `segment_count`
- `full_spoken_transcript_length`
- `max_repeated_phrase_count`
- `input_method`
- `video_duration_sec`

Grafana/Loki에서 볼 쿼리 축:

- `transcript_status=failed`
- `finish_reason=MAX_TOKENS`
- `transcript_status=timeout`
- `repetition_guarded=true`
- `benchmark completed but transcript failed`

## 구현/검증 현황

### Phase 1. 안전한 prompt 축소 - 완료

- `gemini_transcript_extraction_prompt.py`에 반복 축약/무한 복사 금지 규칙 추가
- `BENCHMARK_TRANSCRIPT_EXTRACTION_MAX_OUTPUT_TOKENS` 하향은 하지 않음
- 출력량을 token cap으로 강제하지 않고 prompt 규칙과 normalizer guard로 제어
- `.env.example` 갱신
- 테스트: prompt text invariant, 반복 축약 규칙 확인

### Phase 2. normalizer guard 추가 - 완료

- `transcript_extraction.py`에 반복 감지/축약 함수 추가
- 반복 phrase collapse 및 중복 segment 병합 추가
- full transcript는 segments 기반으로 재생성하는 정책 추가
- 테스트:
  - 같은 phrase 반복 폭주 입력 축약
  - duplicate segment time range merge
  - full transcript를 normalized segments 기반으로 재구성

### Phase 3. failure trace 세분화 - 완료

- transcript extraction 실패 기록에서 `MAX_TOKENS`를 별도 status로 기록
- `GeminiDirectAnalysisResponseError` 메시지 내 finish_reason 파싱 또는 exception에 metadata 부여
- timeout/failed/max_tokens를 구분해 observability event 전송

### Phase 4. 운영 검증 - 진행 중

- 인스타 10~20초 영상 3개
- 반복 밈 영상 1개
- 화면 텍스트 위주 영상 1개
- 말 없는 BGM 영상 1개

성공 기준:

- benchmark 전체 성공률 유지
- transcript 실패가 workflow 실패로 전파되지 않음
- 반복 문장 폭주 없음
- `scene-transcripts` API에서 읽을 수 있는 scene별 spoken/on-screen text 표시
- `MAX_TOKENS` 재발 없음 또는 trace로 명확히 분류

## 리스크

### 반복 축약으로 실제 반복 발화 손실

밈 영상에서 반복 자체가 핵심일 수 있다. 해결책은 반복을 완전히 제거하지 않고 `A [반복]` 형태로 보존하는 것이다.

### 반복 축약으로 긴 설명형 영상 일부 손실

숏폼은 90초 이하이지만 설명형 영상은 발화량이 많을 수 있다. output token 상한이나 강한 길이 제한으로 자르지 않고, 반복 phrase만 축약해야 한다.

### 프론트 표시와 raw transcript 불일치

front DTO는 `spokenTranscript` 중심이므로, raw full transcript보다 scene segments를 우선한다는 정책을 명확히 해야 한다.

### repair prompt 추가 시 비용/지연 증가

초기 단계에서는 repair를 보류한다. prompt/normalizer 방어 후에도 실패율이 높을 때만 도입한다.

## 권장 최종 정책

- 메인 benchmark 분석: 계속 우선 성공 처리
- transcript extraction: best-effort, non-blocking
- source input: 인스타/틱톡은 local inline 우선, signed URL fallback 금지 유지
- transcript output: "완전한 STT 원문"보다 "scene별로 읽을 수 있는 실제 발화/화면 텍스트" 우선
- 반복 발화: 원문 무한 복사 금지, 대표 문장 + 반복 표시

## 바로 진행할 작업

1. 운영 로그에서 `transcript_status=max_tokens`, `transcript_status=timeout`, `repetition_guarded=true` 재발 여부 확인
2. 반복 밈/나레이션/무음 BGM 샘플별 production smoke 결과 수집
3. scene-transcripts API 응답에서 `spokenTranscript`가 읽을 수 있는 수준으로 유지되는지 확인
4. 실패율이 계속 높으면 repair prompt 또는 transcript 전용 모델/전용 STT 분리 여부 재검토
5. 운영 관찰 통과 후 `docs/plans/completed`로 이동
