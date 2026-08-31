# Reference external video URI implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox () syntax for tracking.

> Preserve the current `reference_analysis.v3` result and outer activity
> envelope, and commit each task only after its stated green command passes.

## Goal

Make Instagram and TikTok reference analysis use a trusted Apify HTTPS video URI
as the primary Gemini input. The primary path must not download source video to
EC2, use `Path.read_bytes()`, or create `inline_data`. If that URI cannot be
analyzed, refresh it exactly once through Apify, retry once, then use a
serialized Gemini Files API fallback that cleans both local and provider files.
YouTube and the AI-to-Backend result contract do not change.

## Architecture

`PreparedBenchmarkSource` becomes able to represent a trusted, externally
addressable social video (`mode="apify_external_uri"`, HTTPS `file_uri`,
`mime_type="video/mp4"`, no `local_path`). A small provider module owns only
Apify request/response parsing and returns a typed URI selection; it never logs
the URI. `source_materializer` routes enabled Instagram/TikTok inputs to that
provider, while existing local materialization stays available only as an
explicit rollback path constrained to one concurrent request.

The existing `GeminiVideoInputCandidateBuilder` turns the trusted URI into a
file-data part. The direct-engine candidate loop owns the bounded refresh and
then adds one `gemini_files_api` candidate. A new narrow helper uploads a local
fallback file by path/resumable SDK upload, unlinks it immediately after upload,
and deletes the resulting Gemini File in `finally`. Its semaphore is separate
from direct-URI calls and fixed at one.

## Tech Stack

- Python 3.11; `requests`; `google-genai==2.6.0`.
- Existing `PreparedBenchmarkSource`, `GeminiVideoInputCandidate`,
  `GeminiVideoPartFactory`, `thread_concurrency_limit`, and benchmark workflow
  logging.
- `google.genai.types.FileData` / `types.Part`, `client.files.upload`, and
  `client.files.delete(name=uploaded_file.name)`; no base64 or `read_bytes`
  upload path.
- `unittest`, mocks, existing runtime and agent-document gates.

## Global Constraints

- AI repository only; preserve all current response schemas, prompts, canonical
  validators, Temporal activity names, Backend/Frontend/DB behavior, and
  YouTube path.
- Do not include signed/full URLs, cookies, headers, or raw Apify payloads in
  logs, metrics, exceptions, or test snapshots.
- The existing Common internal fixture is not changed: no contract-byte
  handshake is needed because this plan changes only input transport, not the
  emitted contract.
- `includeDownloadedVideo` is always `false` for the external-URI actor call.
  MIME is always literal `video/mp4`; never derive it from a URL suffix.
- Platform flags are exactly `SOCIAL_EXTERNAL_URI_INSTAGRAM_ENABLED=false` and
  `SOCIAL_EXTERNAL_URI_TIKTOK_ENABLED=false` by default. When a flag is off,
  local social rollback must use `SOCIAL_LOCAL_ROLLBACK_CONCURRENCY=1`.
- The repository has no TikTok Apify actor ID today. Add settings/env names
  `APIFY_TIKTOK_ACTOR_ID` (default empty string) and
  `APIFY_TIKTOK_TIMEOUT_SECONDS=120.0`; live smoke and deployment require an
  approved nonempty actor ID, not a guessed actor name.
- The pinned SDK exposes `client.files.upload(file=local_path,
  config=types.UploadFileConfig(mime_type="video/mp4"))` and
  `client.files.delete(name=str(uploaded_file.name))`. `upload` is unavailable
  for a Vertex client, so Files fallback is disabled unless `VERTEX_AI_ENABLED=false`.
- No provider retry applies to parsing, canonical validation, source acquisition
  failure, or unrelated infrastructure errors. Only a Gemini external-URI
  fetch/analysis failure triggers one Apify refresh and one retry.

## File map

