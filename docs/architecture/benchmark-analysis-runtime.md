# Reference Analysis Shared Runtime

The benchmark package name remains because individual reference analysis uses its source, engine, retry and cleanup helpers. The old project benchmark result generator/normalizer/transcript pipeline is removed.

## Retained execution

`activities/reference_intelligence_activities.py::analyze_individual_reference` calls `benchmark_runtime.py::build_benchmark_analysis_async` with internal `REFERENCE_V1` mode. This selects the existing single-call V3 analysis path; the routing label is not a legacy result version.

- source_materializer and platform providers acquire video input.
- Gemini direct engine uses the Reference prompt/schema, canonical validator and existing bounded repair/retry.
- Individual reference generation and final activity validation permit missing Hangul in nonblank analysis prose without a language repair call. The prompt still requests Korean. Structural/timing validation and its bounded repair remain active; language-only findings cannot consume that budget.
- Transcript timing repair receives the complete original transcript and video as context, but can return only start/end time patches for the failing segment and its immediate predecessor/successor. The server fixes the editable IDs and merges only those time fields; text, IDs, count, order and out-of-window fields are preserved. The initial editable window remains fixed across retries; later patches cannot expand it. Unsupported or malformed patches fail closed, with no full-transcript replacement fallback. Whole-result validation and the existing three-round repair budget remain active.
- social video delivery is chosen before generation: known size at or below 15,000,000 bytes uses the original URI; larger or unknown size uses Files API. Both paths preserve the original Apify duration, with no source refresh or error-triggered delivery switch.
- private Reference thumbnail and temporary source cleanup remain.
- generation keeps compact_visual_motion_beats.

Each Gemini response emits `benchmark_step=reference_gemini_usage` before JSON parsing. The log includes the reference analysis ID, model, application/response attempt, primary/repair phase, configured `max_output_tokens`, `gemini_finish_reason`, and provider-reported `prompt_token_count`, `candidates_token_count`, `thoughts_token_count`, and `total_token_count`. Missing counts remain absent rather than becoming zero. Prompts, source media, and response text are not included in this usage event. An API exception with no response has no usage event.

## Social source and Files API delivery

Source preparation has independent process-wide limits: `SOURCE_MATERIALIZATION_INSTAGRAM_CONCURRENCY=10` and `SOURCE_MATERIALIZATION_TIKTOK_CONCURRENCY=4`. Instagram and TikTok do not acquire the shared `source_materialization` limiter, so its existing value of 2 cannot serialize those platforms or make them block each other. Non-social preparation retains `SOURCE_MATERIALIZATION_CONCURRENCY=2`; local rollback/download and Files-upload limits remain separate. These two non-secret overrides flow from GitHub Variables through the deployment runtime allowlist.

Instagram keeps `APIFY_TOKEN` and `videoUrl`/`videoDuration`. TikTok uses dedicated `APIFY_TIKTOK_TOKEN` and `clockworks/tiktok-scraper` with `postURLs: [source_url]` and `shouldDownloadVideos: true`, reading `videoMeta.duration` and a public KVS MP4 URI from `videoMeta.downloadAddr` or `mediaUrls[0]`. A separately configured `APIFY_TIKTOK_ACTOR_ID` must match this input/output schema. The new Backend workflow forwards the metadata-stage `preparedSource` artifact into analysis, which validates identity, original URL, platform, canonical duration, MIME and KVS identity before reuse. Normal social requests therefore use one Apify run. Reused KVS cleanup belongs to the workflow-finally activity; standalone legacy analysis retains engine-finally cleanup.

`gemini_video_routing.py` probes trusted social URLs with a streaming `Range: bytes=0-255` GET and `Accept-Encoding: identity`, closing the response without consuming the body. A valid 206 Content-Range supplies the total size (its Content-Length is only the partial response size). If the server ignores Range with 200, Content-Length supplies the size. Missing, malformed, zero or encoded size metadata selects Files API. HTTP/access/redirect/transport errors remain source failures, not unknown-size successes. The probe uses a 10-second connect/read timeout per request and the existing HTTPS/no-userinfo redirect boundary, with at most five redirects.

The inclusive direct limit is exactly 15,000,000 bytes; larger or unknown-size videos are downloaded and uploaded before the first Gemini call. HTTP 500 and provider error messages never select or change delivery. Both routes use applicationAttempt=1; existing empty-response retries and bounded result repair remain within the chosen route. `reference_video_route_selected` records method, size when known and reason, never the source URI.

The worker streams the same HTTPS CDN URI into a bounded temporary file (existing default 45 MiB ceiling). A non-200 response, invalid redirect, timeout, empty content or invalid supported-video MP4 brand/header stops before upload. `reference_files_source_failed` records a sanitized reason and HTTP status when available, never the URI or response body. This means URI access failed, not that the original post was deleted.

