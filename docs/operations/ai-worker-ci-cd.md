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
5. Root-owned mode-600 runtime env file.
6. Empty-Temporal/non-production startup, readiness, bounded SIGTERM, rollback, and t3.small capacity rehearsal.

Setting `AI_CD_ENABLED=true` does not itself invoke SSM. Each subsequent
genuine push to `main` follows the automatic path. After a failed deployment
or rollback, set `AI_CD_ENABLED` back to false before another deployment.

## Runtime boundary

The container is `bukae-ai-worker`. In the production stack it joins the
private `bukae-temporal-net` network and the separate `bukae-ai-egress`
network; its functional Temporal target is Docker DNS `temporal:7233`.
The host-only `127.0.0.1:7233` publish belongs to the Temporal container for
the existing Backend contract and is not an AI functional dependency. The
worker deploy helper overrides the root runtime env's Temporal values after
loading it, so its container always receives `TEMPORAL_TARGET_HOST=temporal:7233`
without rewriting the root-owned runtime env. The worker runs the immutable image with:

- non-root worker process
- read-only root filesystem
- task-local tmpfs
- CPU/memory/pids limits
- bounded Docker json-file logs
- stable Docker service/owner/slot/version labels

The worker container uses the `unless-stopped` reboot policy in Compose and in
the deploy/rollback helper. Inside the process, Temporal connection and worker
loss are retried with 5/10/20/40/60-second backoff capped at 60 seconds. A
30-second stable run resets the backoff. Cancellation is terminal for the
supervisor and clears the connection metric; reconnect logs contain only the
exception type and retry state, never endpoint or exception text.

Only this container may be stopped, removed, or restored by the AI SSM script. API, Backend workers, Temporal, Grafana, Prometheus, Loki, and all monitoring volumes are outside the AI deployment boundary.

### TikTok cookie file (host-controlled, optional)

`TIKTOK_COOKIES_FILE` is optional. When it is configured, its only supported
production value is:

```text
TIKTOK_COOKIES_FILE=/run/secrets/bukae/tiktok_cookies.txt
```

The worker image runs as UID/GID `10001`, so a literal `root:root 0600` bind
mount would be unreadable. The host secret is instead root-admin controlled:

```text
/etc/bukae-ai-worker/secrets                 root:10001 0750
/etc/bukae-ai-worker/secrets/tiktok_cookies.txt root:10001 0640
```

The deploy helper checks that exact metadata and a nonempty file before it
stops an existing worker. It bind-mounts the file read-only at the container
path above, verifies the mount is read-only, and verifies readability as the
container's configured user during readiness. Any missing, duplicate, wrong
path, wrong metadata, or unreadable cookie gate fails closed before replacement.

Provision the file only through an interactive Session Manager session after
confirming the account's session-logging policy. Use a non-echo stdin write
(`stty -echo`) for the cookie body, then restore echo and print metadata-only
validation. Never put the cookie in GitHub, a GitHub Actions input, CloudShell,
AWS Run Command parameters/output, an image layer, or a product S3 object.
Clear the local clipboard immediately and remove only the decrypted temporary
copy after the EC2 metadata check; retain the encrypted archive.

## Handover and rollback

The SSM script acquires `/var/lock/bukae-deploy.lock` before it changes the
worker. It does not require a per-deployment host approval file; the protected
repository variable `AI_CD_ENABLED` is the automatic-deployment control.

The deploy job checks out `${GITHUB_SHA}` and runs three ordered SSM phases:
`Stage artifacts and reconcile Temporal through SSM`, `Deploy immutable AI
worker through SSM`, and `Verify AI worker availability through SSM`. The first
phase installs the checked artifacts and may reconcile only Temporal; a failed
Temporal phase prevents the AI phase from running. The second phase invokes the
immutable AI helper, including its existing readiness and rollback behavior.
The third phase is read-only and proves the deployed digest, worker metrics, and
worker registration signal. It does not claim Backend dispatch, persistence,
Temporal activity history, or analysis lifecycle.

Each remote phase emits only the fixed-shape marker
`REMOTE_PHASE=<phase> REMOTE_GATE=<gate> REMOTE_RESULT=<result>
REMOTE_REASON=<reason>`. Phase, gate, result, and reason values are
allowlisted. The runner fetches SSM `StandardOutputContent` and
`StandardErrorContent`, prints only validated marker lines, suppresses all raw
output and secrets, and reports sanitized status/response/elapsed fields. The
first blocked marker is the authoritative failing gate.