| File | Change | Responsibility |
| --- | --- | --- |
| `src/utils/settings.py:63-87` | modify | add social URI flags, TikTok Apify actor/timeout settings, one fallback upload limit, and local rollback limit. |
| `src/platform/benchmark/apify_social_video_uri.py` | create | typed trusted-URI selection; Instagram/TikTok Apify calls; HTTPS-only field validation; safe provider errors. |
| `src/platform/benchmark/apify_instagram_source.py:30-224` | modify/remove download-only use | retain compatibility wrapper only if local rollback needs it; delegate response handling to the new selector; never prefer `downloadedVideo`. |
| `src/platform/benchmark/source_materializer.py:77-202,292-388` | modify | build `PreparedBenchmarkSource` with external URI for enabled social platforms; retain a one-at-a-time local rollback and Files fallback downloader. |
| `src/platform/benchmark/gemini_video_inputs.py:14-142` | modify | represent `apify_external_uri` and `gemini_files_api`; prohibit inline candidate construction for Instagram/TikTok. |
| `src/platform/benchmark/gemini_files_fallback.py` | create | path/resumable upload, immediate local unlink, one-at-a-time fallback limiter, explicit Gemini File delete in `finally`. |
| `src/platform/benchmark/engines/gemini_direct_engine.py:340-455,737-837,1156-1235` | modify | external URI refresh/retry orchestration, fallback candidate lifecycle, safe structured observability, unchanged result parsing/validation. |
| `tests/test_apify_social_video_uri.py` | create | field priority, HTTPS, MIME, missing fields, actor payload, and no raw-URI logging tests. |
| `tests/test_benchmark_source_materializer.py:98-711` | modify | source routing/feature flags/local rollback serialization and no primary social download assertions. |
| `tests/test_gemini_video_inputs.py` | create | URI `FileData` part, no social inline candidate, YouTube unchanged, no extension inference. |
| `tests/test_gemini_files_fallback.py` | create | path upload, no `read_bytes`, semaphore one, immediate unlink, provider delete in `finally`. |
| `tests/test_reference_analysis_single_call.py` and `tests/test_benchmark_source_materializer.py:788-1259` | modify | provider-stub engine matrix: primary, refresh/retry, fallback, cleanup, canonical-result regression. |
| `tests/test_concurrency_limits.py` | modify | prove direct URI calls are not serialized by the fallback limiter; prove fallback max active count is one. |
| `docs/architecture/workflow-lifecycle.md` | modify | record external-URI refresh and Files fallback lifecycle. |
| `docs/architecture/platform-structure.md` | modify | document the new provider and Files fallback components. |
| `docs/product/failure-surfaces.md` | modify | document URI-acquisition, exhausted-URI, and Files-cleanup failure visibility. |

## Typed interfaces to introduce

```text
@dataclass(frozen=True)
class TrustedExternalVideoUri:
    platform: Literal["INSTAGRAM", "TIKTOK"]
    uri: str                 # validated HTTPS, never log value
    selected_field: str      # "videoUrl", "videoMeta.downloadAddr", or "mediaUrls[0]"
    mime_type: Literal["video/mp4"] = "video/mp4"
    size_bytes: int | None = None

def resolve_apify_external_video_uri(
    *, platform_type: str, source_url: str, refresh_attempt: int = 0
) -> TrustedExternalVideoUri

def prepare_social_files_api_fallback(
    *, source_url: str, platform_type: str, project_id: str,
    benchmark_submission_id: str
) -> PreparedBenchmarkSource

@contextmanager
def uploaded_gemini_video_file(*, client: Any, local_path: Path,
                               mime_type: Literal["video/mp4"])
# yields GeminiVideoInputCandidate(method="gemini_files_api", file_uri=uploaded_file.uri,
# mime_type="video/mp4"), uploads by path/resumable upload, unlinks local_path,
# and deletes provider file in finally
```

`resolve_apify_external_video_uri` must use the exact platform rules: Instagram
accepts only response-item `videoUrl`; TikTok accepts `videoMeta.downloadAddr`
before `mediaUrls[0]`. Each value must be a nonblank `str` whose parsed scheme
is `https` and has a netloc. Invalid values raise a provider-response error that
contains platform and field name but never the value.

