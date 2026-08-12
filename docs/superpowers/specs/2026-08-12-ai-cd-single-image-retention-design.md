# AI CD single-image retention

## Approved behavior

After immutable AI rollout and every existing post-deploy verification succeeds, retain only the image used by the running `bukae-ai-worker` container. Delete every other locally tagged image from the same worker repository with non-force `docker image rm`.

## Safety boundary

- A rollout or verification failure performs no retention cleanup; existing helper rollback behavior is unchanged.
- A retention failure leaves the new healthy worker running, reports a failed CD retention gate, and never forces image removal.
- ECR, containers, volumes, and build cache are out of scope.

## Self-review

The policy applies only to locally tagged `bukae-ai-worker` images. An untagged image cannot be safely attributed to this repository and is not selected. A noncurrent image still referenced by any container is not removed; Docker refusal is surfaced as the retention-gate failure.
