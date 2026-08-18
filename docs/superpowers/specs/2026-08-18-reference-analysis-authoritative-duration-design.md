# Reference Analysis Authoritative Duration Design

Status: approved design for task `20260818110641-5b82ea` (`BUKAE_DESIGN_APPROVED`)

This document is the validated cross-repository design only. It does not implement product code, change a database, or request Main review.

## Decision summary

Reference analysis must use the duration acquired for the exact source path that feeds analysis. Acquisition is source-specific and is unified only after acquisition into one required seconds value:

- YouTube: use the existing metadata-only `yt-dlp --dump-single-json --no-playlist --skip-download <url>` path. Keep the direct YouTube URL as the Gemini input. Do not download YouTube and do not use `ffprobe` for YouTube duration.
- Instagram/TikTok: download the exact media selected for analysis, then use `ffprobe` on that local media.
- The resulting numeric value is `durationSec`. `actualVideoDurationSec` is the cross-repository semantic name for that same value. They are not two independently authoritative durations. If both names appear at a boundary, they must be equal; a mismatch is fatal.

The value is passed unchanged into the AI generation prompt and canonical validation, then propagated unchanged through Backend persistence and Frontend report/PDF display. No layer may derive a replacement duration from a URL, embed, player, UI, or rounded display value.

## Non-negotiable invariant

For every timestamp-bearing transcript segment, framework stage, and style/observation record:

```text
0 <= startSec < endSec <= durationSec
```

The interval must match the actual referenced content in the source media. A result violating the invariant is invalid and must not be completed, persisted as canonical, or displayed as canonical.

The following are explicitly not corrective policies:

- clamping an endpoint;
- scaling timestamps to another duration;
- truncating the tail;
- dropping invalid segments, observations, or references;
- synthetic redistribution or repartitioning;
- UI-only concealment, rounding, filtering, or relabeling.

## Current evidence and source-specific acquisition

### YouTube production path

Current AI symbols and evidence:

- `prepare_benchmark_source` / `_prepare_benchmark_source_unlimited` — `src/platform/benchmark/source_materializer.py:72-146`
- `_probe_direct_video_metadata` — `src/platform/benchmark/source_materializer.py:585-614`
- `_duration_from_metadata` — `src/platform/benchmark/source_materializer.py:617-621`
- `GeminiVideoInputCandidateBuilder.build` — `src/platform/benchmark/gemini_video_inputs.py:23-79`
- `GeminiVideoPartFactory._file_data_video_part` — `src/platform/benchmark/gemini_video_inputs.py:99-130`
- `GeminiDirectBenchmarkAnalysisEngine._run_reference_single_call` — `src/platform/benchmark/engines/gemini_direct_engine.py:310-363`

The metadata-only command is exactly:

```text
yt-dlp --dump-single-json --no-playlist --skip-download <source-url>
```

The JSON `duration` becomes `PreparedBenchmarkSource.duration_sec`, and the YouTube URL is the first Gemini candidate when `gemini_youtube_url_input_enabled` is enabled. Gemini receives `FileData(file_uri=<YouTube URL>)` for the direct analysis path.

The source materializer has a generic optional local branch gated by source-asset/Supabase settings (`src/platform/benchmark/source_materializer.py:174-184`). That capability is not the approved production YouTube Reference path. It must not be selected, enabled, or expanded to obtain YouTube duration for this design. The production contract is metadata-only duration plus direct YouTube URL input.

### Instagram/TikTok production path

Current AI symbols and evidence:

- `requires_local_video_upload` — `src/platform/benchmark/source_materializer.py:164-171`
- `build_gallery_dl_command` / `build_yt_dlp_download_command` — `src/platform/benchmark/source_materializer.py:187-235`
- `_download_local_video_source` — `src/platform/benchmark/source_materializer.py:238-334`
- `_probe_local_video_duration_sec` — `src/platform/benchmark/source_materializer.py:647-682`
- downloaded `PreparedBenchmarkSource` construction — `src/platform/benchmark/source_materializer.py:116-142`

Instagram/TikTok are local-media paths. After the selected downloader produces the exact media file, `ffprobe` reads `format=duration`; that value becomes the unified `PreparedBenchmarkSource.duration_sec`. A downloader or `ffprobe` failure is a source/metadata failure, not a reason to use a URL-derived or UI-derived duration.

### Existing AI lifecycle gap

Reference V1 prepares the source and passes the prepared media to `_run_reference_single_call`, but it does not pass `prepared_source.duration_sec` into the prompt or `build_reference_analysis_result` (`src/platform/benchmark/engines/gemini_direct_engine.py:224-363`). `REFERENCE_ANALYSIS_PROMPT` requests exact timestamps but does not state the authoritative duration (`src/platform/benchmark/prompts/reference_analysis_prompt.py:6-18`). Its schema declares numeric fields without a dynamic upper bound (`src/platform/benchmark/prompts/reference_analysis_prompt.py:21-68`).

