# Workflow Lifecycle

## 사용자 경험 단계

1. URL 입력 및 멀티모달 분석
2. 고정 입력 수집
3. 대화형 기획 보조
4. 조건부 꼬리질문
5. 기획안 생성
6. 산출물 생성 및 검수

## 내부 workflow 해석

1. 프로젝트 생성
  - backend가 workflow를 시작한다.
2. 레퍼런스 영상 분석
  - 원본 영상을 Gemini 단일 멀티모달 호출로 분석하고, 결과는 closed `reference_analysis.v3`로만 인정한다. 별도 OCR/STT/나레이션 호출이나 이전 result fallback은 수행하지 않는다.
  - 활성화된 Instagram/TikTok external-URI 경로는 Apify가 확인한 HTTPS 영상 URI를 Gemini `FileData`의 primary 입력으로 사용한다. Instagram actor는 `includeDownloadedVideo=false`와 `videoUrl`만 사용하고, TikTok actor는 `shouldDownloadVideos=true`로 실행한 뒤 `videoMeta.downloadAddr`, 없으면 `mediaUrls[0]`을 사용한다.
  - URI 입력의 Gemini generation 실패가 retryable일 때만 원본을 한 번 새로 준비해 URI 호출을 한 번 더 한다. 두 URI 호출 모두 실패하면 bounded streaming download 뒤 직렬화된 Gemini Files upload를 한 번 수행하고, 그 결과도 같은 parser와 canonical validator로 처리한다. YouTube/local 입력, acquisition, parse, canonical validation, prompt/schema 오류는 이 URI refresh/fallback 전환 대상이 아니다.
  - TikTok `downloadAddr`가 검증된 Apify KVS record를 가리킨 경우 각 direct URI attempt 종료 `finally`에서 best-effort 삭제한다. fallback upload는 local file을 upload 직후 제거하고 Gemini File도 `finally`에서 삭제한다. URI, KVS handle, Apify token은 로그나 결과 계약에 남기지 않는다.
  - 분석 구조가 깨지면 구조 검증 실패로 명시적 실패시키고, 의미 품질은 LLM 계약으로 다룬다.
  - parsed V3 canonical validation 실패만 닫힌 field-family replacement로 최대 세 번 보정할 수 있다. 각 보정은 전체 결과를 다시 생성하지 않고 해당 family만 병합한 뒤 전체 canonical validation을 다시 실행한다. parse/provider/source/infrastructure failure와 malformed persistence shape는 보정하지 않고 fail closed 한다.
  - V3는 scene-first result로 unified chronological transcript와 semantic stages를 반환한다. 장면은 전체 duration을 gap/overlap 없이 덮고, 각 stage는 장면 소유권을 정확히 한 번씩 선언하며 `integratedInterpretation`과 범위가 연결된 `videoEvidence`를 반환한다. source path는 persist/public 계약에 노출하지 않는다.
  - 기존 Benchmark transcript pipeline은 레거시 호환 경계로만 유지되고 V2 reference 경로에서 호출되지 않는다.
  - 일반분석은 계속 활성화되지만 구버전 Common 생성 activity는 retired 상태로 더 이상 예약·실행하지 않는다. 과거 Common 결과의 read-only 해석 경로는 보존한다.
  - 두 완료 `videoSummary`를 사용하는 신규 reference ideation은 별도 `analyzeReferenceIdeation` activity에서 실행한다.
  - scene timeline은 Gemini가 정한 의미 경계를 AI finalizer가 연속 구간으로 닫는다. 전체 coverage/order/gap/overlap/finite와 구조화 필드 정합성은 fatal이며, 품질 신호는 성공 fallback으로 복구하지 않는다.
3. 초기 제약조건 반영
  - 카테고리, 길이, 촬영 제약, 플랫폼을 저장한다.
4. pt.1 fast 질문 생성
  - category registry에서 선택된 필수 슬롯과 현재 빈 슬롯을 계산한다.
  - LLM 1회로 질문 카드를 만들고, 정상 JSON에서 target slot만 누락된 경우 canonical recovery question으로 surface를 복구한다.
  - heavy planning engine은 실행하지 않는다.
5. pt.1 답변 수집
  - `slot_answer`는 슬롯 저장 / 경량 병합으로 처리한다.
  - 답변마다 blueprint / critic / repair pipeline을 실행하지 않는다.
6. pt.2 detail interview
  - `planning_workspace_entered`는 pt.2 화면 진입 기록이며 heavy planning trigger가 아니다.
  - MVP에서는 backend가 기존 pt.1 질문 surface를 비우고 `ready_to_finalize=true` projection으로 정리한다.
  - 디테일 부족분 질문은 추후 별도 lightweight executor로 분리한다.
7. 기획안 버전 생성
  - pt.1 또는 pt.2 정보가 충분해진 시점에 heavy planning을 1회 실행한다.
  - 이 결과를 brief draft와 planning artifacts로 저장한다.
  - `PRODUCT_PROMOTION` finalize는 MVP 기본 경로에서 fast standard planner로 수렴한다.
  - full multi-stage planning chain은 `PLANNING_LLM_HEAVY_CHAIN_ENABLED=true`일 때만 실행한다.
  - finalize 단계에서는 기본적으로 slot readiness evaluator를 다시 호출하지 않는다.
8. 산출물 생성
  - 확정된 기획안을 기반으로 Scene별 산출물을 생성한다.
  - 레퍼런스 템플릿의 Step3/Step4는 canonical scene의 전체 목록, ID, 원본 시간 범위와 영상 전체 길이를 그대로 보존하며 16개 또는 60초로 절단하지 않는다.
  - 레퍼런스 캡처는 재분할한 고정 구간이 아니라 각 canonical scene의 실제 시간 범위와 길이를 기준으로 위치와 개수를 계산한다.
9. 산출물 피드백 기반 재기획
  - generation feedback이 들어오면 planning revision으로 되돌아간다.

## 주의점

- workflow history는 UI가 직접 읽지 않는다.
- 사용자는 backend projection/API를 통해 상태를 본다.
- 질문 종료 기준은 시간이나 턴 수가 아니라 슬롯 충분도다.
- signal failure는 persistence payload와 frontend failure surface까지 연결돼야 한다.
- benchmark signal failure는 정확한 `benchmarkSubmissionId`를 failure payload root와 nested payload에 보존한다.
  Backend acknowledgement가 terminal `FAILED`와 credit settlement를 확인하기 전에는 workflow가 `failure_persisted`로 간주하지 않는다.
