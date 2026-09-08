# Workflow Lifecycle

## 현재 경계

- 일반분석/ideation은 전용 ReferenceIntelligenceAiWorker에서 실행한다.
- ProjectWorkflow는 reference-template 준비/입력/finalize와 generation을 유지한다.
- 옛 project benchmark→PT1→PT2→brief 승인/수정 실행은 제거됐다.

## 일반분석과 기획 생성

2. 레퍼런스 영상 분석
  - 원본 영상을 Gemini 단일 멀티모달 호출로 분석하고, 결과는 closed `reference_analysis.v3`로만 인정한다. 별도 OCR/STT/나레이션 호출이나 이전 result fallback은 수행하지 않는다.
  - 활성화된 Instagram/TikTok external-URI 경로는 Apify가 확인한 HTTPS 영상 URI를 Gemini `FileData`의 primary 입력으로 사용한다. Instagram actor는 `includeDownloadedVideo=false`와 `videoUrl`만 사용하고, TikTok actor는 `shouldDownloadVideos=true`로 실행한 뒤 `videoMeta.downloadAddr`, 없으면 `mediaUrls[0]`을 사용한다.
  - URI 입력의 Gemini generation 실패가 retryable일 때만 원본을 한 번 새로 준비해 URI 호출을 한 번 더 한다. 두 URI 호출 모두 실패하면 bounded streaming download 뒤 직렬화된 Gemini Files upload를 한 번 수행하고, 그 결과도 같은 parser와 canonical validator로 처리한다. YouTube/local 입력, acquisition, parse, canonical validation, prompt/schema 오류는 이 URI refresh/fallback 전환 대상이 아니다.
  - TikTok `downloadAddr`가 검증된 Apify KVS record를 가리킨 경우 각 direct URI attempt 종료 `finally`에서 best-effort 삭제한다. fallback upload는 local file을 upload 직후 제거하고 Gemini File도 `finally`에서 삭제한다. URI, KVS handle, Apify token은 로그나 결과 계약에 남기지 않는다.
  - 분석 구조가 깨지면 구조 검증 실패로 명시적 실패시키고, 의미 품질은 LLM 계약으로 다룬다.
  - parsed V3 canonical validation 실패만 닫힌 field-family replacement로 최대 세 번 보정할 수 있다. 각 보정은 전체 결과를 다시 생성하지 않고 해당 family만 병합한 뒤 전체 canonical validation을 다시 실행한다. parse/provider/source/infrastructure failure와 malformed persistence shape는 보정하지 않고 fail closed 한다.
  - V3는 scene-first result로 unified chronological transcript와 semantic stages를 반환한다. 장면은 전체 duration을 gap/overlap 없이 덮고, 각 stage는 장면 소유권을 정확히 한 번씩 선언하며 `integratedInterpretation`과 범위가 연결된 `videoEvidence`를 반환한다. source path는 persist/public 계약에 노출하지 않는다.
  - 기존 project Benchmark transcript 실행은 제거했다. 일반분석 canonical transcript 처리와 과거 결과 읽기는 유지한다.
  - 일반분석은 계속 활성화되지만 구버전 Common 생성 activity는 retired 상태로 더 이상 예약·실행하지 않는다. 과거 Common 결과의 read-only 해석 경로는 보존한다.
  - 두 완료 `videoSummary`를 사용하는 신규 reference ideation은 별도 `analyzeReferenceIdeation` activity에서 실행한다.
  - scene timeline은 Gemini가 정한 의미 경계를 AI finalizer가 연속 구간으로 닫는다. 전체 coverage/order/gap/overlap/finite와 구조화 필드 정합성은 fatal이며, 품질 신호는 성공 fallback으로 복구하지 않는다.

## Template 및 generation

1. 저장된 분석을 reference-template preparation으로 변환한다.
2. template용 intake/slot values를 처리한다. 이 경로는 기존 planner/readiness/state/surface를 재사용한다.
3. generationRequestId로 특정 요청을 식별하고 기존 guide/script/variant/QA를 생성한다.
4. template의 scene ID, 경계, 전체 길이는 유지하며 16개/60초로 절단하지 않는다.
5. 결과/실패 persistence acknowledgement 및 request/attempt fencing을 유지한다.

## 폐기 경계와 운영

non-template 질문 요청과 project benchmark/brief 실행은 AI activity를 시작하지 않는다. 옛 result의 슬롯/brief/분석 데이터를 읽는 것과 새 legacy 실행은 별개다.

기존 Temporal history의 replay 호환은 검증하지 않았다. 영향받는 실행과 외부 producer를 확인한 뒤 배포해야 한다. 기존 DB 행이나 result schema를 삭제하지 않는다.
