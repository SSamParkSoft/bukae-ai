# Workflow Lifecycle

## 현재 경계

- 일반분석/ideation은 전용 ReferenceIntelligenceAiWorker에서 실행한다.
- `ProjectWorkflow`와 reference-template/planning/generation 실행은 제거했다.
- 옛 project benchmark→PT1→PT2→brief 승인/수정 실행은 제거됐다.

## 일반분석과 기획 생성

2. 레퍼런스 영상 분석
  - 원본 영상을 Gemini 단일 멀티모달 호출로 분석하고, 결과는 closed `reference_analysis.v3`로만 인정한다. 별도 OCR/STT/나레이션 호출이나 이전 result fallback은 수행하지 않는다.
  - 활성화된 Instagram/TikTok external-URI 경로는 Apify가 확인한 HTTPS 영상 URI를 Gemini `FileData`의 primary 입력으로 사용한다. Instagram은 `includeDownloadedVideo=false`, `videoUrl`/`videoDuration`을 유지한다. TikTok은 `apidojo/tiktok-scraper-api`에 `startUrls`/`maxItems`로 요청하고 `video.url`/`video.duration`을 사용한다.
  - 첫 URI primary generation의 HTTP 500 또는 명시적인 file/video URI 접근 실패만 same-URI bounded GET → Files upload → ACTIVE 대기 → 한 번 재분석으로 전환한다. Apify refresh나 두 번째 URI 호출은 없다. YouTube/local 입력, acquisition/parse/validation, 일반 auth/payment/quota/schema/model 오류는 전환 대상이 아니다.
  - CDN non-200/timeout/빈 본문/non-MP4/파일 크기 초과는 업로드 전에 중단한다. 최초 Apify duration은 정규화 후 두 분석 경로에 동일하게 전달하며 ffprobe로 바꾸지 않는다. Files는 업로드 후 최대 180초 ACTIVE 준비를 기다린다.
  - 새 TikTok actor는 KVS handle을 반환하지 않는다. 기존 handle이 있는 prepared source는 전체 처리가 끝난 뒤 best-effort cleanup한다. 임시 로컬/Google File은 오류 경로에서도 정리하고, URI/KVS handle/Apify token은 로그나 결과 계약에 남기지 않는다.
  - 분석 구조가 깨지면 구조 검증 실패로 명시적 실패시키고, 의미 품질은 LLM 계약으로 다룬다.
  - parsed V3 canonical validation 실패만 닫힌 field-family replacement로 최대 세 번 보정할 수 있다. 각 보정은 전체 결과를 다시 생성하지 않고 해당 family만 병합한 뒤 전체 canonical validation을 다시 실행한다. parse/provider/source/infrastructure failure와 malformed persistence shape는 보정하지 않고 fail closed 한다.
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