The helper makes one immutable-tag `docker pull`, bounded to 210 seconds. This avoids interrupting a Docker client mid-pull and still leaves time inside the outer 360-second SSM waiter for immutable verification, replacement, and the existing 120-second readiness loop. After a successful pull, it requires the pulled image RepoDigest to equal `${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}` before stopping any existing worker. This prevents a tag from selecting an unverified image and preserves the existing worker if pull or immutable-image validation fails.

Before the pull, the helper atomically writes a root-only per-run fixed-schema status record. For pull, immutable-digest, existing-worker-stop, or Bash-observable unhandled post-start exit, it atomically updates that record and writes the matching allowlisted marker to its protected rollout log. The workflow exact-matches only those marker lines, then falls back to the exact status record; it never emits other helper output or registry credentials. Host or SSM process termination that prevents the Bash EXIT trap from running is not claimed as covered.

For the first deployment, no existing `bukae-ai-worker` is a supported state. The helper starts the new image and, if readiness fails, removes it and writes a protected `FIRST_DEPLOY_NO_PREVIOUS_IMAGE` diagnostic; it does not invent a rollback image. For an existing worker, readiness failure restores the captured previous immutable image and environment under the same lock.

AI readiness retains the full startup log in a protected temporary file for the duration of the check (not a moving 30-second window) and requires the
Docker-network Temporal path, `ProjectWorkflow` registration,
`ReferenceIntelligenceAiWorker` registration, and both worker metrics. The
production `bukae-temporal-only-readiness` wrapper independently verifies only
the loopback host binding, Temporal/Postgres running state, the default
namespace's fixed 168-hour retention, and cluster RPC through the private
network. An unhealthy or absent AI worker therefore cannot make Temporal-only
readiness fail.

The repository has no independent AI drain API or reliable drain metric. Each
automatic replacement uses bounded `docker stop --time 60`; queued Temporal
work remains in Temporal and interrupted activity behavior follows existing
Temporal retry semantics. Duplicate-free interruption is not claimed.

## Local worker image retention

Only after the immutable-image, container-state, and worker-metrics checks all
pass, the final SSM verification retains the image used by the running
`bukae-ai-worker` and non-force removes other locally tagged images from the
same worker repository. A rollout or verification failure skips retention, so
the helper's rollback behavior is unchanged. ECR, containers, volumes, and
build cache are never selected.

If Docker refuses removal because another container still references a
noncurrent worker image, the current healthy worker remains running and the CD
retention gate fails with an allowlisted marker. The deployment does not force
remove an image or preserve a separate local rollback image after successful
final verification.

If startup/readiness fails, the script restores the previous immutable image under the same lock. It writes only sanitized root-protected diagnostics containing image, state, label, and Temporal-network metadata; it does not persist runtime env values or raw log payloads.

Loki/Grafana continuity is not claimed until existing Alloy collection of AI logs is separately proven. Monitoring is not restarted or reconfigured by this path.

## Production Temporal/PostgreSQL bundle

The tracked bundle under `ops/production/` is a deployment artifact, not an
activation authorization. It pins Temporal 1.31.2, PostgreSQL 16.14, and the
admin-tools image by immutable digest, keeps PostgreSQL on EBS-backed storage
and the private Docker network, and publishes only Temporal frontend
`127.0.0.1:7233`. It has no Elasticsearch, public database/UI port, or
start-dev/SQLite authority. The AI service definition is contract-only; the
SSM helper owns the worker lifecycle and requires an immutable `repo@digest`
reference.

Role/schema bootstrap, namespace creation, representative capacity, recurring
backup/restore, continuous monitoring/alerts, shared Backend/AI/Temporal lock
proof, and protected GitHub settings remain operator gates. A disposable
smoke or a successful CI build does not waive those gates. A first production
installation must prove the exact schema versions, role grants, namespace
retention, restart recovery, and Docker-network readiness before Backend or AI
activation.

## Protected names

GitHub secrets/variables are names only; values must be configured through protected administration:

- Secrets: `DOCKER_USERNAME`, `DOCKERHUB_TOKEN`, `AWS_ROLE_ARN`
- Variables: `AI_CD_ENABLED`, `AI_IMAGE_REPOSITORY`, `AWS_REGION`, `AI_EC2_INSTANCE_ID`
- Host files: `/etc/bukae-ai-worker/runtime.env`
- Host-controlled TikTok cookie: `/etc/bukae-ai-worker/secrets/tiktok_cookies.txt`

Never commit `.env`, cookies, keys, logs, temp files, or runtime env values.
