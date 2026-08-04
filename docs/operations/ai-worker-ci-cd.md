# AI worker CI/CD operations

This document describes the AI-only deployment boundary. It does not authorize publishing, AWS/SSM execution, or production changes.

## Automatic path

A push to `main` runs CI, then publishes a `linux/amd64` Docker image to Docker Hub with an immutable commit-SHA tag and `latest`. The deploy job is gated by the protected repository/environment variable `AI_CD_ENABLED`.

When `AI_CD_ENABLED` is absent or not exactly `true`, CI and image publication may succeed but the deploy job is skipped and must not invoke SSM.

Before setting it to `true`, the operator must complete:

1. Docker Hub repository/token setup.
2. AWS OIDC/SSM setup and protected region/instance variables.
3. EC2 Docker, SSM agent, `curl`, and `flock` verification.
4. Shared host-lock proof with the Backend deployment path.
5. Root-owned mode-600 runtime env and idle-gate files.
6. Empty-Temporal/non-production startup, readiness, bounded SIGTERM, rollback, and t3.small capacity rehearsal.

After a failed rehearsal or rollback, set `AI_CD_ENABLED` back to false before another deployment.

## Runtime boundary

The container is `bukae-ai-worker`, uses `--network host`, and runs the immutable image with:

- non-root worker process
- read-only root filesystem
- task-local tmpfs
- CPU/memory/pids limits
- bounded Docker json-file logs
- stable Docker service/owner/slot/version labels

Only this container may be stopped, removed, or restored by the AI SSM script. API, Backend workers, Temporal, Grafana, Prometheus, Loki, and all monitoring volumes are outside the AI deployment boundary.

## Handover and rollback

The SSM script acquires `/var/lock/bukae-deploy.lock`, then requires a single-use operator approval file at `/etc/bukae-ai-worker/idle-approved-until`. The file is root-owned, mode 600, and contains non-expired `approved_until` and nonblank `approval_id`.

The deploy job checks out `${GITHUB_SHA}` before packaging the helper into the one multiline `AWS-RunShellScript` command. It captures the SSM `CommandId`, waits for `command-executed`, fetches only sanitized invocation fields, and fails unless the final status is `Success`.

After `docker pull`, the helper requires the pulled image RepoDigest to equal `${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}` before stopping any existing worker. This prevents a tag from selecting an unverified image.

For the first deployment, no existing `bukae-ai-worker` is a supported state. The helper starts the new image and, if readiness fails, removes it and writes a protected `FIRST_DEPLOY_NO_PREVIOUS_IMAGE` diagnostic; it does not invent a rollback image. For an existing worker, readiness failure restores the captured previous immutable image and environment under the same lock.

Readiness retains the full startup log in a protected temporary file for the duration of the check (not a moving 30-second window) and requires Temporal connectivity, `ProjectWorkflow` registration, `ReferenceIntelligenceAiWorker` registration, and both worker metrics.

The repository has no independent AI drain API or reliable drain metric. The prelaunch mechanism is operator-confirmed idle state followed by bounded `docker stop --time 60`; queued Temporal work remains in Temporal and interrupted activity behavior follows existing Temporal retry semantics. Duplicate-free interruption is not claimed.

If startup/readiness fails, the script restores the previous immutable image under the same lock. It writes only sanitized root-protected diagnostics containing image/state/label/approval metadata; it does not persist runtime env values or raw log payloads.

Loki/Grafana continuity is not claimed until existing Alloy collection of AI logs is separately proven. Monitoring is not restarted or reconfigured by this path.

## Protected names

GitHub secrets/variables are names only; values must be configured through protected administration:

- Secrets: `DOCKER_USERNAME`, `DOCKERHUB_TOKEN`, `AWS_ROLE_ARN`
- Variables: `AI_CD_ENABLED`, `AI_IMAGE_REPOSITORY`, `AWS_REGION`, `AI_EC2_INSTANCE_ID`
- Host files: `/etc/bukae-ai-worker/runtime.env`, `/etc/bukae-ai-worker/idle-approved-until`

Never commit `.env`, cookies, keys, logs, temp files, or runtime env values.