## Task 1 — provider URI contract and flags (TDD)

**Files:** `src/utils/settings.py:63-87`, new
`src/platform/benchmark/apify_social_video_uri.py`, new
`tests/test_apify_social_video_uri.py`.

**Consumes:** source URL and `platform_type: str`; `APIFY_TOKEN`; platform
feature flags. **Produces:** `TrustedExternalVideoUri` or an existing
`BenchmarkSourceProvider*Error` subclass.

1. Write red tests for Instagram `videoUrl`; TikTok primary
   `videoMeta.downloadAddr`; TikTok fallback `mediaUrls[0]`; rejected `http`,
   blank, non-string, missing and untrusted fields; and literal `video/mp4`.
   Assert request JSON sets `includeDownloadedVideo=False` for Instagram.
2. Run:

   ```bash
   ./venv/bin/python -m unittest tests.test_apify_social_video_uri
   ```

   Expected before implementation: import/test failures for the new resolver.
3. Add settings named `social_external_uri_instagram_enabled`,
   `social_external_uri_tiktok_enabled`, `apify_tiktok_actor_id`,
   `apify_tiktok_timeout_seconds`, `gemini_files_fallback_concurrency=1`, and
   `social_local_rollback_concurrency=1`. Implement the resolver with an
   explicit trusted-field table; construct actor payloads without raw URL logs.
4. Rerun the command; expected: all provider URI tests pass. Commit this isolated
   settings/provider slice:

   ```bash
   git add src/utils/settings.py src/platform/benchmark/apify_social_video_uri.py tests/test_apify_social_video_uri.py
   git commit -m "feat(ai): resolve trusted social video URIs"
   ```

## Task 2 — source materialization routing and safe local rollback (TDD)

**Files:** `src/platform/benchmark/source_materializer.py:77-202,292-388`,
`src/platform/benchmark/apify_instagram_source.py:30-224`,
`tests/test_benchmark_source_materializer.py:98-711`.

**Consumes:** `TrustedExternalVideoUri`; flags; `prepare_benchmark_source`.
**Produces:** `PreparedBenchmarkSource(mode="apify_external_uri",
file_uri=trusted_uri.uri, mime_type="video/mp4", local_path=None,
cleanup_dir=None)` on enabled direct
social paths; existing downloaded source only for disabled/rollback/fallback
paths.

1. Replace current tests that assert `downloaded-video`/`inline_data` for
   enabled Instagram with red tests asserting no `requests.get`, no `ffprobe`,
   no `source.mp4`, and the exact external-source record. Add equivalent TikTok
   routing tests. Add a concurrency test that local rollback holds the dedicated
   `social_local_rollback_concurrency` limiter at one.
2. Run:

   ```bash
   ./venv/bin/python -m unittest tests.test_benchmark_source_materializer
   ```

   Expected before implementation: enabled social tests still download locally.
3. In `_prepare_benchmark_source_unlimited`, branch enabled social platforms
   before `_source_work_dir` creation. Call `resolve_apify_external_video_uri`;
   return `PreparedBenchmarkSource` directly. Keep YouTube branches unchanged.
   Move current download-only Instagram function behind the explicit local
   rollback/fallback helper and remove `downloadedVideo` selection. Do not
   weaken source URL validation or alter duration limits.
4. Rerun the same module. Commit:

   ```bash
   git add src/platform/benchmark/source_materializer.py src/platform/benchmark/apify_instagram_source.py tests/test_benchmark_source_materializer.py
   git commit -m "feat(ai): route social analysis through external URIs"
   ```

## Task 3 — Gemini candidate and Files API lifecycle (TDD)

**Files:** `src/platform/benchmark/gemini_video_inputs.py:14-142`, new
`src/platform/benchmark/gemini_files_fallback.py`, new
`tests/test_gemini_video_inputs.py`, new `tests/test_gemini_files_fallback.py`,
`tests/test_concurrency_limits.py`.

