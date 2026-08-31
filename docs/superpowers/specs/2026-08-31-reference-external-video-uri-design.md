# Reference external video URI analysis design

**Status:** Approved design input
**Scope:** AI worker only; Instagram and TikTok reference analysis input transport
**Preserves:** the existing individual-reference analysis response contract

## Problem and evidence

The production worker is constrained to 512 MiB memory, with a 768 MiB
memory-plus-swap limit. A read-only production inspection on 2026-08-31 found
about 295 MiB in use while the worker was idle, no OOM kill, and no restart.
`/tmp/bukae-ai` is a 512 MiB tmpfs.

The current downloaded-video route writes an approximately 100 MiB source file
to that tmpfs and then calls `Path.read_bytes()` to build Gemini `inline_data`.
That makes at least a second approximately 100 MiB Python allocation while the
tmpfs file still exists. One such request leaves only about 17 MiB below the
RAM limit before SDK serialization and normal worker overhead; two or three
requests are not memory-safe.

## Goal and non-goals

The primary Instagram and TikTok path must allow three or more simultaneous
requests without holding video-sized media bytes in EC2 worker memory. The
existing analysis response shape, narratives, scenes, evidence, reports, and
Backend-facing contract remain unchanged.

This design does not change Backend, Frontend, database schema, permanent media
storage, or YouTube handling. It does not accept arbitrary user-provided URLs
as Gemini video inputs.

## Current and target flows

Current Instagram/TikTok flow:

```text
platform/Apify response -> EC2 tmpfs source.mp4 -> Path.read_bytes()
-> Gemini inline_data -> canonical analysis result
```

Target primary flow:

```text
trusted Apify response -> validated HTTPS video URI -> Gemini external URI part
-> canonical analysis result
```

The target removes EC2 local download, `Path.read_bytes()`, and `inline_data`
from Instagram and TikTok primary input candidates. YouTube keeps its existing
handling unchanged.

## Trusted external URI selection

Only HTTPS values from an already authenticated, trusted Apify response may
become an external video input. The code must retain the platform and selected
source-field name, but must not log the complete signed URL.

| Platform | Primary field | Secondary field | MIME |
| --- | --- | --- | --- |
| Instagram | Apify `videoUrl` | none | explicit `video/mp4` |
| TikTok | `videoMeta.downloadAddr` | `mediaUrls[0]` | explicit `video/mp4` |

TikTok uses the Apify-maintained Clockworks actor `GdWCkxBtKWOsKjdch`
(`clockworks/tiktok-scraper`) with the existing Apify token. Its exact input is
`postURLs` containing one source URL, `resultsPerPage: 1`,
`scrapeRelatedVideos: false`, `shouldDownloadVideos: true`,
`shouldDownloadCovers: false`, `shouldDownloadSlideshowImages: false`,
`shouldDownloadAvatars: false`, `shouldDownloadMusicCovers: false`,
`downloadSubtitlesOptions: "NEVER_DOWNLOAD_SUBTITLES"`,
`commentsPerPost: 0`, `topLevelCommentsPerPost: 0`,
`maxRepliesPerComment: 0`, and `videoKvStoreIdOrName: null`. Search, hashtag,
and profile inputs are omitted. `shouldDownloadVideos: true` creates the MP4 in
Apify's unnamed run Key-Value Store, not EC2; it is therefore not an EC2 tmpfs
or Python-memory download.

Do not infer the MIME type from a URI extension. Reject a missing, non-string,
blank, non-HTTPS, or untrusted-field value before Gemini invocation. A URL from
the original user request, a redirect discovered outside the approved response,
or any arbitrary URL is not eligible. For TikTok `downloadAddr`, parse and
allowlist the trusted Apify KVS store ID and record key without logging the URL.
After direct success, refresh failure, or Files fallback success/failure, delete
that record best-effort. Cleanup failure is observable without the URL; unnamed
KVS retention is the last safety net and its period must be confirmed from the
deployment account policy rather than assumed in code.

