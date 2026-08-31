# Reference external video URI implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox \`- [ ]\` syntax for tracking.

## Goal

Instagram/TikTok primary reference analysis sends only trusted Apify HTTPS video URIs to Gemini. It must not create local \`source.mp4\`, call \`Path.read_bytes()\`, or use \`inline_data\`. Existing analysis output contracts, YouTube, Backend, Frontend, DB, prompts, and canonical validation remain unchanged. Production baseline is about 295 MiB under a 512 MiB memory limit; the current 100 MiB tmpfs file plus 100 MiB bytes allocation is unsafe.

## Architecture

\`TrustedExternalVideoUri\` is converted to \`PreparedBenchmarkSource(mode="apify_external_uri", file_uri=uri, mime_type="video/mp4", local_path=None, cleanup_dir=None)\`. The existing \`GeminiVideoPartFactory._file_data_video_part\` builds \`FileData\`. The engine performs initial URI analysis, one Apify refresh/retry only for a Gemini URI-fetch error, then one serialized Files fallback. Direct URI calls never wait on the fallback limiter.

## Tech Stack

Python 3.11, requests, google-genai==2.6.0, unittest, existing \`thread_concurrency_limit\`, \`PreparedBenchmarkSource\`, \`GeminiVideoInputCandidate\`, and \`log_benchmark_workflow\`.

Pinned SDK calls verified locally:

\`\`\`python
uploaded_file = client.files.upload(
    file=local_path,
    config=types.UploadFileConfig(mime_type="video/mp4"),
)
client.files.delete(name=str(uploaded_file.name))
part = types.Part(file_data=types.FileData(
    file_uri=str(uploaded_file.uri), mime_type="video/mp4",
))
\`\`\`

## Global Constraints

- \`SOCIAL_EXTERNAL_URI_INSTAGRAM_ENABLED=false\` and \`SOCIAL_EXTERNAL_URI_TIKTOK_ENABLED=false\` by default.
- \`APIFY_TIKTOK_ACTOR_ID=GdWCkxBtKWOsKjdch\` by default and may override the Clockworks \`clockworks/tiktok-scraper\` actor. \`APIFY_TIKTOK_TIMEOUT_SECONDS=120.0\`, \`GEMINI_FILES_FALLBACK_CONCURRENCY=1\`, and \`SOCIAL_LOCAL_ROLLBACK_CONCURRENCY=1\`.
- Instagram uses only Apify \`videoUrl\`; TikTok uses \`videoMeta.downloadAddr\` then \`mediaUrls[0]\`; values must be nonblank HTTPS strings with a netloc; MIME is literal \`video/mp4\`.
- Instagram actor request has \`includeDownloadedVideo=false\`. TikTok actor input is exactly \`postURLs: [source_url]\`, \`resultsPerPage: 1\`, \`scrapeRelatedVideos: false\`, \`shouldDownloadVideos: true\`, \`shouldDownloadCovers: false\`, \`shouldDownloadSlideshowImages: false\`, \`shouldDownloadAvatars: false\`, \`shouldDownloadMusicCovers: false\`, \`downloadSubtitlesOptions: "NEVER_DOWNLOAD_SUBTITLES"\`, \`commentsPerPost: 0\`, \`topLevelCommentsPerPost: 0\`, \`maxRepliesPerComment: 0\`, and \`videoKvStoreIdOrName: null\`; no search/hashtag/profile inputs. The MP4 is an Apify unnamed KVS object, not EC2 download. URI/cookies/headers/provider payload are never logged.
- The current default path is Gemini Developer API because \`vertex_ai_enabled=False\`. Files upload in google-genai 2.6.0 is Developer-client-only; add startup validation that fail-stops the social external-URI flags only when \`VERTEX_AI_ENABLED=true\`.
- No Common fixture/output schema changes. Local rollback is limited to one. Acquisition, parse, canonical-validation, and unrelated infrastructure errors do not refresh URI.

## File map

| File | Responsibility |
| --- | --- |
| \`src/utils/settings.py:63-87\` | feature flags, TikTok actor/timeout, two concurrency settings |
| \`src/platform/benchmark/apify_social_video_uri.py\` | typed Apify URI resolver |
| \`src/platform/benchmark/source_materializer.py:77-202,292-388\` | URI route and rollback downloader |
| \`src/platform/benchmark/gemini_video_inputs.py:14-142\` | social URI candidates and FileData parts |
| \`src/platform/benchmark/gemini_files_fallback.py\` | upload/unlink/delete lifecycle |
| \`src/platform/benchmark/engines/gemini_direct_engine.py:737-837\` | refresh/fallback state transition |
| \`tests/test_apify_social_video_uri.py\`, \`tests/test_gemini_video_inputs.py\`, \`tests/test_gemini_files_fallback.py\` | new unit tests |
| \`tests/test_benchmark_source_materializer.py\`, \`tests/test_reference_analysis_single_call.py\`, \`tests/test_concurrency_limits.py\` | regression tests |
| \`docs/architecture/workflow-lifecycle.md\`, \`docs/architecture/platform-structure.md\`, \`docs/product/failure-surfaces.md\` | lifecycle documentation |

## Task 1 — resolver and settings

- [ ] Add a failing \`tests/test_apify_social_video_uri.py::ApifySocialVideoUriTest.test_instagram_video_url_is_https_mp4\` using \`patch("src.platform.benchmark.apify_social_video_uri.requests.post")\`.

\`\`\`python
with patch("src.platform.benchmark.apify_social_video_uri.requests.post",
           return_value=FakeResponse(payload=[{"videoUrl": "https://cdn.example/v"}])) as post:
    selected = resolve_apify_external_video_uri(
        platform_type="INSTAGRAM", source_url="https://www.instagram.com/reel/x")
self.assertEqual((selected.selected_field, selected.mime_type), ("videoUrl", "video/mp4"))
self.assertFalse(post.call_args.kwargs["json"]["includeDownloadedVideo"])
\`\`\`

- [ ] Add failing TikTok tests for \`videoMeta.downloadAddr\` precedence, \`mediaUrls[0]\` fallback, and http/blank/missing/non-string rejection.
- [ ] Add failing exact TikTok payload, trusted Apify KVS URI store/key allowlist, cleanup success/failure, and URL-not-in-log tests.
- [ ] Run red command: \`./venv/bin/python -m unittest tests.test_apify_social_video_uri\`. Expected failure: \`ModuleNotFoundError: src.platform.benchmark.apify_social_video_uri\`.
- [ ] Add settings and the defined resolver in \`src/utils/settings.py\` and new \`apify_social_video_uri.py\`.

\`\`\`python
@dataclass(frozen=True)
class TrustedExternalVideoUri:
    platform: str
    uri: str
    selected_field: str
    mime_type: str = "video/mp4"

def _require_https(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BenchmarkSourceProviderResponseError("Apify video URI field is missing", provider="apify")
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise BenchmarkSourceProviderResponseError("Apify video URI must be HTTPS", provider="apify")
    return value.strip()
\`\`\`

- [ ] Add \`social_external_uri_instagram_enabled=False\`, \`social_external_uri_tiktok_enabled=False\`, \`apify_tiktok_actor_id="GdWCkxBtKWOsKjdch"\`, \`apify_tiktok_timeout_seconds=120.0\`, \`gemini_files_fallback_concurrency=1\`, and \`social_local_rollback_concurrency=1\`; construct the exact Clockworks payload with \`shouldDownloadVideos=True\` and \`videoKvStoreIdOrName=None\`; define the KVS cleanup handle from validated \`downloadAddr\` and delete it best-effort in every direct/refresh/fallback lifecycle finally block.
- [ ] Run green command: \`./venv/bin/python -m unittest tests.test_apify_social_video_uri\`. Expected: PASS.
- [ ] Run regression command: \`./venv/bin/python -m unittest tests.test_benchmark_source_materializer\`. Expected: PASS.
- [ ] Commit: \`git add src/utils/settings.py src/platform/benchmark/apify_social_video_uri.py tests/test_apify_social_video_uri.py && git commit -m "feat(ai): resolve trusted social video URIs"\`.

## Task 2 — materializer routing

- [ ] Add failing \`test_enabled_instagram_returns_external_uri_without_download\` in \`tests/test_benchmark_source_materializer.py\` using \`patch("src.platform.benchmark.source_materializer.resolve_apify_external_video_uri")\` and \`patch("src.platform.benchmark.source_materializer._download_local_video_source")\`.

\`\`\`python
prepared = prepare_benchmark_source(source_url="https://www.instagram.com/reel/x",
    platform_type="INSTAGRAM", project_id="p", benchmark_submission_id="s")
self.assertEqual(prepared.mode, "apify_external_uri")
self.assertIsNone(prepared.local_path)
download.assert_not_called()
\`\`\`

- [ ] Add equivalent TikTok and two-thread rollback tests; assert maximum active rollback count is one.
- [ ] Run red command: \`./venv/bin/python -m unittest tests.test_benchmark_source_materializer\`. Expected failure: enabled social source is \`downloaded-video\`.
- [ ] Add routing before \`_source_work_dir\` at \`source_materializer.py:132\`.

\`\`\`python
if _social_external_uri_enabled(platform_type=platform_type, source_url=normalized_url):
    resolved = resolve_apify_external_video_uri(
        platform_type=platform_type, source_url=normalized_url)
    return PreparedBenchmarkSource(
        mode="apify_external_uri", file_uri=resolved.uri, mime_type="video/mp4")
\`\`\`

- [ ] Keep YouTube untouched; remove \`downloadedVideo\` preference from \`apify_instagram_source._select_video_url\`; wrap explicit local rollback in \`thread_concurrency_limit("social.local_rollback", settings.social_local_rollback_concurrency)\`.
- [ ] Run green command: \`./venv/bin/python -m unittest tests.test_benchmark_source_materializer\`. Expected: PASS.
- [ ] Run regression command: \`./venv/bin/python -m unittest tests.test_reference_intelligence\`. Expected: PASS.
- [ ] Commit: \`git add src/platform/benchmark/source_materializer.py src/platform/benchmark/apify_instagram_source.py tests/test_benchmark_source_materializer.py && git commit -m "feat(ai): route social analysis through external URIs"\`.

## Task 3 — URI parts and Files lifecycle

- [ ] Add failing \`tests/test_gemini_video_inputs.py::GeminiVideoInputsTest.test_social_uri_builds_file_data\` and \`tests/test_gemini_files_fallback.py::GeminiFilesFallbackTest.test_upload_does_not_read_bytes\`.

\`\`\`python
part = GeminiVideoPartFactory().build(video_input=GeminiVideoInputCandidate(
    method="apify_external_uri", file_uri="https://cdn.example/v", mime_type="video/mp4"))
self.assertEqual(part.file_data.mime_type, "video/mp4")
self.assertIsNone(getattr(part, "inline_data", None))
with patch("src.platform.benchmark.gemini_files_fallback.Path.read_bytes") as read_bytes:
    with uploaded_gemini_video_file(client=fake_client, local_path=path, mime_type="video/mp4"):
        pass
read_bytes.assert_not_called()
\`\`\`

- [ ] Add tests for unlink-after-upload, delete-on-success, delete-on-analysis-error, two fallback calls serialized, and three direct URI calls not serialized.
- [ ] Run red command: \`./venv/bin/python -m unittest tests.test_gemini_video_inputs tests.test_gemini_files_fallback tests.test_concurrency_limits\`. Expected failure: new Files lifecycle module missing.
- [ ] Add URI methods to \`GeminiVideoPartFactory\` and implement this lifecycle.

\`\`\`python
with thread_concurrency_limit("gemini.files_fallback", settings.gemini_files_fallback_concurrency):
    uploaded_file = client.files.upload(file=local_path,
        config=types.UploadFileConfig(mime_type="video/mp4"))
    local_path.unlink(missing_ok=True)
try:
    yield GeminiVideoInputCandidate(method="gemini_files_api",
        file_uri=str(uploaded_file.uri), mime_type="video/mp4")
finally:
    if getattr(uploaded_file, "name", None):
        client.files.delete(name=str(uploaded_file.name))
\`\`\`

- [ ] Reject social \`inline_data\` candidate creation while retaining existing YouTube behavior.
- [ ] Run green command: \`./venv/bin/python -m unittest tests.test_gemini_video_inputs tests.test_gemini_files_fallback tests.test_concurrency_limits\`. Expected: PASS.
- [ ] Run regression command: \`./venv/bin/python -m unittest tests.test_benchmark_source_materializer\`. Expected: PASS.
- [ ] Commit: \`git add src/platform/benchmark/gemini_video_inputs.py src/platform/benchmark/gemini_files_fallback.py tests/test_gemini_video_inputs.py tests/test_gemini_files_fallback.py tests/test_concurrency_limits.py && git commit -m "feat(ai): add serialized Gemini file fallback"\`.

## Task 4 — engine state transition

- [ ] Add failing \`tests/test_reference_analysis_single_call.py::ReferenceExternalUriTest.test_refreshes_once_then_succeeds\` using \`patch("src.platform.benchmark.engines.gemini_direct_engine.resolve_apify_external_video_uri")\` and \`patch.object(engine, "_generate_benchmark_response_with_retry")\`.

\`\`\`python
with patch("src.platform.benchmark.engines.gemini_direct_engine.resolve_apify_external_video_uri",
           side_effect=[first_uri, refreshed_uri]) as resolve:
    engine._analyze_sync(context=context, model_name="gemini-test")
self.assertEqual(resolve.call_count, 2)
\`\`\`

- [ ] Add tests for second URI failure -> one Files fallback; acquisition/parse/canonical errors -> no fallback; and logs contain no URI.
- [ ] Run red command: \`./venv/bin/python -m unittest tests.test_reference_analysis_single_call\`. Expected failure: no external URI refresh transition.
- [ ] Add a local state transition inside the existing candidate loop, not a generic retry framework.

\`\`\`python
for refresh_attempt in (0, 1):
    video_input = _external_uri_candidate(context, refresh_attempt=refresh_attempt)
    try:
        return _run_candidate(video_input)
    except Exception as exc:
        if refresh_attempt == 1 or not is_retryable_gemini_video_input_error(exc):
            break
with uploaded_gemini_video_file(client=client, local_path=fallback.local_path,
                                mime_type="video/mp4") as video_input:
    return _run_candidate(video_input)
\`\`\`

- [ ] Restrict that transition to \`method == "apify_external_uri"\`; preserve current generate retry, parser, and canonical validator.
- [ ] Run green command: \`./venv/bin/python -m unittest tests.test_reference_analysis_single_call\`. Expected: PASS.
- [ ] Run regression command: \`./venv/bin/python -m unittest tests.test_benchmark_source_materializer tests.test_reference_intelligence\`. Expected: PASS.
- [ ] Commit: \`git add src/platform/benchmark/engines/gemini_direct_engine.py tests/test_reference_analysis_single_call.py tests/test_benchmark_source_materializer.py && git commit -m "feat(ai): recover expired social video URIs safely"\`.

## Task 5 — documentation and final gates

- [ ] Add this behavior to \`workflow-lifecycle.md\`, \`platform-structure.md\`, and \`failure-surfaces.md\`.

\`\`\`markdown
Instagram/TikTok primary analysis sends a trusted Apify HTTPS URI to Gemini.
After one URI refresh/retry failure, Files fallback uploads by path at concurrency 1,
removes the local file after upload, and deletes the Gemini File in finally.
\`\`\`

- [ ] Add a failing documentation assertion in \`tests/test_ai_deployment_contract.py\` only if that suite already owns these docs; otherwise keep documentation verification in \`scripts/check_agent_docs.py\`.
- [ ] Run red documentation check: \`./venv/bin/python scripts/check_agent_docs.py\`. Expected before doc changes: missing lifecycle wording only if the checker validates these documents; otherwise expected PASS and manual diff review is the red evidence.
- [ ] Update only the three documentation files with lifecycle/component/failure text and no URL examples.
- [ ] Run full local gate:

\`\`\`bash
./venv/bin/python -m unittest tests.test_apify_social_video_uri tests.test_benchmark_source_materializer tests.test_gemini_video_inputs tests.test_gemini_files_fallback tests.test_reference_analysis_single_call tests.test_concurrency_limits tests.test_reference_intelligence
./venv/bin/python scripts/check_runtime_contracts.py
./venv/bin/python scripts/check_agent_docs.py
git diff --check
\`\`\`

- [ ] Expected final local result: every command PASS; no Common contract artifact changes.
- [ ] Confirm live prerequisites: one enabled social flag, \`APIFY_TOKEN\`, and an approved redacted sample URL. \`APIFY_TIKTOK_ACTOR_ID\` defaults to the locked Clockworks ID. At startup, reject enabled social external-URI flags only if \`VERTEX_AI_ENABLED=true\`; an omitted value uses the Developer API default.
- [ ] Run live smoke separately from unit tests: three direct requests show no temp \`source.mp4\`, no \`Path.read_bytes\`, safe cgroup memory, unchanged canonical result; stubbed URI fetch failure shows one refresh, one fallback, unlink, and provider delete.
- [ ] Commit docs: \`git add docs/architecture/workflow-lifecycle.md docs/architecture/platform-structure.md docs/product/failure-surfaces.md && git commit -m "docs(ai): document external video URI lifecycle"\`.

## Coverage and operational check

Tasks 1–2 implement trusted fields, flags, URI routing, and rollback. Task 3 implements FileData and cleanup. Task 4 implements bounded refresh/fallback and safe logs. Task 5 covers lifecycle documentation, canonical regression, concurrency, and live smoke. TikTok tests additionally verify exact Clockworks input, Apify KVS URI parsing, cleanup success/failure, and URL non-logging. Vertex mode is a conditional safety check, not the current implementation blocker. Observe the account retention policy for unnamed Apify KVS stores (official default: seven days), but do not block feature enable: normal lifecycle cleanup deletes the record and retention is only the cleanup-failure safety net. No remaining blocker exists.
