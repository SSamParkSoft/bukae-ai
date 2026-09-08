# Open Items

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

기존 active plan과 tech-debt에서 구현 완료 또는 역사 설명을 제외하고, 아직 운영 확인이 필요한 항목만 관리한다.

## Security / source provider

- 수동 smoke 중 노출된 Apify token을 회전하고, secret이 로그·문서·런타임 설정에 남지 않았는지 확인한다.
- Instagram Apify 운영 smoke를 관찰해 provider auth/billing/invalid-response failure가 검색 가능한지, 기존 cookie 인증 오류가 재발하지 않는지 확인한다.

## Production / runtime verification

- GPU worker에서 PT1 missing-slot repair를 배포 검증하고 `INFORMATION` intake가 `WAITING_FOR_USER` 또는 명시적 `planning_pt1_failed`로 종료되는지 확인한다.
- 8개 canonical category 각각에 대해 PT1 → PT2 detail/revise → finalize → generation 전체 runtime smoke를 완료한다.
- transcript extraction의 `MAX_TOKENS`, timeout, repetition guard 재발 여부와 `scene-transcripts`의 spoken/on-screen text 품질을 운영 로그와 API 결과로 관찰한다.

## Runtime / observability debt

- benchmark progress의 임시 HTTP DB sink/API tunnel 의존을 Temporal 경로로 일원화할지 별도 설계·검증한다.
- 실 benchmark 로그와 fixture QA의 차이를 줄이고, planning/generation 평가 하네스 및 `agent-test`와 운영 품질 기준의 연결을 보강한다.
- PT1 readiness의 category-neutral runtime naming 정리는 현재 배포를 막지 않으므로 동작 안정화 후 별도 검토한다.
