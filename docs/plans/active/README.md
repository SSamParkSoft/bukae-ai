# Active Plans

진행 중인 작업 계획을 이 디렉터리에 둔다.

## Current Active Inventory

- `2026-05-21-instagram-apify-source-provider-plan.md`: implemented and deployed to the GPU worker. Production logs confirm Apify source resolution for Instagram. Remaining work: rotate the exposed Apify token, keep observing production smoke, and move to completed after the operational signoff window.
- `2026-05-21-benchmark-transcript-extraction-hardening-plan.md`: implemented, deployed to the GPU worker, and worker restarted. Remaining work: observe production transcript extraction for repetition, timeout, and MAX_TOKENS recurrence before moving to completed.
- `2026-05-12-runtime-hardening-backlog.md`: older consolidated category/PT1 backlog. Keep only category-wide runtime smoke and PT1 structural cleanup items here; newer shared reliability work is tracked in the backend `2026-05-20-user-flow-reliability-remediation-plan.md`.

Completed reference-driven product promotion, Gemini direct, planning heavy-chain, planning temporal-boundary cleanup, category readiness quality hardening, generation duration contract, and generation Korean output contract plans were moved to `docs/plans/completed`.
Older active plans that are not complete but are no longer the source of truth were moved to `docs/plans/superseded`.

## Active Plan Hygiene

- Keep this directory limited to work that still needs implementation, deployment, or production verification.
- When a plan is implemented and production-verified, move it to `docs/plans/completed`.
- If a plan remains active after implementation, its remaining work must be operationally concrete: deploy, smoke, observe, recover, or dashboard work.