**Consumes:** external `PreparedBenchmarkSource` or a fallback `Path`.
**Produces:** `GeminiVideoInputCandidate(method="apify_external_uri" |
"gemini_files_api", file_uri: str, mime_type="video/mp4")` and a
`types.Part(file_data=types.FileData(file_uri=uploaded_file.uri,
mime_type="video/mp4"))`; local fallback file is gone after upload and the
Gemini File is deleted after use.

1. Write red tests asserting external candidates use file-data parts with
   `video/mp4`; Instagram/TikTok never produce `inline_data`; YouTube retains
   its existing URL candidate; Files fallback calls `client.files.upload` with
   a path/file handle rather than `Path.read_bytes`; local unlink occurs after
   upload; `client.files.delete(name=uploaded_file.name)` runs after both success and Gemini
   failure; fallback maximum concurrent upload is one while three direct URI
   calls are concurrent.
2. Run:

   ```bash
   ./venv/bin/python -m unittest tests.test_gemini_video_inputs tests.test_gemini_files_fallback tests.test_concurrency_limits
   ```

   Expected before implementation: new modules are absent and social inline
   candidate behavior remains present.
3. Add only `apify_external_uri` and `gemini_files_api` file-data handling to
   `GeminiVideoPartFactory`; leave existing non-social inline behavior intact.
   Implement the fallback context manager with `thread_concurrency_limit(
   "gemini.files_fallback", settings.gemini_files_fallback_concurrency)` and
   `Path.unlink(missing_ok=True)` immediately after a successful path/resumable
   upload. In its `finally`, delete provider `name`; deletion errors become a
   safe warning containing input mode/platform/field, never URI.
4. Rerun all three test modules. Commit:

   ```bash
   git add src/platform/benchmark/gemini_video_inputs.py src/platform/benchmark/gemini_files_fallback.py tests/test_gemini_video_inputs.py tests/test_gemini_files_fallback.py tests/test_concurrency_limits.py
   git commit -m "feat(ai): add serialized Gemini file fallback"
   ```

## Task 4 — bounded URI refresh, fallback orchestration, and observability (TDD)

**Files:** `src/platform/benchmark/engines/gemini_direct_engine.py:737-837`,
`src/platform/benchmark/source_materializer.py`,
`tests/test_reference_analysis_single_call.py`,
`tests/test_benchmark_source_materializer.py:788-1259`.

**Consumes:** a first `apify_external_uri` candidate and an exception classified
by `is_retryable_gemini_video_input_error`. **Produces:** either a successful
unchanged parsed/canonical result, one refreshed URI attempt, or one Files API
fallback attempt; no fallback queue use for direct URI attempts.

1. Write red provider-stub tests for this exact matrix:
   - direct external URI success: one Apify resolution, no local path, no Files
     upload, unchanged canonical payload;
   - eligible URI fetch/analysis failure: exactly one re-resolution and one
     refreshed URI request;
   - second eligible URI failure: exactly one Files API fallback, upload-by-path,
     immediate unlink, provider delete;
   - initial URI acquisition error: no Gemini call and no fallback;
   - parse/canonical/infrastructure error: no URI refresh and no Files fallback;
   - provider logs/observability contain platform, input mode, selected field,
     ordinal, fallback boolean, latency and size but not URI/cookies/headers/raw
     payload;
   - existing `reference_analysis.v3` fixture still canonicalizes exactly.
2. Run:

   ```bash
   ./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_benchmark_source_materializer
   ```

   Expected before implementation: candidate-loop fallback behavior is generic
   and has neither refresh count nor Files cleanup lifecycle.
3. Add a small explicit social-input state machine inside the existing engine
   loop, not a retry-framework abstraction: attempt URI ordinal 0; on only the
   classified external-URI failure resolve ordinal 1 and try it; on its failure
   enter the fallback context once. Reuse existing generation retry only within
   each individual request; do not multiply URI/fallback attempts. Emit safe
   key-value observability and retain current response parse/normalization and
   canonical validation code unchanged.
