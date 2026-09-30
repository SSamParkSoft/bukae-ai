# Docs Index

2026-09-08: 현재 실행 경계는 `architecture/temporal-workflow-spec.md`와 `generated/workflow-signals.md`가 기준이다. 아래 링크 중 폐기 표시가 있는 PT1/PT2·project benchmark·brief 문서는 역사 참고용이며 현재 구현 지시가 아니다.

2026-09-30: 활성 실행은 일반분석/reference ideation만 남는다. `ProjectWorkflow`와 template/planning/generation 실행은 폐기했다. 기존 job 실패 허용, replay/대기 호환 요구 없음, 과거 데이터 보존.

## Architecture

- `architecture/system-overview.md`
- `architecture/ai-backend-contracts.md`
- `architecture/workflow-lifecycle.md`
- `architecture/temporal-workflow-spec.md`
- `architecture/runtime-orchestration-decisions.md`
- `architecture/platform-structure.md`
- `architecture/project-service-onboarding.md`
- `architecture/project-database-schema.md`
- `architecture/planning-agent-schema.md`
- `architecture/agent-test-runtime.md`
- `architecture/benchmark-analysis-runtime.md`

## Operations

- `operations/gpu-server-deployment.md`
- `operations/gpu-reference-planning-smoke.md`
- `operations/open-items.md`

## Harness

- `harness/runtime-contract.md`
- `harness/fixture-strategy.md`
- `harness/scenario-matrix.md`
- `harness/observability-spec.md`
- `harness/edit-revision-loop.md`

## Product

- `product/glossary.md`
- `product/fixed-input-schema.md`
- `product/slot-interview-spec.md`
- `product/category-question-matrix.md`
- `product/planning-exit-criteria.md`
- `product/planning-flow.md`
- `product/planning-pt2-api.md`
- `product/planning-pt1-question-inventory.md`
- `product/generation-flow.md`
- `product/failure-surfaces.md`

## Quality

- `quality/quality-score.md`
- `quality/prompt-engineering-guidelines.md`
- `quality/prompt-registry.md`
- `quality/planning-eval-rubric.md`
- `quality/generation-eval-rubric.md`
- `quality/review-checklists.md`

## Generated

- `generated/api-shapes.md`
- `generated/workflow-signals.md`
- `generated/runtime-scenarios.yaml`

## References

- `references/harness-engineering.md`