Files API receives the local path, the worker waits at most 180 seconds for `ACTIVE` after upload (poll interval 2 seconds), then uses the existing prompt/parser/validator. The original normalized Apify duration is used in either delivery route; there is no ffprobe measurement or replacement duration. YouTube and legacy local-file paths are unchanged.

### Disk-backed social video transfers

`video_transfer_storage.py` owns ten fixed transfer slots in `VIDEO_TRANSFER_TMP_DIR` (`/var/lib/bukae-video-tmp`). Production binds this directory to `/var/lib/bukae-ai-worker/video-tmp` on the host disk; the container root stays read-only and general temporary files/Deno caches stay on the existing tmpfs. Missing, unwritable or memory-backed video storage fails startup validation instead of silently using RAM.

A slot is acquired before CDN download, with a 120-second acquisition deadline and cancellation checks while waiting. Each slot holds one file bounded by the existing 45 MiB download ceiling. Admission conservatively requires 5 GiB free plus all ten slots' maximum file reservations. These are application bounds, not a filesystem quota or a guarantee against other host services filling the disk. Slots hold at most 450 MiB of video payload, excluding filesystem metadata, SDK buffers and page cache.

The AI worker has a 1 GiB RAM limit and a 1,280 MiB combined RAM/swap limit, retaining a 256 MiB swap allowance. This does not create or activate host swap. Ten transfer slots are an admission ceiling, not a measured throughput or memory guarantee; generation can continue after a transfer releases its slot. Deployment verifies the effective memory limits and preserves the previous limits when restoring a previous worker.

The synchronous transfer owner holds a persistent file lock through download, upload and confirmed local cleanup. Upload success immediately deletes the local data and releases the slot, before `ACTIVE` polling or generation. The old upload-only limiter no longer controls this path. Once a slot is released, the old operation must never touch its local path again: a new analysis may already own that path. Coroutine cancellation does not release a live transfer's lock early.

Startup and 60-second sweeps acquire inactive slots nonblocking before deleting their data. Lock files remain in place; active work and paths outside the fixed slot layout are never deleted. A failed deletion prevents reuse until a later cleanup succeeds. Process death releases the OS lock, allowing the next sweep or acquisition to clean abandoned data without a PID/age guess. Known Google files are deleted in the helper's finalizer on both success and failure. Google cleanup failure remains a logged warning; it is not proof that the remote file disappeared.

Transfer wait, local cleanup and provider cleanup outcomes carry the reference analysis ID; signed source URLs, tokens and media contents are not logged. Disk admission/write/cleanup failures use the existing failure contract without switching to Direct or RAM. The download's read timeout and the SDK request timeout remain request-level limits, not total transfer wall-clock deadlines.

## Transcription and provider timestamps

Original source text is optional metadata context: YouTube `snippet.title`, Instagram `caption`, and Clockworks TikTok `text`. It travels separately from the prepared-source artifact and user-editable project title. Primary and family-repair prompts receive the same JSON-encoded source context and explicitly distinguish the creator's title/caption from observed audiovisual evidence. Local-download rollback retains its prior behavior and may have no source text.

Scene boundaries follow actual observable shots; framework stages follow changes in information, relationships, questions, tension, or payoff without a fixed stage count. `integratedInterpretation` explains a concrete observation or quote, its mechanism, a plausible viewer effect, and a reusable principle instead of repeating `contentSummary`. Creator intent and viewer effects are interpretations, never measured retention claims. `videoSummary.content` remains factual, `flow` describes functional progression, and the three summary lines cover subject/value, distinctive construction, and an evidence-grounded transferable principle. No result fields, model, thinking level, or retry limits change.

The same primary analysis request explicitly performs complete, verbatim speech transcription before scene/framework analysis. Short replies and repetitions remain; speaker changes, sentence boundaries and natural pauses define transcript segments. The concise Korean analysis instructions do not translate or summarize the original speech. This does not add a separate transcription API call.

Primary and family-repair responses use `startTime`/`endTime` strings in `MM:SS` format, with optional one-to-three fractional digits for millisecond boundaries. This applies to transcripts, scenes, framework stages and their video evidence. `reference_analysis_timestamps.py` converts a copy of those fields to numeric `startSec`/`endSec` before canonical validation, using `minutes * 60 + seconds`. Raw provider payloads remain in timecode form during repair; malformed timecodes produce a typed `timestamp_format` diagnostic through the existing bounded repair path. Numeric provider timestamps are not guessed or accepted as a fallback. Stored and downstream `reference_analysis.v3` contracts continue to use seconds.

## Removed execution

Project benchmark activity, fixture execution, gemini_direct_frontend_analysis normalizer/prompt, scene_timeline_builder, scene_transcript_sanitizer and persistent project source-video asset production are removed.

Stored historical benchmark data may still be read by template/generation. This is distinct from producing new project benchmark results.

Authoritative contracts: [Workflow Signals](../generated/workflow-signals.md), [AI Backend Contracts](ai-backend-contracts.md).