## Gemini input and failure policy

The normal path uses `generateContent` with `Part.from_uri` or the equivalent
supported SDK external-URI video part. It carries explicit `video/mp4` and does
not create a local file or inline byte payload.

Classify failures as follows:

1. **External URI acquisition failure:** no eligible trusted URI can be
   extracted. Surface the existing source/provider failure category; do not
   call Gemini with another URL.
2. **External URI analysis failure:** an eligible URI was submitted but Gemini
   cannot retrieve or analyze it. Re-run the Apify actor once to obtain a fresh
   URI, then retry external-URI analysis once.
3. **Exhausted external URI analysis failure:** enter the Files API fallback.
   Transport, parse, canonical-result, and unrelated infrastructure failures
   retain their current semantics and are not silently recategorized.

The retry count above is exactly one fresh-URI refresh and one external-URI
analysis retry. It is separate from result-quality correction policy.

## Files API fallback

Files API is the availability fallback only after the external-URI sequence is
exhausted. Its concurrency is one; direct-URI requests do not wait behind this
fallback queue.

The fallback may download to a task-local tmpfs file or use resumable upload,
but must never call `read_bytes()`. After upload completion it deletes the local
tmpfs file immediately, asks Gemini to analyze the Gemini File URI, and in a
`finally` block manually deletes the Gemini File. The provider's 48-hour file
expiry is a final safety net, not normal cleanup. Upload/download, completion,
analysis, and deletion failures must be separately observable without logging
the URI.

## Observability and privacy

Structured logs and metrics may include only: platform, `input_mode`
(`external_uri` or `files_api_fallback`), selected field name, refresh/retry
ordinal, fallback use, latency, and media size. They must not include signed
URLs, full provider payloads, video bytes, request headers, or cookies.

HTTPS validation, trusted-field selection, short-lived provider URI use, and
best-effort provider-file deletion are required privacy controls. Neither route
creates a new permanent object-store copy.

## Rollout and rollback

Introduce platform-specific feature flags so Instagram and TikTok can be
enabled independently. Observe URI success/fallback/error rates and worker
memory before enabling both.

Rollback may re-enable the existing local path only with local video processing
forced to concurrency one, to prevent OOM. It does not change YouTube or the
analysis output contract.

## Test plan and acceptance criteria

Add tests for:

- Instagram `videoUrl`; TikTok `videoMeta.downloadAddr` then `mediaUrls[0]`
  precedence; explicit `video/mp4`; HTTPS rejection; and missing-field failure.
- Gemini candidate/request creation uses an external URI part and produces no
  Instagram/TikTok `inline_data` or `Path.read_bytes()` path.
- one URI refresh plus one retry, followed by Files API fallback; fallback
  serialization; immediate local cleanup; and `finally` provider-file cleanup.
- provider-stub integration of URI and Files API modes without real URLs.
- no regression to the existing canonical analysis response contract.
- real Instagram and TikTok smoke samples.
- three concurrent direct-URI requests with no tmpfs growth attributable to
  source video files and container memory remaining in an agreed safe range.
- fallback cleanup and the direct-URI path's freedom from fallback queue delay.

The implementation is acceptable only when primary Instagram/TikTok requests
do not download video bytes to EC2, do not call `Path.read_bytes()`, retain the
current analysis response contract, and leave no local or Gemini File artifact
after fallback completion. Any ambiguous provider failure classification,
placeholder, TODO, or scope expansion requires design review before release.

## Decisions and risks

The key decision is to trust only platform-specific Apify output fields, rather
than user URLs, and to prefer Gemini external URI input. The principal risk is
that provider-signed URIs may expire or be inaccessible to Gemini; the bounded
refresh and serialized Files API fallback address that risk without restoring
unbounded local-memory behavior. Provider Files API retention and external URI
access must be verified in staging smoke tests before rollout.
