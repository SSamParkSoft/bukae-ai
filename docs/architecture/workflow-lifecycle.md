# Workflow Lifecycle

2026-11-12: individual engine/activity and ideation final validation enforce the existing Korean narrative validator. The existing three repair rounds and three empty-response attempts remain bounded; exhausted validation raises a typed failure rather than warning-success. No new semantic heuristics, retries, fallback result or activity sequence is added. Internal Temporal retry flags remain false for terminal generation failures, independently of Backend public manual re-execution eligibility.

2026-10-15: new Backend histories use `reference-source-text-v1` to request `includeSourceText=true`. AI returns optional original `sourceText` beside the unchanged prepared-source artifact; Backend fills only an empty display title and forwards original text through analysis `source`. User rename shares the title row lock. Existing histories and missing text preserve earlier behavior. Source ownership, cleanup and result schemas do not change.

## 현재 경계

- 일반분석/ideation은 전용 ReferenceIntelligenceAiWorker에서 실행한다.
- `ProjectWorkflow`와 reference-template/planning/generation 실행은 제거했다.
- 옛 project benchmark→PT1→PT2→brief 승인/수정 실행은 제거됐다.

## 일반분석과 기획 생성

2. 레퍼런스 영상 분석
  - 원본 영상을 Gemini 단일 멀티모달 호출로 분석하고, 결과는 closed `reference_analysis.v3`로만 인정한다. 별도 OCR/STT/나레이션 호출이나 이전 result fallback은 수행하지 않는다.
  - 활성화된 Instagram/TikTok external-URI 경로는 Apify가 확인한 HTTPS 영상 URI의 크기를 먼저 확인하고 Direct 또는 Files API 입력을 선택한다. Instagram은 `APIFY_TOKEN`, `includeDownloadedVideo=false`, `videoUrl`/`videoDuration`을 유지한다. TikTok은 전용 `APIFY_TIKTOK_TOKEN`으로 `clockworks/tiktok-scraper`에 `postURLs`/`shouldDownloadVideos=true`를 요청하고 `videoMeta.duration`과 public KVS `videoMeta.downloadAddr` 또는 `mediaUrls[0]`를 사용한다.
  - 새 Backend workflow는 version marker `reference-prepared-source-v1`로 metadata에 `includePreparedSource=true`를 전달한다. AI는 `reference-prepared-source.v1` artifact를 metadata의 `preparedSource`로 반환하고 본분석에서 재사용한다. 정상 social 요청의 Apify run은 한 번이며 authorization/persist/public 결과에는 artifact를 포함하지 않는다. 기존 marker 없는 history와 flag 없는 metadata 요청은 기존 duration-only 경로를 유지한다.
  - Range GET 헤더로 전체 크기를 확인해 15,000,000바이트 이하는 Direct, 초과 또는 정상 응답에서 크기를 확인할 수 없으면 same-URI bounded GET → Files upload → ACTIVE 대기 후 최초 분석을 수행한다. 두 경로 모두 applicationAttempt=1이며 오류 문구나 HTTP 500에 따른 경로 전환은 없다. 크기 조회의 접근 오류·타임아웃은 기존 소스 실패로 종료한다. Apify refresh, YouTube/local 입력 변경, workflow activity 이름·입출력 스키마 변경은 없다. 기존 빈 응답 재시도와 결과 보정은 선택한 입력 경로 안에서 유지한다.
  - CDN non-200/timeout/빈 본문/non-MP4/파일 크기 초과는 업로드 전에 중단한다. 최초 Apify duration은 정규화 후 두 분석 경로에 동일하게 전달하며 ffprobe로 바꾸지 않는다. Files는 업로드 후 최대 180초 ACTIVE 준비를 기다린다.
  - Files API용 영상은 전용 디스크의 고정 전송 자리10개를 사용한다. 다운로드 전에 잠금을 확보하고 업로드·로컬 삭제 확인 후 반환하며 ACTIVE/분석은 자리 밖에서 수행한다. 대기120초 초과·공간 부족·쓰기 실패는 기존 실패 계약으로 종료하고 RAM/Direct로 전환하지 않는다. 시작 시·60초 간격 청소는 잠금이 없는 자리만 정리한다. 취소된 coroutine도 실행 중인 동기 전송의 파일 소유권을 조기에 해제하지 않는다. 일반 TEMP_DIR 및 레거시 local-inline 경로는 유지한다.
  - 재사용 TikTok KVS는 본분석에서 조기에 삭제하지 않는다. Workflow `finally`의 `cleanupReferencePreparedSource`가 성공·실패·취소 뒤 전용 TikTok 키로 best-effort DELETE한다. metadata가 반환되기 전에 취소되면 AI는 진행 중 소스 준비를 기다린 뒤 정리한다. 기존 단독 분석은 engine `finally` cleanup을 유지한다. 임시 로컬/Google File은 오류 경로에서도 정리하고, URI/KVS handle/Apify token은 로그나 public 결과 계약에 남기지 않는다. Artifact URI·handle은 내부 Temporal activity history에만 전달하며 토큰은 전달하지 않는다.
  - 분석 구조가 깨지면 구조 검증 실패로 명시적 실패시키고, 의미 품질은 LLM 계약으로 다룬다.
  - parsed V3 canonical validation 실패만 최대 세 번 보정할 수 있다. 발화 시간 오류는 전체 발화 맥락을 제공하되 서버가 지정한 오류 발화와 앞뒤 한 개의 시간만 patch한다. 대사·ID·개수·순서와 범위 밖 값은 유지하며 전체 발화 replacement로 우회하지 않는다. 다른 family는 기존 닫힌 replacement를 유지한다. 각 보정 후 전체 canonical validation을 다시 실행한다. parse/provider/source/infrastructure failure와 malformed persistence shape는 보정하지 않고 fail closed 한다.
  - V3는 scene-first result로 unified chronological transcript와 semantic stages를 반환한다. 장면은 전체 duration을 gap/overlap 없이 덮고, 각 stage는 장면 소유권을 정확히 한 번씩 선언하며 `integratedInterpretation`과 범위가 연결된 `videoEvidence`를 반환한다. source path는 persist/public 계약에 노출하지 않는다.
  - 기존 project Benchmark transcript 실행은 제거했다. 일반분석 canonical transcript 처리와 과거 결과 읽기는 유지한다.
  - 일반분석은 계속 활성화되지만 구버전 Common 생성 activity는 retired 상태로 더 이상 예약·실행하지 않는다. 과거 Common 결과의 read-only 해석 경로는 보존한다.
  - 두 완료 `videoSummary`를 사용하는 신규 reference ideation은 별도 `analyzeReferenceIdeation` activity에서 실행한다.
  - scene timeline은 Gemini가 정한 의미 경계를 AI finalizer가 연속 구간으로 닫는다. 전체 coverage/order/gap/overlap/finite와 구조화 필드 정합성은 fatal이며, 품질 신호는 성공 fallback으로 복구하지 않는다.

## 폐기 경계와 운영

`ProjectWorkflow`, template/planning/generation 활동, runtime entrypoint와 옛 cleanup 활동을 제거했다. 일반분석 engine `finally` cleanup과 namespace-only reaper를 유지한다.

기존 project job 실패를 허용한다. 실행 완료 대기/replay 호환은 요구하지 않는다. 과거 DB/result와 Common 읽기 변환, 현재 공유 SDK는 보존한다. 미사용 planning/generation leaf·프롬프트·설정·전용 테스트와 project serializer/ack helper는 제거했다.

## Reference thumbnail 폐기

신규 thumbnail 전용 다운로드/프레임 추출/upload를 실행하지 않는다. AI completion의 privateThumbnail schemaVersion과 null thumbnailStorageKey는 유지한다. 기존 storage object/DB 행, source 입력·capture 데이터와 engine-finally/reaper cleanup은 보존한다.