Reference V1 also bypasses the ordinary benchmark duration-aware scene finalizer and directly canonicalizes the response (`src/platform/benchmark/engines/gemini_direct_engine.py:125-151,224-285`). The current Reference validator does not receive a duration: transcript segments only check ordering, framework stages only check ordering, and observations only check finite numeric fields (`src/platform/reference_intelligence/contracts.py:489-600`). This is the identified cause of model output such as 1:56–2:01 for a source that is 1:24–1:25.

## Components and responsibilities

| Boundary | Responsibility | Required behavior | Forbidden behavior |
| --- | --- | --- | --- |
| AI source acquisition | Acquire source-specific duration | YouTube metadata-only yt-dlp; Instagram/TikTok exact downloaded media + ffprobe; produce one `durationSec` | YouTube download/ffprobe; URL/player/UI duration fallback |
| AI generation | Ground output in actual media timeline | Include `durationSec` in the prompt in seconds; require every range to satisfy the invariant and match observed content | Generate against a target/assumed duration; synthetic timestamps |
| AI canonical validation | Prevent invalid AI result from crossing the activity boundary | Validate every transcript/framework/observation range, strict `startSec < endSec`, and `endSec <= durationSec` | Clamping, truncation, dropping, repartitioning, accepting overflow |
| Backend persistence/completion | Own the completion gate and unchanged source fact | Persist the authoritative duration and reject invalid/missing/mismatched results before completion or canonical persistence | Treat Gemini success as sufficient; persist partial result; repair overflow |
| Frontend mapper/display/report/PDF | Consume the validated contract unchanged | Preserve seconds and duration; render/report/PDF only validated canonical data; surface invalid state | Clamp, round for storage, filter invalid content, hide overflow, derive duration from UI |

## Data flow and contract

1. Backend submits the source/platform context to AI.
2. AI acquires the source-specific duration:
   - YouTube: metadata-only yt-dlp `duration` and direct URL Gemini input.
   - Instagram/TikTok: exact downloaded local file and ffprobe `format.duration`.
3. AI creates one required `durationSec` value. The value is positive, finite, in seconds, and is the same semantic value called `actualVideoDurationSec` at the cross-repository invariant boundary.
4. AI builds the Reference prompt with an explicit duration statement, for example: `Authoritative actual video duration: 84.500 seconds. Use seconds only.` The prompt requires grounded content and forbids timestamps outside the source timeline.
5. Gemini returns transcript segments, framework stages, and observations with seconds fields.
6. AI canonical validation checks every timestamp-bearing record against the exact `durationSec`, checks strict ordering/identity contracts, and verifies framework references existing transcript IDs. Semantic content grounding remains an AI generation contract; missing or unresolved references fail closed.
7. Only a fully valid canonical result crosses the AI activity boundary. `durationSec` is propagated unchanged; no second duration is calculated.
8. Backend validates the same invariant and duration equality before completion and persistence. An invalid result is rejected and no canonical partial result is stored.
9. Frontend receives the validated result and duration, preserves raw seconds for display/seek/report/PDF, and renders no canonical report/PDF for invalid data.

If both `durationSec` and `actualVideoDurationSec` are transported, equality is required at the boundary. The system must not choose one silently when they differ.

## Error behavior

### Source acquisition

- YouTube yt-dlp metadata command failure, missing `duration`, invalid JSON, or timeout produces a metadata/source failure. There is no YouTube download fallback and no `ffprobe` fallback.
- Instagram/TikTok downloader failure, missing local media, or ffprobe failure produces a source/metadata failure.
- A source duration over the supported maximum remains a typed duration failure.
- A missing or non-finite duration never enters Gemini generation.

### AI generation and validation

- Generation must be duration-bound by the authoritative prompt input and actual source timeline.
- If generated output violates the invariant, AI returns a canonical contract failure. The invalid result cannot complete, persist, or display as canonical; no timestamp transformation or alternate generation policy is part of this design.

### Backend completion and persistence

- Backend rejects completion when duration is missing, duration names disagree, any range is out of bounds, any range is zero-length, or content references cannot be resolved.
- Rejection is fatal/no-partial for the canonical Reference result. Backend does not clamp, scale, truncate, drop, redistribute, or complete with a UI-safe projection.

### Frontend display and PDF

- Frontend schema/mapper rejects invalid or incomplete canonical data and surfaces the failure state.
- Report and PDF generation consume only validated canonical data. They do not correct, filter, omit, round for persistence, or conceal invalid timestamps.

## Validation and test design

The following focused tests are required when implementation is authorized:

