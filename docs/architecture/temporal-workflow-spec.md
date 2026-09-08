# BUKAE ProjectWorkflow 명세

신규 ProjectWorkflow는 `PROJECT_CREATED`에서 시작하지만, 폐기된 benchmark 신호를 대신할 신규 진입 흐름은 이번 정리에서 추가하지 않는다. 아래 template/generation 경로는 해당 단계까지 진행된 workflow의 호환 경로다. 신규 생성 연결은 실제 backend producer와 시작 단계 계약을 별도로 확정해야 한다.

기준: 2026-09-08 로컬 소스. 배포 상태나 과거 history replay 호환을 뜻하지 않는다.

## 책임과 큐

Spring API가 start/signal을 보내고, Python worker가 AI 실행을 수행한다. Spring persistence worker가 fetch/persist와 DB projection을 소유한다.

- workflow: `ProjectWorkflow`, ID `project-{project_id}`
- lifecycle queue: `project-lifecycle`
- persistence queue: `project-persistence`
- 일반분석/ideation queue: `reference-intelligence-analysis`

일반분석과 ideation은 별도 activity 경계다. ProjectWorkflow의 옛 benchmark 경로를 통해 실행하지 않는다. 현재 reference 활동/계약은 [workflow-signals.md](../generated/workflow-signals.md)를 따른다.

## Start

```json
{"projectId":"uuid","userId":"uuid","title":"string","memo":null}
```

## 유지 Signal

### submitIntake

```json
{"projectId":"uuid","intakeSubmissionId":"uuid","category":"PRODUCT_PROMOTION","normalizedPayload":{}}
```

template 호환 입력만 실행한다. 실제 template mode는 fetchPlanningContext의 구조화 컨텍스트로 확인한다. non-template 입력으로 PT1 질문을 시작하지 않는다.

### submitPlanningMessage

```json
{"projectId":"uuid","planningSessionId":"uuid","attemptId":"uuid","messageType":"reference_template_slot_values","message":"","payload":{}}
```

reference-template slot-values/finalize 경로를 유지한다. template finalize는 기존 build_planning_result_async, planner, readiness, state/surface를 재사용한다. non-template free_text/slot_answer 및 PT2 질문 실행은 제거했다. 과거 결과의 슬롯 데이터 읽기는 신규 질문 실행과 별개다.

### requestReferenceTemplatePreparation

```json
{"projectId":"uuid","preparationId":"uuid","benchmarkAnalysisId":"uuid","scriptSourceChoice":"narration"}
```

저장된 분석으로 template를 준비한다. benchmarkAnalysisId가 있다고 새 benchmark 분석을 실행하지 않는다.

### requestGeneration

```json
{
  "projectId":"uuid",
  "generationRequestId":"uuid",
  "briefVersionId":"uuid",
  "generationMode":"single",
  "variantCount":1,
  "selectedCreationMode":"reference_template",
  "referenceTemplatePreparationId":"uuid",
  "referenceTemplate":{"displayFramework":{},"slots":[],"sourceMappings":[],"generationContext":{}},
  "referenceTemplateSlotValues":{}
}
```

generic generation mode 및 결과 shape는 그대로 유지한다. template 필드는 optional이며 generationContext에 원문 analysisRawPayload를 넣지 않는다.

## 폐기 Signal

submitBenchmark, approveBrief, requestBriefRevision은 실행 경로가 아니다. 늦은 호출은 rejection-only 경계에서 기록하며 AI/persistence activity를 실행하지 않는다. unknown signal 정책도 fail closed다.

## Activity

AI worker는 template용 handle_intake_submission/handle_planning_message, handle_generation_request, handle_reference_template_preparation을 유지한다. handle_benchmark_submission/handle_brief_approval/handle_brief_revision_request 실행은 제거했다.

Spring persistence 활동은 fetchPlanningContext/persistPlanningResult, fetchGenerationContext/persistGenerationResult, fetchReferenceTemplatePreparationContext/persistReferenceTemplatePreparationResult, recordProjectFailure를 유지한다. planning attemptId 및 generationRequestId/preparationId fencing을 보존한다.

## 실패와 운영 전환

공용 timeout/cancellation/retry와 persistence acknowledgement 검증을 유지한다. readiness 및 PlanningPersistenceResultError는 template finalize가 사용하므로 PT1 질문 예외와 함께 제거하지 않는다.

이 변경은 기존 benchmark/planning history의 replay migration을 구현하지 않는다. 배포 전에 해당 history와 외부 producer의 정리 상태를 확인해야 한다. Backend 데이터/과거 result 읽기는 삭제하지 않는다.