4. Rerun the module command. Commit:

   ```bash
   git add src/platform/benchmark/engines/gemini_direct_engine.py src/platform/benchmark/source_materializer.py tests/test_reference_analysis_single_call.py tests/test_benchmark_source_materializer.py
   git commit -m "feat(ai): recover expired social video URIs safely"
   ```

## Task 5 — contract regression, deployment checks, and smoke procedure

**Files:** focused tests above; `docs/architecture/workflow-lifecycle.md`,
`docs/architecture/platform-structure.md`, and `docs/product/failure-surfaces.md`.

**Consumes:** all prior commits. **Produces:** evidence that response contracts
are unchanged, local direct-URI concurrency avoids temp-video allocation, and
the staged runtime can be safely observed.

1. Run local regression and static gates:

   ```bash
   ./venv/bin/python -m unittest \
     tests.test_apify_social_video_uri \
     tests.test_benchmark_source_materializer \
     tests.test_gemini_video_inputs \
     tests.test_gemini_files_fallback \
     tests.test_reference_analysis_single_call \
     tests.test_concurrency_limits \
     tests.test_reference_intelligence
   ./venv/bin/python scripts/check_runtime_contracts.py
   ./venv/bin/python scripts/check_agent_docs.py
   git diff --check
   ```

   Expected: all tests and both scripts pass; no Common bundle changes; no
   whitespace errors.
2. Before release, use provider stubs to run three simultaneous direct URI
   requests and assert no call to local source download, no `source.mp4` under
   the test temp directory, no `Path.read_bytes` call, and no serialization by
   the Files fallback limiter. Test fallback separately at two queued requests
   to prove max active upload one and cleanup after each.
3. Staging/live smoke prerequisites (not runnable from unit tests): approved
   Apify token and platform actor IDs, Gemini credentials with external URI and
   Files API access, and redacted Instagram/TikTok sample URLs. For each
   platform, observe only safe metrics: `input_mode=external_uri`, selected
   field, retry/fallback count, latency, size, tmpfs usage, and cgroup memory.
   Force a safe stubbed URI-fetch failure to verify exactly one refresh then
   one fallback; do not print URIs.
4. Roll out each feature flag independently. If rollback is needed, set only
   that platform's URI flag false and retain `social_local_rollback_concurrency=1`.
   Do not change YouTube, Backend, Frontend, DB, or response schemas.
5. Update the three documentation files named above with the exact external URI
   lifecycle, Files fallback cleanup, and safe failure categories introduced by
   Tasks 1–4. Run `./venv/bin/python scripts/check_agent_docs.py` again after
   those updates.
6. Final review before a release commit/push:

   ```bash
   git diff --check origin/main...HEAD
   git diff --name-only origin/main...HEAD
   git status --short --branch
   ```

   Expected: only the file map above, no URL/cookie fixture data, and no user-owned
   untracked file staged.

## Design-to-task coverage review

| Design requirement | Implementing task |
| --- | --- |
| memory evidence, direct URI objective, preserved response contract | Goal, Tasks 2–5 |
| Instagram/TikTok trusted field priority, HTTPS, MIME | Task 1 |
| no local download/inline for social primary path; YouTube unchanged | Tasks 2–3 |
| one refresh/retry then Files fallback | Task 4 |
| fallback concurrency, path upload, cleanup, direct-path independence | Task 3 |
| privacy-safe logs/metrics | Tasks 1 and 4 |
| flags and rollback cap one | Tasks 1, 2, and 5 |
| unit/provider-stub/contract/concurrency/live-smoke matrix | Tasks 1–5 |

## Verification prerequisites and blockers

Local unit tests require the repository virtual environment and mocked Gemini/
Apify clients only. The live smoke, direct-URI access, Files API upload/delete,
and runtime memory verification require valid non-secret runtime credentials,
approved staging/sample URLs, and deployed feature flags; they are explicitly
separate from local execution. No unresolved design blocker remains, but SDK
behavior must be confirmed against the pinned `google-genai==2.6.0` in the
provider-stub tests before enabling a flag.