| Area | Required cases |
| --- | --- |
| AI YouTube acquisition | Assert exact metadata-only yt-dlp arguments include `--dump-single-json`, `--no-playlist`, and `--skip-download`; assert direct mode and no YouTube local download/ffprobe path |
| AI Instagram/TikTok acquisition | Assert exact downloaded local media is passed to ffprobe and its duration becomes `durationSec` |
| AI prompt | Assert the generated Reference prompt contains the authoritative duration in seconds and the strict range/content-grounding rules |
| AI canonical validation | Exact-boundary `endSec == durationSec` passes; `endSec == durationSec + 0.001` fails for transcript, framework, and observation records; `startSec == endSec` fails; negative starts fail |
| AI generation lifecycle | An invariant violation returns terminal canonical contract failure and no canonical result |
| Backend completion | Missing/mismatched duration, transcript/stage/observation overflow, zero-length ranges, and unresolved content references reject completion and persistence |
| Frontend mapper/display/report/PDF | Valid fractional and exact-boundary seconds remain unchanged; invalid data surfaces an error; no clamp, scale, truncate, drop, redistribution, or UI-only correction occurs |

Existing evidence and test gaps are recorded in the peer advisor contexts. Current AI focused read-only tests passed before this design document was written: 61 tests across `tests.test_reference_analysis_single_call`, `tests.test_reference_intelligence`, `tests.test_benchmark_source_materializer`, `tests.test_generation_reference_captures`, and `tests.test_reference_transfer`. They do not yet cover the required 0.001 overflow cases.

## Exact repository responsibilities

### AI repository

Own source-specific duration acquisition, duration-aware prompt construction, canonical validation, typed failure behavior, and the AI-side no-partial gate. AI must keep YouTube metadata-only/direct URL behavior and must not add YouTube download/ffprobe for this design.

### Backend repository

Own the completion/persistence gate, unchanged duration propagation, canonical JSON/JSONB serialization, report/frame/PDF input contract, and fatal rejection of invalid or unresolved results. Backend must not accept an AI-success result that violates the invariant.

### Frontend repository

Own API schema/mapper propagation, validated display/seek behavior, report/PDF rendering, and invalid-state surfacing. Frontend must not derive or correct duration and must not conceal invalid records by filtering or rounding.

## Peer evidence

- AI advisor context: `/Users/phw/bukae-ai/.bukae-memory/cache/20260818110641-5b82ea/advisor-context.md`; canonical AI SHA `a6b4ccea7bc88911ba53b359c6294975c1711ca8`.
- Frontend advisor context: `/Users/phw/bukae_client/apps/bukae_analyze/.bukae-memory/cache/20260818110641-5b82ea/advisor-context.md`; canonical Frontend SHA `e4e955311ab4619c8ec851fa7273ab480b5887e6`. Evidence includes `referenceIntelligence.ts`, `referenceIntelligenceMapper`, `referenceReport.ts`, `ReferenceReportDocument.tsx`, embed behavior, and their focused tests.
- Backend advisor context: `/Users/phw/bukae-backend/.bukae-memory/cache/20260818110641-5b82ea/advisor-context.md`; canonical Backend SHA `8e32592ea07ee6c6954f1b568c0aa635d4897f8c`. Evidence includes `ReferenceAnalysisCanonicalResultValidator`, `ReferenceIntelligenceService`, persistence/JSONB mapping, `ReferenceGuideTemplateAssembler`, and focused tests.

## Scope and exclusions

In scope: the duration authority, source-specific acquisition, AI prompt and canonical validation contract, Backend completion/persistence contract, Frontend display/report/PDF propagation, failure semantics, and focused test requirements.

Excluded:

- all product-code implementation in this document-only change;
- YouTube downloading, YouTube local materialization, and YouTube ffprobe;
- duration derived from an embed, player, URL, UI, rounded label, or screenshot;
- timestamp correction by clamp, scale, truncation, dropping, redistribution, or concealment;
- a new provider/resolver, new report-capture source, or new frame materialization strategy;
- database migration or SQL execution;
- `plan.md` creation and Main review submission.

## Self-review

- No unresolved markers, open design choices, or implementation instructions are left as ambiguous decisions.
- YouTube metadata-only and Instagram/TikTok local-ffprobe paths are explicitly separated; no YouTube ffprobe/download is proposed.
- `durationSec` and `actualVideoDurationSec` are defined as one numeric source fact, with equality required if both names cross a boundary.
- The invariant covers transcript, framework, and observation timestamps and requires real-content grounding.
- Overflow behavior is canonical contract failure followed by fatal/no-partial rejection; no alternate generation policy, post-hoc fallback, or UI concealment is described.
- AI, Backend, and Frontend ownership and peer evidence paths are explicit.
- This commit is limited to the requested design document; no product code, `plan.md`, Main review, deploy, or production mutation is included.
