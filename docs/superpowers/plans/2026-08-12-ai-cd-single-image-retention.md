# AI CD single-image retention implementation plan

## Goal

After an immutable AI worker rollout and all existing final availability checks pass, retain exactly one locally tagged `bukae-ai-worker` image: the image ID used by the running `bukae-ai-worker` container. Remove other tagged local images from that repository with non-force Docker removal. A failed rollout or verification never invokes retention. ECR, containers, volumes, and build cache remain untouched.

## Source boundary

- Design: `docs/superpowers/specs/2026-08-12-ai-cd-single-image-retention-design.md`.
- Rollout helper: `scripts/ai-worker-deploy.sh:97-306`. It captures `old_image_id`, performs replacement, and handles rollback; do not add retention here because helper success precedes independent post-deploy verification.
- Final verification boundary: `.github/workflows/deploy-ai-worker.yml:501-585`. This SSM remote Bash payload proves exact `.Config.Image`, running/no-restart/no-OOM state, and both worker metrics before emitting `AI_READINESS=PASS`.
- Contract tests: `tests/test_ai_deployment_contract.py:105-142` already assert ordered remote phases and post-deploy boundaries.
- Operations documentation: `docs/operations/ai-worker-ci-cd.md`.

## Fixed marker contract

Use only these new marker values:

```text
REMOTE_PHASE=post_deploy_verify
REMOTE_GATE=image_retention
REMOTE_RESULT=PASS|BLOCKED
REMOTE_REASON=none|image_in_use|retention_mismatch
```

Add `image_retention` and its two blocked reasons to every `emit_remote_marker` allowlist and every `marker_pattern` in `.github/workflows/deploy-ai-worker.yml`. This keeps marker filtering strict and prevents raw Docker output, image IDs, repository names, tags, digests, or SSM payloads from reaching GitHub logs.

## TDD sequence

1. In `tests/test_ai_deployment_contract.py`, add `test_post_deploy_retains_only_current_tagged_worker_image` before changing the workflow. Make it require all of the following:
   - the retention code is inside the final **Verify AI worker availability through SSM** step and appears after its Config.Image, worker-container, and worker-metrics PASS checks plus `AI_READINESS=PASS`;
   - the current worker image ID comes from `docker inspect --format '{{.Image}}' bukae-ai-worker` and is rechecked after cleanup;
   - candidates come from unique local `docker image ls --no-trunc` image IDs whose repository canonicalizes to `AI_IMAGE_REPOSITORY` and ends in `bukae-ai-worker`;
   - cleanup uses only `docker image rm`, contains neither `--force` nor `docker image prune`/`docker system prune`, and contains no container or volume command;
   - failure uses only `image_in_use` or `retention_mismatch`; PASS is emitted only after one matching tagged image ID remains and equals the running image ID.
2. Run the focused test and confirm it fails because the retention block and marker values do not yet exist.

## Workflow implementation

Modify only `.github/workflows/deploy-ai-worker.yml`.

1. In the existing final Verify SSM remote script, keep the current exact Config.Image, container-state, and metrics checks unchanged. Their existing `exit 1` paths stay before retention.
2. Immediately after `printf 'AI_READINESS=PASS\n'`, add a retention function that:
   - normalizes Docker Hub aliases exactly as the rollout helper does (`docker.io/`, `registry-1.docker.io/`, and `library/` removal);
   - reads the running worker image ID with Docker inspect and verifies the existing Config.Image equals `${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}` again;
   - obtains unique local image IDs from `docker image ls --no-trunc --format '{{.ID}}\t{{.Repository}}'`, selects only entries whose canonical repository equals canonical `AI_IMAGE_REPOSITORY`, and skips the running ID;
   - invokes `docker image rm "$candidate_id"` with stdout/stderr redirected. Never pass `--force`.
3. If Docker refuses a candidate removal, emit `image_retention BLOCKED image_in_use` and exit nonzero. Do not stop, restart, create, remove, or roll back `bukae-ai-worker`; the new healthy worker remains running.
4. Re-enumerate the same repository after deletion. If exactly one unique ID does not remain, or it differs from the running worker ID, emit `image_retention BLOCKED retention_mismatch` and exit nonzero. Otherwise emit `image_retention PASS none`.
5. Extend all workflow marker allowlists and regex patterns with the fixed values above. Keep the current SSM polling, sanitized output extraction, and invalid-marker failure behavior unchanged.

## Documentation

Update `docs/operations/ai-worker-ci-cd.md` with:

- rollout/verification failure skips retention and preserves helper rollback behavior;
- successful final verification removes only noncurrent tagged local worker images;
- no ECR operation, container operation, volume operation, build-cache operation, or force deletion occurs;
- a Docker refusal from an image used by another container leaves the current healthy worker running but fails the retention gate.

## Verification

Run these commands from a clean worktree based on the latest `origin/main`:

```bash
./venv/bin/python -m unittest tests.test_ai_deployment_contract
./venv/bin/python -m unittest tests.test_production_artifacts
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python - <<'PY'
from pathlib import Path
import yaml
yaml.safe_load(Path('.github/workflows/deploy-ai-worker.yml').read_text())
print('workflow-yaml=PASS')
PY
git diff --check
git diff --name-only
```

Expected results: both test modules pass, documentation check passes, YAML parses, no whitespace errors, and the changed-file list is exactly:

```text
.github/workflows/deploy-ai-worker.yml
docs/operations/ai-worker-ci-cd.md
tests/test_ai_deployment_contract.py
```

## Commit and delivery

1. Review the allowlisted diff and commit the three implementation files in one commit after all verification passes.
2. Do not include this design/plan documentation commit in the implementation diff review.
3. Push, PR, merge, and automated CD need explicit follow-up approval.
4. In the one authorized CD, accept success only when existing rollout and availability markers pass followed by `REMOTE_PHASE=post_deploy_verify REMOTE_GATE=image_retention REMOTE_RESULT=PASS REMOTE_REASON=none`. On a retention failure, stop without retry and report the fixed marker; do not claim a retained rollback image exists.

## Self-review

- Spec coverage: success-only insertion, no-cleanup failure path, single current image, no local rollback retention, ECR/container/volume/cache exclusion, and retention-failure behavior are all specified.
- No placeholders or unresolved names remain.
- `image_retention`, `image_in_use`, and `retention_mismatch` are the only new marker names/reasons and are used consistently in workflow, tests, docs, and CD proof.
