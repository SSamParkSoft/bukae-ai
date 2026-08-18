# Reference Analysis Authoritative Duration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make source-specific authoritative duration a required, unchanged contract from acquisition through AI generation/validation, Backend completion/persistence, and Frontend display/report/PDF, so no timestamp outside the actual video timeline can complete or persist.

**Architecture:** AI acquires YouTube duration with metadata-only `yt-dlp --dump-single-json --no-playlist --skip-download` while Gemini receives the direct YouTube URL; Instagram/TikTok use exact downloaded local media and `ffprobe`. AI passes one seconds value named `durationSec` as activity metadata; Backend persists the existing `duration_sec` value and exposes it only at the top level of the existing response envelope; Frontend validates and displays that value without deriving or correcting it. Every timestamp-bearing transcript segment, framework stage, and observation is checked at each contract boundary with `0 <= startSec < endSec <= durationSec` and real-content references.

**Tech Stack:** Python 3.11, `unittest`, Gemini Python SDK, `yt-dlp`, `gallery-dl`, `ffprobe`, Java/Spring Boot, Temporal Java SDK, PostgreSQL JSONB, TypeScript, Zod, React, pnpm/Vitest.

## Global Constraints

- YouTube duration MUST use existing metadata-only `yt-dlp --dump-single-json --no-playlist --skip-download`; direct YouTube URL remains the Gemini input; no YouTube download or `ffprobe`.
- Instagram/TikTok duration MUST come from the exact downloaded local media via `ffprobe`.
- Acquisition MUST unify into one required seconds value `durationSec`; `actualVideoDurationSec` is its semantic cross-repository name, not a second authority.
- Every timestamp-bearing record MUST satisfy `0 <= startSec < endSec <= durationSec` and match the actual referenced content.
- Invalid, missing, mismatched, unresolved, or out-of-range data MUST fail canonically and MUST NOT complete, persist, or display as canonical.
- Timestamp clamping, scaling, truncating, dropping, synthetic redistribution, UI-only concealment, and any duration derived from URL/embed/player/UI are forbidden. Source-duration `ROUND_DOWN` normalization is the sole allowed representation step.
- No new generation retry or alternate generation policy is part of this change.
- Reuse existing `reference_analyses.duration_sec numeric(8,3)`, `result_payload jsonb`, and `timecodes jsonb`; no SQL migration is included.
- AI is the sole normalization owner for Reference V1: after shared source preparation, normalize the Reference-local raw duration with decimal `ROUND_DOWN` to exactly three fractional seconds before the AI activity boundary; `84.1239` becomes `84.123`, `180.0009` becomes `180.000`, and `180.001` remains `180.001` and is then rejected for exceeding `180.000`. Backend never rounds or floors; it accepts only already-canonical scale-three values and rejects noncanonical payloads. Ordinary benchmark duration behavior remains unchanged.
- Preserve the existing `reference-analysis-response.v1` status envelope. `durationSec` is top-level only: `null` for `QUEUED`/`METADATA_PENDING`; non-null for `ANALYZING`/`PERSISTING`/`COMPLETED`; `FAILED`/`EXPIRED` is `null` before authorization and preserves the authorized value after authorization. History DTOs continue omitting duration.
- Map internal `ReferenceFailure.DURATION_CONTRACT_INVALID` to public `REFERENCE_DURATION_CONTRACT_INVALID` in the HTTP-200 terminal envelope with `retryable=false`. Synchronous request/source validation remains HTTP 400 `ErrorResponse`/`C001`; it is not a duration-contract terminal result.
- Authorization before metadata completes without charge/reservation; a duration-contract failure after authorization refunds exactly once and commits no credit. This plan does not claim an uncharged post-authorization failure.
- Do not modify, commit, push, deploy, or mutate production data outside the files assigned to the implementation slice.

---

## File and interface map

### AI slice

- Modify `src/platform/benchmark/source_materializer.py:72-146,164-184,585-682` only to make the approved YouTube metadata-only branch explicit and retain exact local-media ffprobe for Instagram/TikTok; keep shared `PreparedBenchmarkSource.duration_sec` as its existing float contract.
- Modify `src/platform/benchmark/prompts/reference_analysis_prompt.py:6-68` to add `build_reference_analysis_prompt(*, duration_sec: Decimal) -> str` and format only the already scale-three Decimal.
- Modify `src/platform/reference_intelligence/contracts.py:489-600` so `build_reference_analysis_result(stored_result: dict[str, Any], *, reference_analysis_id: str, source_id: str, duration_sec: Decimal) -> dict[str, Any]` validates every range without embedding a duplicate duration in the nested result.
- Modify `src/platform/benchmark/engines/base.py:47-75` so `BenchmarkAnalysisEngineResult.to_runtime_payload()` carries the Reference `durationSec` as activity-level metadata alongside the nested result.
- Modify `src/platform/benchmark/engines/gemini_direct_engine.py:224-363` to create a Reference-local `canonical_reference_duration_sec: Decimal` exactly once from `prepared_source.duration_sec`, then pass only that Decimal into the prompt and canonical validator; no shared-source or post-generation timestamp transformation.
- Modify `src/platform/activities/reference_intelligence_activities.py:234-260` to revalidate stored results with the required duration and return it in the activity result.
- Test `tests/test_benchmark_source_materializer.py`, `tests/test_reference_analysis_single_call.py`, and `tests/test_reference_intelligence.py`.

### Backend slice

- Modify `api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceMetadataPayload.java` and `ReferenceIntelligenceTemporalContract.java` to require the unchanged `durationSec` contract.
- Modify `api-server/src/main/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidator.java` and `ReferenceIntelligenceService.java` (`validateDurationAndTimecodes`, `persistIndividualResultOutcome`) to validate all ranges and gate completion/persistence.
- Modify `api-server/src/main/java/com/java/bukae/project/entity/ReferenceFailure.java` and `api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java` to use internal `DURATION_CONTRACT_INVALID` and map it to public `REFERENCE_DURATION_CONTRACT_INVALID` with `retryable=false`.
- Modify `api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisFailureResponse.java` for the existing public `code`, `message`, and `retryable` failure fields.
- Modify `api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisTemporalActivitiesImpl.java` (`authorizeReferenceAnalysis`, `persistReferenceAnalysisResult`) and `ReferenceAnalysisPipelineWorkflowImpl.java` to carry the duration and reject invalid completion.
- Modify `api-server/src/main/java/com/java/bukae/project/entity/ReferenceAnalysis.java` and `api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java` to reuse `duration_sec`/`durationSec`; do not add a second database column.
- Modify `api-server/src/main/java/com/java/bukae/project/service/ReferenceResultPublicMapper.java`, `ReferenceGuideGenerationService.java`, and `ReferenceGuideTemplateAssembler.java` (`assemble(UUID, ReferenceAnalysis)`) to pass validated duration/ranges unchanged and reject invalid input.
- Test `api-server/src/test/java/com/java/bukae/project/service/ReferenceIntelligenceServiceTest.java`, `ReferenceAnalysisCanonicalResultValidatorTest.java`, `ReferenceGuideTemplateAssemblerTest.java`, `api-server/src/test/java/com/java/bukae/project/workflow/ReferenceTemporalActivitiesTest.java`, `api-server/src/test/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisPipelineWorkflowTest.java`, `api-server/src/test/java/com/java/bukae/project/controller/ReferenceIntelligenceControllerTest.java`, and `api-server/src/test/java/com/java/bukae/project/persistence/ReferenceIntelligenceMigrationPostgresTest.java`.
- Database reference only: `/Users/phw/bukae-backend/ops/database/2026-07-30-reference-intelligence-schema.sql:18-49`; no SQL execution or schema migration.

### Frontend slice

- Modify `/Users/phw/bukae_client/apps/bukae_analyze/lib/types/api/referenceIntelligence.ts` (`ReferenceObservationSchema`, `ReferenceTranscriptSegmentSchema`, `ReferenceFrameworkStageSchema`, `ReferenceAnalysisResultSchema`, `ReferenceAnalysisResponseSchema`, existing `ReferenceHistoryItemSchema`, existing `ReferenceAnalysisFailureSchema`) and `/Users/phw/bukae_client/apps/bukae_analyze/lib/types/domain/referenceIntelligence.ts` (`ReferenceHistoryItem`) so detail `ReferenceAnalysisResponseSchema.durationSec` is the only public duration field, history is a separate strict schema containing exactly `referenceAnalysisId`, `sourceId`, nullable `title`, `platform`, `platformVideoId`, `status`, `createdAt`, `updatedAt`, and `categoryIds`, terminal failure extends the existing closed enum with the exact public code and `retryable=false`, and nested `ReferenceAnalysisResultSchema` has no duration field and fails invalid ranges/references.
- Modify `/Users/phw/bukae_client/apps/bukae_analyze/lib/services/mappers/referenceIntelligenceMapper.ts` (`mapIndividualReferenceResult`, `mapReferenceAnalysis`) to carry `durationSec` without deriving `actualVideoDurationSec`.
- Modify `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/embed.ts` (`formatTimecode`, `getTimestampNavigation`) and `ui/ReferenceEmbed.tsx` (`ReferenceTimecode`) to preserve raw seconds and reject invalid input.
- Modify `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/referenceReport.ts` (`validateReferenceReportInput`, `buildReferenceReportSections`, `formatReferenceTime`) to fail before filtering/formatting invalid data.
- Modify `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/referenceReportPdf.tsx` (`createReferenceReportBlob`, `ReferenceReportError`), `ui/ReferenceReportDocument.tsx`, and `ui/ReferenceActionSidebar.tsx` (`startReportGeneration`, `ReportPanel`) so invalid data produces an explicit error and no PDF Blob/rendered canonical report.
- Test `lib/services/referenceIntelligence.test.ts`, `lib/services/mappers/referenceIntelligenceMapper.test.ts`, `features/referenceIntelligence/lib/embed.test.ts`, `referenceReport.test.ts`, `referenceReportPdf.test.tsx`, `ReferenceIndividualView.test.ts`, and `ReferenceIntelligencePage.test.ts`; include independent detail-with-duration, history-without-duration, and failure-enum/UI mapping cases.

## Task 1: AI source duration, prompt, and canonical validator

**Files:**
- Modify: `src/platform/benchmark/source_materializer.py:72-146,164-184,585-682`
- Modify: `src/platform/benchmark/prompts/reference_analysis_prompt.py:6-68`
- Modify: `src/platform/reference_intelligence/contracts.py:489-600`
- Modify: `src/platform/benchmark/engines/base.py:47-75`
- Modify: `src/platform/benchmark/engines/gemini_direct_engine.py:224-363`
- Modify: `src/platform/activities/reference_intelligence_activities.py:234-260`
- Test: `tests/test_benchmark_source_materializer.py`, `tests/test_reference_analysis_single_call.py`, `tests/test_reference_intelligence.py`

**Interfaces:**
- Consumes: shared `PreparedBenchmarkSource.duration_sec: float | None` with its existing acquisition and serialization behavior.
- Produces: `build_reference_analysis_prompt(*, duration_sec: Decimal) -> str`; `build_reference_analysis_result(stored_result: dict[str, Any], *, reference_analysis_id: str, source_id: str, duration_sec: Decimal) -> dict[str, Any]`; activity payload `{"durationSec": number, "result": dict[str, Any]}` with no nested `result["durationSec"]`. Before JSON encoding, assert `Decimal(str(encoded_duration_sec)) == canonical_duration`; do not apply a second rounding step.

- [ ] **Step 1 (3 min): Write the failing source-specific acquisition tests.**

```python
def test_youtube_is_metadata_only_even_when_asset_storage_is_configured(self):
    metadata = {"duration": 84.5}
    with patch("src.platform.benchmark.source_materializer.is_supabase_storage_configured", return_value=True), \
         patch("src.platform.benchmark.source_materializer.settings.benchmark_source_video_asset_enabled", True), \
         patch("src.platform.benchmark.source_materializer.subprocess.run") as run, \
         patch("src.platform.benchmark.source_materializer._download_local_video_source") as download:
        run.return_value = SimpleNamespace(stdout=json.dumps(metadata))
        prepared = prepare_benchmark_source(
            source_url="https://www.youtube.com/watch?v=abc123",
            platform_type="YOUTUBE",
            project_id="p",
            benchmark_submission_id="s",
        )
    self.assertEqual(prepared.mode, "direct-url")
    self.assertEqual(prepared.duration_sec, 84.5)
    self.assertEqual(run.call_args.args[0][:5], ["yt-dlp", "--dump-single-json", "--no-playlist", "--skip-download", "https://www.youtube.com/watch?v=abc123"])
    download.assert_not_called()

def test_instagram_local_duration_comes_from_ffprobe(self):
    with tempfile.TemporaryDirectory() as temp_dir:
        local_path = Path(temp_dir) / "source.mp4"
        local_path.write_bytes(b"fixture")
        with patch("src.platform.benchmark.source_materializer._download_local_video_source") as download, \
             patch("src.platform.benchmark.source_materializer._find_downloaded_video", return_value=local_path), \
             patch("src.platform.benchmark.source_materializer._probe_local_video_duration_sec", return_value=12.25) as ffprobe:
            prepared = prepare_benchmark_source(
                source_url="https://www.instagram.com/reel/demo/",
                platform_type="INSTAGRAM",
                project_id="p",
                benchmark_submission_id="s",
            )
    download.assert_called_once()
    ffprobe.assert_called_once_with(local_path)
    self.assertEqual(prepared.mode, "downloaded-video")
    self.assertEqual(prepared.duration_sec, 12.25)
```

- [ ] **Step 2 (2 min): Run the source tests to verify the new tests fail.**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_source_materializer
```

Expected: FAIL because the current generic Supabase-enabled branch can select a downloaded-video path for a YouTube URL, and no test currently locks direct metadata-only mode.

- [ ] **Step 3 (4 min): Make the production YouTube branch explicit without changing Instagram/TikTok acquisition.**

Add the source check before the generic asset/Supabase gates:

```python
def _is_youtube_source(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return platform == "YOUTUBE" or host == "youtube.com" or host.endswith(".youtube.com") or host in {"youtu.be", "www.youtu.be"}


def _should_materialize_local_source(*, source_url: str, platform_type: str) -> bool:
    if _is_youtube_source(source_url=source_url, platform_type=platform_type):
        return False
    if requires_local_video_upload(source_url=source_url, platform_type=platform_type):
        return True
    if not bool(settings.benchmark_source_video_asset_enabled):
        return False
    if not is_supabase_storage_configured():
        return False
    return urlparse(str(source_url or "").strip()).scheme.lower() in {"http", "https"}
```

Keep `_probe_direct_video_metadata` exactly metadata-only for YouTube and keep `_probe_local_video_duration_sec` only on the downloaded local path.

Keep `PreparedBenchmarkSource.duration_sec` as the existing float and keep both source-specific acquisition results unchanged for ordinary benchmark consumers. Add this utility to `source_materializer.py`, but call it only from the Reference single-call boundary in Step 8:

```python
def normalize_duration_sec(raw_duration: object) -> Decimal:
    try:
        raw = Decimal(str(raw_duration))
    except (InvalidOperation, ValueError):
        raise ReferenceIntelligenceContractError("durationSec is not a decimal")
    if not raw.is_finite() or raw <= 0:
        raise ReferenceIntelligenceContractError("durationSec must be finite and positive")
    canonical = raw.quantize(Decimal("0.001"), rounding=ROUND_DOWN)
    if canonical <= 0 or canonical > Decimal("180.000"):
        raise ReferenceIntelligenceContractError("durationSec must be in (0, 180.000]")
    return canonical
```

- [ ] **Step 4 (3 min): Run the source tests to verify the acquisition slice passes.**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_source_materializer
```

Expected: PASS; YouTube asserts `mode == "direct-url"`, the command contains `--skip-download`, `download` and `ffprobe` are not invoked, and Instagram/TikTok local duration tests remain green.

- [ ] **Step 5 (3 min): Write failing prompt and canonical range tests.**

```python
def test_reference_prompt_contains_authoritative_duration(self):
    prompt = build_reference_analysis_prompt(duration_sec=Decimal("84.500"))
    self.assertIn("84.500 seconds", prompt)
    self.assertIn("0 <= startSec < endSec <= 84.500", prompt)

def test_duration_normalization_uses_decimal_round_down(self):
    self.assertEqual(normalize_duration_sec(84.1239), Decimal("84.123"))
    self.assertEqual(normalize_duration_sec(180.0009), Decimal("180.000"))
    with self.assertRaises(ReferenceIntelligenceContractError):
        normalize_duration_sec(180.001)

def test_activity_json_duration_round_trips_to_same_decimal(self):
    self.assertEqual(Decimal(str(duration_sec_to_json_number(Decimal("84.123")))), Decimal("84.123"))
    self.assertEqual(Decimal(str(duration_sec_to_json_number(Decimal("180.000")))), Decimal("180.000"))

def test_non_reference_source_asset_keeps_existing_float_duration_contract(self):
    prepared = PreparedBenchmarkSource(
        mode="downloaded-video", file_uri="file:///tmp/ordinary-source.mp4", mime_type="video/mp4",
        duration_sec=84.1239, local_path=Path("/tmp/ordinary-source.mp4"),
    )
    with patch("src.platform.benchmark.source_video_assets.is_supabase_storage_configured", return_value=True), \
         patch("src.platform.benchmark.source_video_assets._prepare_source_video_upload_paths", return_value={"source": Path("/tmp/source.webm"), "muted_ocr": Path("/tmp/muted.webm")}), \
         patch("src.platform.benchmark.source_video_assets.upload_file_to_supabase_storage") as upload, \
         patch("src.platform.benchmark.source_video_assets._file_size_bytes", return_value=1):
        upload.side_effect = [SimpleNamespace(signed_url="https://example.test/source", storage_key="source", bucket="b"), SimpleNamespace(signed_url="https://example.test/muted", storage_key="muted", bucket="b")]
        asset = create_benchmark_source_video_asset(prepared_source=prepared, project_id="p", user_id="u", benchmark_submission_id="s")
    self.assertIsInstance(asset.duration_sec, float)
    self.assertEqual(asset.duration_sec, 84.1239)

def test_reference_result_accepts_exact_duration_boundary(self):
    result = build_reference_analysis_result(
        _payload_with_ranges(end_sec=84.500),
        reference_analysis_id=REFERENCE_ANALYSIS_ID,
        source_id=SOURCE_ID,
        duration_sec=Decimal("84.500"),
    )
    self.assertEqual(result["transcriptSegments"][0]["endSec"], 84.5)

def test_reference_result_rejects_point_one_millisecond_overflow(self):
    with self.assertRaises(ReferenceIntelligenceContractError):
        build_reference_analysis_result(
            _payload_with_ranges(end_sec=84.501),
            reference_analysis_id=REFERENCE_ANALYSIS_ID,
            source_id=SOURCE_ID,
            duration_sec=Decimal("84.500"),
        )

def _payload_with_ranges(*, end_sec: float) -> dict:
    payload = deepcopy(_payload())
    payload["transcriptSegments"][0]["endSec"] = end_sec
    payload["frameworkStages"][0]["endSec"] = end_sec
    for observation in payload["frameworkStages"][0]["style"].values():
        observation[0]["endSec"] = end_sec
    return payload
```

Add the same `84.501` and exact-boundary cases for transcript segments, framework stages, and each non-empty style observation. Also assert `startSec == endSec` and negative starts fail.

- [ ] **Step 6 (2 min): Run the prompt/contract tests to verify the expected failures.**

Run:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence
```

Expected: FAIL because `build_reference_analysis_prompt` and the `duration_sec` parameter do not exist and the current canonical validator accepts over-duration transcript/stage/observation values.

- [ ] **Step 7 (5 min): Add the duration-aware prompt builder and strict range helper.**

```python
def build_reference_analysis_prompt(*, duration_sec: Decimal) -> str:
    duration = _require_canonical_duration(duration_sec)
    return (
        REFERENCE_ANALYSIS_PROMPT
        + "\n\n"
        + f"Authoritative actual video duration: {duration:.3f} seconds.\n"
        + f"Every timestamp must satisfy 0 <= startSec < endSec <= {duration:.3f}.\n"
        + "Use seconds only, ground every interval in the supplied video, and do not invent or repair timestamps."
    )


def _strict_range(start: Any, end: Any, *, field: str, duration_sec: Decimal) -> tuple[Decimal, Decimal]:
    start_number = _finite_decimal(start, f"{field}.startSec")
    end_number = _finite_decimal(end, f"{field}.endSec")
    if start_number < 0 or not start_number < end_number or end_number > duration_sec:
        raise ReferenceIntelligenceContractError(
            f"{field} must satisfy 0 <= startSec < endSec <= {duration_sec}"
        )
    return start_number, end_number
```

Thread `duration_sec` through `_canonical_transcript_segments`, framework-stage normalization, `_canonical_style`, and `_canonical_observations`; preserve existing ID/order/reference checks. Keep `durationSec` out of the nested canonical result because Backend's v1 public response carries it top-level only; the activity payload is the single transport boundary that carries `durationSec` beside `result`.

Import the single `normalize_duration_sec` helper from `source_materializer.py`; prompt construction, canonical range validation, and activity serialization consume its returned `Decimal` and never normalize again.

- [ ] **Step 8 (4 min): Thread duration through Reference generation and activity serialization.**

```python
# _run_reference_single_call
raw_duration_sec = prepared_source.duration_sec
if raw_duration_sec is None:
    raise GeminiDirectAnalysisResponseError("reference source duration is unavailable")
canonical_reference_duration_sec = normalize_duration_sec(raw_duration_sec)
duration_sec = canonical_reference_duration_sec
prompt = build_reference_analysis_prompt(duration_sec=duration_sec)
contents = types.Content(parts=[video_part, types.Part(text=prompt)])
response = client.models.generate_content(model=model_name, contents=contents, config=config)
payload = self._parse_response_payload(response)
canonical = build_reference_analysis_result(
    payload,
    reference_analysis_id=context.reference_analysis_id,
    source_id=context.source_id,
    duration_sec=duration_sec,
)
```

Add canonical `durationSec` to `BenchmarkAnalysisEngineResult.to_runtime_payload()` as activity-level JSON metadata without recalculating it. The serializer emits a numeric JSON value and immediately verifies `Decimal(str(encoded_duration_sec)) == canonical_reference_duration_sec`; the focused AI test covers `84.123` and `180.000` round-trips. In `analyze_individual_reference`, require the same canonical Decimal when revalidating a stored result and include it beside (not inside) the nested activity result. A missing, non-finite, non-positive, over-180, or mismatched duration raises the existing typed Reference contract failure. Ordinary benchmark consumers continue receiving their existing float `PreparedBenchmarkSource.duration_sec` and serialization.

The only Decimal-to-JSON-number boundary is:

```python
def duration_sec_to_json_number(duration_sec: Decimal) -> float:
    encoded_duration_sec = float(duration_sec)
    if Decimal(str(encoded_duration_sec)) != duration_sec:
        raise ReferenceIntelligenceContractError("durationSec JSON serialization changed the canonical value")
    return encoded_duration_sec
```

- [ ] **Step 9 (4 min): Run the AI focused suite and commit the vertical slice.**

Run:

```bash
./venv/bin/python -m unittest \
  tests.test_benchmark_source_materializer \
  tests.test_reference_analysis_single_call \
  tests.test_reference_intelligence
```

Expected: PASS, including unchanged ordinary benchmark float source/asset serialization, YouTube metadata-only, Instagram/TikTok local ffprobe, Reference-only Decimal normalization, prompt duration, numeric JSON `84.123`/`180.000` Decimal round-trip, exact-boundary pass, 0.001 overflow failure, and no canonical result on invalid ranges.

Commit in the AI repository:

```bash
git add src/platform/benchmark/source_materializer.py \
  src/platform/benchmark/prompts/reference_analysis_prompt.py \
  src/platform/reference_intelligence/contracts.py \
  src/platform/benchmark/engines/base.py \
  src/platform/benchmark/engines/gemini_direct_engine.py \
  src/platform/activities/reference_intelligence_activities.py \
  tests/test_benchmark_source_materializer.py \
  tests/test_reference_analysis_single_call.py \
  tests/test_reference_intelligence.py
git commit -m "feat: enforce authoritative reference duration in AI"
```

## Task 2: Backend unchanged duration transport, completion, and persistence gate

**Files:**
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceMetadataPayload.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceIntelligenceTemporalContract.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidator.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceIntelligenceService.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisTemporalActivitiesImpl.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisPipelineWorkflowImpl.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/entity/ReferenceAnalysis.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceResultPublicMapper.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideGenerationService.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideTemplateAssembler.java`
- Test: the seven exact Backend test files listed in the File and interface map.

**Interfaces:**
- Consumes: AI activity `durationSec` and canonical transcript/framework/observation ranges.
- Produces: existing persistence `ReferenceAnalysis.duration_sec`, the existing `reference-analysis-response.v1` envelope with top-level `durationSec`, and a completion gate that rejects before `markPersisting`/`complete`/`save`; post-authorization duration failure refunds exactly once.

- [ ] **Step 1 (3 min): Write failing Backend validator tests for exact-boundary and 0.001 overflow.**

```java
private Map<String, Object> referenceResultWithTranscriptEnd(BigDecimal endSec) {
    Map<String, Object> segment = new HashMap<>(Map.of("id", "t1", "startSec", BigDecimal.ZERO, "endSec", endSec, "text", "observed"));
    Map<String, Object> stage = new HashMap<>(Map.of("id", "s1", "startSec", BigDecimal.ZERO, "endSec", endSec, "transcriptSegmentIds", List.of("t1")));
    stage.put("style", List.of(Map.of("startSec", BigDecimal.ZERO, "endSec", endSec)));
    return new HashMap<>(Map.of("transcriptSegments", List.of(segment), "frameworkStages", List.of(stage)));
}

@Test
void acceptsExactDurationBoundaryForEveryTimestampType() {
    Map<String, Object> result = referenceResultWithTranscriptEnd(new BigDecimal("84.500"));
    assertThat(validator.validate(result, new BigDecimal("84.500")).isValid()).isTrue();
}

@Test
void rejectsPointOneMillisecondTranscriptOverflow() {
    Map<String, Object> result = referenceResultWithTranscriptEnd(new BigDecimal("84.501"));
    assertThatThrownBy(() -> validator.validate(result, new BigDecimal("84.500")))
        .isInstanceOf(ReferenceAnalysisCanonicalResultValidator.InvalidResultException.class);
}

@Test
void mapsInternalDurationFailureToNonRetryablePublicCode() {
    ReferenceAnalysisFailureResponse failure = responseMapper.mapFailure(
        ReferenceFailure.DURATION_CONTRACT_INVALID);
    assertThat(failure.code()).isEqualTo("REFERENCE_DURATION_CONTRACT_INVALID");
    assertThat(failure.retryable()).isFalse();
}

@Test
void acceptsOnlyCanonicalScaleThreeDurationAtBackendBoundary() {
    assertThat(ReferenceMetadataPayload.requireCanonicalDuration(new BigDecimal("84.123")))
        .isEqualByComparingTo(new BigDecimal("84.123"));
    assertThat(ReferenceMetadataPayload.requireCanonicalDuration(new BigDecimal("180.000")))
        .isEqualByComparingTo(new BigDecimal("180.000"));
    assertThatThrownBy(() -> ReferenceMetadataPayload.requireCanonicalDuration(new BigDecimal("84.1239")))
        .isInstanceOf(ReferenceDurationContractException.class);
    assertThatThrownBy(() -> ReferenceMetadataPayload.requireCanonicalDuration(new BigDecimal("180.001")))
        .isInstanceOf(ReferenceDurationContractException.class);
}
```

Use the same fixture builder for framework stage and observation overflow, zero-length ranges, negative start, unresolved transcript IDs, and duration mismatch.

- [ ] **Step 2 (2 min): Run the focused Backend command and record the red failures.**

Run:

```bash
cd /Users/phw/bukae-backend/api-server && ./gradlew test \
  --tests com.java.bukae.project.service.ReferenceIntelligenceServiceTest \
  --tests com.java.bukae.project.service.ReferenceAnalysisCanonicalResultValidatorTest \
  --tests com.java.bukae.project.service.ReferenceGuideTemplateAssemblerTest \
  --tests com.java.bukae.project.workflow.ReferenceTemporalActivitiesTest \
  --tests com.java.bukae.project.workflow.reference.ReferenceAnalysisPipelineWorkflowTest \
  --tests com.java.bukae.project.controller.ReferenceIntelligenceControllerTest \
  --tests com.java.bukae.project.persistence.ReferenceIntelligenceMigrationPostgresTest
```

Expected: FAIL because activity-level `durationSec` is not propagated to the validator, transcript/stage/observation overflow is accepted, and guide mapping can format invalid ranges.

- [ ] **Step 3 (5 min): Add duration to the existing response envelope and preserve the existing database field.**

Do not replace `ReferenceAnalysisResponse` with a new record shape. Preserve every existing `reference-analysis-response.v1` status/source/failure/result/timestamp field and add only the top-level `durationSec` property. Map the existing `duration_sec` column to it with a nullable type:

```java
// The existing DTO fields remain in their current order and types.
// The new field is top-level and nullable; no result.durationSec is added.
@Nullable BigDecimal durationSec
```

The exact existing record fields remain in place; the snippet names the relevant nullable field and is not permission to remove or reorder other fields. `durationSec` is `null` for `QUEUED` and `METADATA_PENDING`, non-null for `ANALYZING`, `PERSISTING`, and `COMPLETED`, and for `FAILED`/`EXPIRED` is null when authorization never happened or the authorized value when failure happens after authorization. History DTOs retain their current omission of duration. Do not add a second `actualVideoDurationSec` database column or a nested result duration; any internal alias maps to the same value and inequality fails closed.

The wire examples are therefore:

```json
{"status":"QUEUED","durationSec":null,"result":null}
{"status":"ANALYZING","durationSec":84.500,"result":null}
{"status":"COMPLETED","durationSec":84.500,"result":{"schemaVersion":"reference_analysis.v1","transcriptSegments":[],"frameworkStages":[],"overallStyle":{},"exportPrompt":"observed"}}
{"status":"FAILED","durationSec":84.500,"failure":{"code":"REFERENCE_DURATION_CONTRACT_INVALID","message":"timestamp outside durationSec","retryable":false},"result":null}
```

The exact Backend boundary validation interface owned by `ReferenceMetadataPayload` is not a normalizer:

```java
static BigDecimal requireCanonicalDuration(BigDecimal durationSec) {
    if (durationSec == null || durationSec.signum() <= 0 || durationSec.scale() > 3 ||
        durationSec.compareTo(new BigDecimal("180.000")) > 0 ||
        durationSec.compareTo(durationSec.setScale(3)) != 0) {
        throw new ReferenceDurationContractException("durationSec is not canonical scale-three data");
    }
    return durationSec;
}
```

AI owns the only `ROUND_DOWN` operation. Backend receives `84.123` or `180.000`, preserves it, and rejects `84.1239`/`180.001`; it never transforms a received duration.

- [ ] **Step 4 (5 min): Implement strict Backend canonical validation.**

```java
ValidationResult validate(Map<String, Object> result, BigDecimal durationSec) {
    ReferenceMetadataPayload.requireCanonicalDuration(durationSec);
    for (Map<String, Object> segment : transcriptSegments(result)) {
        assertRange(segment.get("startSec"), segment.get("endSec"), durationSec, "transcriptSegments");
    }
    for (Map<String, Object> stage : frameworkStages(result)) {
        assertRange(stage.get("startSec"), stage.get("endSec"), durationSec, "frameworkStages");
        requireTranscriptReferences(stage, transcriptIds(result));
    }
    for (Map<String, Object> observation : observations(result)) {
        assertRange(observation.get("startSec"), observation.get("endSec"), durationSec, "observations");
    }
    return ValidationResult.valid();
}

private void assertRange(Object rawStart, Object rawEnd, BigDecimal durationSec, String field) {
    BigDecimal start = finiteDecimal(rawStart, field + ".startSec");
    BigDecimal end = finiteDecimal(rawEnd, field + ".endSec");
    if (start.signum() < 0 || start.compareTo(end) >= 0 || end.compareTo(durationSec) > 0) {
        throw new InvalidResultException(field + " violates 0 <= startSec < endSec <= durationSec");
    }
}
```

Keep content-reference validation fail-closed; do not filter unresolved records.

AI normalizes `durationSec` once at source acquisition with decimal `ROUND_DOWN` to scale exactly 3; do not reject raw values merely because they have more than three fractional digits. AI rejects non-finite/raw non-positive values before flooring, then rejects the floored value if <= `0` or > `180.000`. Backend uses `BigDecimal` only to verify canonical scale/value and persist/read back without transformation. The focused tests must prove AI `84.1239 -> 84.123`, AI `180.0009 -> 180.000` accepted, AI `180.001 -> 180.001` rejected by the max check, Backend noncanonical `84.1239` rejected, and canonical `180.000` round-trips exactly.

- [ ] **Step 5 (4 min): Gate persistence and completion before any state transition.**

```java
public void persistIndividualResultOutcome(ReferenceAnalysis analysis, Map<String, Object> result, BigDecimal durationSec) {
    requireSameDuration(analysis.getDurationSec(), durationSec);
    canonicalResultValidator.validate(result, durationSec);
    analysis.persistValidatedResult(result, durationSec);
    analysis.complete();
    referenceAnalysisRepository.save(analysis);
}
```

Place the equivalent guard in `ReferenceAnalysisTemporalActivitiesImpl.persistReferenceAnalysisResult` before `markPersisting`, `complete`, or save. `ReferenceAnalysisPipelineWorkflowImpl` must map the exception to internal `ReferenceFailure.DURATION_CONTRACT_INVALID`, serialize public `REFERENCE_DURATION_CONTRACT_INVALID` with `retryable=false` in `ReferenceAnalysisFailureResponse`, and emit the existing HTTP-200 terminal envelope without a completed projection. `authorizeAfterMetadata` must remain before generation; metadata/duration rejection before authorization makes no charge or reservation, while a duration-contract failure after authorization invokes the existing refund operation exactly once and never commits credit. Add an idempotency assertion that duplicate terminal handling cannot refund twice.

- [ ] **Step 6 (3 min): Make guide/report input reuse the validated duration and ranges.**

```java
public ReferenceGuideTemplate assemble(UUID analysisId, ReferenceAnalysis analysis) {
    Map<String, Object> result = analysis.getResultPayload();
    canonicalResultValidator.validate(result, analysis.getDurationSec());
    return assemblerFromValidatedResult(analysisId, result, analysis.getDurationSec());
}
```

Do not format or repair an invalid range in `ReferenceGuideTemplateAssembler`.

- [ ] **Step 7 (4 min): Run Backend tests green and commit only the Backend slice.**

Run the focused Gradle command from Step 2.

Expected: PASS; exact boundary is accepted, 0.001 overflow/zero-length/missing duration/unresolved references reject, persistence/completion mocks prove no save/complete occurs after rejection, response status/nullability is exact, terminal code is `REFERENCE_DURATION_CONTRACT_INVALID` with `retryable=false`, and credit is absent before authorization or refunded once after authorization.

The controller test must assert the terminal HTTP-200 envelope contains `failure.code == "REFERENCE_DURATION_CONTRACT_INVALID"` and `failure.retryable == false`; the synchronous invalid-request path remains HTTP 400/C001. The persistence test must assert numeric(8,3) read-back of canonical `84.123` and `180.000` is exact and that noncanonical `84.1239` cannot be saved. These tests are contract gates, not permission for a SQL migration.

Commit in `/Users/phw/bukae-backend`:

```bash
git add api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceMetadataPayload.java \
  api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceIntelligenceTemporalContract.java \
  api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisTemporalActivitiesImpl.java \
  api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisPipelineWorkflowImpl.java \
  api-server/src/main/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidator.java \
  api-server/src/main/java/com/java/bukae/project/service/ReferenceIntelligenceService.java \
  api-server/src/main/java/com/java/bukae/project/service/ReferenceResultPublicMapper.java \
  api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideGenerationService.java \
  api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideTemplateAssembler.java \
  api-server/src/main/java/com/java/bukae/project/entity/ReferenceFailure.java \
  api-server/src/main/java/com/java/bukae/project/entity/ReferenceAnalysis.java \
  api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java \
  api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisFailureResponse.java \
  api-server/src/test/java/com/java/bukae/project/service/ReferenceIntelligenceServiceTest.java \
  api-server/src/test/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidatorTest.java \
  api-server/src/test/java/com/java/bukae/project/service/ReferenceGuideTemplateAssemblerTest.java \
  api-server/src/test/java/com/java/bukae/project/workflow/ReferenceTemporalActivitiesTest.java \
  api-server/src/test/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisPipelineWorkflowTest.java \
  api-server/src/test/java/com/java/bukae/project/controller/ReferenceIntelligenceControllerTest.java \
  api-server/src/test/java/com/java/bukae/project/persistence/ReferenceIntelligenceMigrationPostgresTest.java
git commit -m "feat: gate reference completion on authoritative duration"
```

No SQL command is run. Existing `/ops/database/2026-07-30-reference-intelligence-schema.sql:18-49` remains unchanged.

## Task 3: Frontend mapper, display, report, and PDF invalid state

**Files:**
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/lib/types/api/referenceIntelligence.ts`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/lib/types/domain/referenceIntelligence.ts`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/lib/services/mappers/referenceIntelligenceMapper.ts`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/embed.ts`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceEmbed.tsx`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/referenceReport.ts`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/lib/referenceReportPdf.tsx`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceReportDocument.tsx`
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceActionSidebar.tsx`
- Test: the seven exact Frontend test files listed in the File and interface map.

**Interfaces:**
- Consumes: Backend top-level `durationSec` and already validated canonical ranges; nested result objects do not carry a second duration.
- Produces: domain/report objects retaining top-level `durationSec` and raw numeric seconds; invalid input raises the existing explicit report/schema error and creates no PDF Blob.

- [ ] **Step 1 (3 min): Write failing Frontend schema and mapper tests.**

```ts
it("requires top-level durationSec and preserves it unchanged", () => {
  const parsed = ReferenceAnalysisResponseSchema.parse(apiResponse({ durationSec: 84.5 }));
  expect(parsed.durationSec).toBe(84.5);
});

it("rejects a 0.001 overflow in transcript, stage, and observation", () => {
  expect(() => ReferenceAnalysisResponseSchema.parse(apiResponse({ result: resultWithEnd(84.501) }))).toThrow();
});

it.each(["camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion"])(
  "rejects a 0.001 overflow in framework style observation category %s",
  (category) => {
    const result = validResult();
    result.frameworkStages[0].style = { [category]: [{ startSec: 83.125, endSec: 84.501 }] };
    expect(() => ReferenceAnalysisResponseSchema.parse(apiResponse({ result }))).toThrow();
  },
);

it("does not derive duration from the embed or player", () => {
  expect(mapReferenceAnalysis(apiResponse({ durationSec: 84.5 })).durationSec).toBe(84.5);
});

it("accepts only the already-canonical three-decimal duration", () => {
  expect(ReferenceAnalysisResponseSchema.parse(apiResponse({ durationSec: 84.123 })).durationSec).toBe(84.123);
  expect(() => ReferenceAnalysisResponseSchema.parse(apiResponse({ durationSec: 84.1239 }))).toThrow();
  expect(() => ReferenceAnalysisResponseSchema.parse(apiResponse({ durationSec: 180.001 }))).toThrow();
});

it("accepts the new failure literal only with message and retryable false", () => {
  const failure = { code: "REFERENCE_DURATION_CONTRACT_INVALID", message: "timestamp outside durationSec", retryable: false };
  expect(ReferenceAnalysisFailureSchema.parse(failure)).toEqual(failure);
  expect(() => ReferenceAnalysisFailureSchema.parse({ ...failure, retryable: true })).toThrow();
  expect(() => ReferenceAnalysisFailureSchema.parse({ ...failure, code: "UNKNOWN" })).toThrow();
  expect(() => ReferenceAnalysisFailureSchema.parse({ code: failure.code, retryable: false })).toThrow();
});

const validResult = ({ endSec = 84.5 } = {}) => ({
  schemaVersion: "reference_analysis.v1",
  transcriptSegments: [{ id: "t1", startSec: 0, endSec, text: "observed" }],
  frameworkStages: [{ id: "s1", name: "hook", startSec: 0, endSec, role: "hook", contentSummary: "observed", transcriptSegmentIds: ["t1"], style: {} }],
  overallStyle: {},
  exportPrompt: "observed",
});
const resultWithEnd = (endSec: number) => validResult({ endSec });
const apiResponse = ({ durationSec = 84.5, result = validResult() } = {}) => ({
  referenceAnalysisId: "analysis-1",
  sourceId: "source-1",
  status: "COMPLETED",
  failure: null,
  durationSec,
  result,
  createdAt: "2026-08-18T00:00:00Z",
  updatedAt: "2026-08-18T00:00:00Z",
});
const referenceReportInput = ({ startSec = 0, endSec = 84.5, durationSec = 84.5 } = {}) => ({
  durationSec,
  result: validResult({ endSec }),
  startSec,
  endSec,
});
```

- [ ] **Step 2 (2 min): Run the focused Vitest command to verify current red failures.**

Run:

```bash
cd /Users/phw/bukae_client/apps/bukae_analyze && pnpm vitest run --reporter dot \
  lib/services/referenceIntelligence.test.ts \
  lib/services/mappers/referenceIntelligenceMapper.test.ts \
  features/referenceIntelligence/lib/embed.test.ts \
  features/referenceIntelligence/lib/referenceReport.test.ts \
  features/referenceIntelligence/lib/referenceReportPdf.test.tsx \
  features/referenceIntelligence/ui/ReferenceIndividualView.test.ts \
  features/referenceIntelligence/ui/ReferenceIntelligencePage.test.ts
```

Expected: FAIL because `durationSec` is absent, invalid ranges are accepted or filtered, current time formatting floors/rounds/clamps, and invalid report data reaches rendering.

- [ ] **Step 3 (4 min): Add duration and strict range validation to the API schemas.**

```ts
const DurationSecSchema = z.number().finite().positive().max(180).refine(
  (value) => Number(value.toFixed(3)) === value,
  "durationSec must use canonical milliseconds",
);

const rangeWithin = (startSec: number, endSec: number, durationSec: number) =>
  Number.isFinite(startSec) && Number.isFinite(endSec) &&
  startSec >= 0 && startSec < endSec && endSec <= durationSec;

const ReferenceAnalysisResultSchema = z.object({
  schemaVersion: z.literal("reference_analysis.v1"),
  transcriptSegments: z.array(ReferenceTranscriptSegmentSchema),
  frameworkStages: z.array(ReferenceFrameworkStageSchema),
  overallStyle: z.record(z.unknown()),
  exportPrompt: z.string().min(1),
});

At `referenceIntelligence.ts:113-117`, extend the existing closed `ReferenceAnalysisFailureSchema` code enum by adding exactly the literal `REFERENCE_DURATION_CONTRACT_INVALID`; retain every current literal, `message: z.string()`, `retryable: z.boolean()`, and strict object behavior. Add a refinement on that existing schema so this literal requires `retryable === false`; do not replace the enum with `z.string()` or create a second failure schema.

const ReferenceAnalysisResponseSchema = z.object({
  referenceAnalysisId: z.string(),
  sourceId: z.string(),
  status: z.enum(["QUEUED", "METADATA_PENDING", "ANALYZING", "PERSISTING", "COMPLETED", "FAILED", "EXPIRED"]),
  durationSec: DurationSecSchema.nullable(),
  failure: ReferenceAnalysisFailureSchema.nullable(),
  result: ReferenceAnalysisResultSchema.nullable(),
  createdAt: z.string(),
  updatedAt: z.string(),
}).superRefine((value, ctx) => {
  const requiresDuration = ["ANALYZING", "PERSISTING", "COMPLETED"].includes(value.status);
  const mayPreserveAuthorizedDuration = ["FAILED", "EXPIRED"].includes(value.status);
  if (requiresDuration && value.durationSec === null) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["durationSec"], message: "status requires durationSec" });
  }
  if (["QUEUED", "METADATA_PENDING"].includes(value.status) && value.durationSec !== null) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["durationSec"], message: "status forbids durationSec" });
  }
  if (!mayPreserveAuthorizedDuration && value.status !== "QUEUED" && value.status !== "METADATA_PENDING" && value.durationSec === null) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["durationSec"], message: "authorized status requires durationSec" });
  }
  const result = value.result;
  if (!result) return;
  if (value.durationSec === null) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["durationSec"], message: "completed result requires durationSec" });
    return;
  }
  const ranges = result.transcriptSegments.concat(result.frameworkStages, collectStyleObservations(result.frameworkStages));
  ranges.forEach((item, index) => {
    if (!rangeWithin(item.startSec, item.endSec, value.durationSec as number)) {
      ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["timestamps", index], message: "timestamp outside durationSec" });
    }
  });
  requireResolvedTranscriptReferences(result, ctx);
});

const ReferenceHistoryItemSchema = z.object({
  referenceAnalysisId: z.string(),
  sourceId: z.string(),
  title: z.string().nullable(),
  platform: z.string(),
  platformVideoId: z.string(),
  status: z.enum(["QUEUED", "METADATA_PENDING", "ANALYZING", "PERSISTING", "COMPLETED", "FAILED", "EXPIRED"]),
  createdAt: z.string(),
  updatedAt: z.string(),
  categoryIds: z.array(z.string()),
}).strict();

const STYLE_OBSERVATION_KEYS = ["camera", "composition", "editing", "caption", "bgm", "soundEffects", "emotion"] as const;

function collectStyleObservations(stages: Array<{ style?: Record<string, unknown> }>): Array<{ startSec: number; endSec: number }> {
  return stages.flatMap((stage) => STYLE_OBSERVATION_KEYS.flatMap((key) => {
    const value = stage.style?.[key];
    return Array.isArray(value) ? value.filter(isTimestampRange) : [];
  }));
}

function isTimestampRange(value: unknown): value is { startSec: number; endSec: number } {
  return typeof value === "object" && value !== null &&
    typeof (value as { startSec?: unknown }).startSec === "number" &&
    typeof (value as { endSec?: unknown }).endSec === "number";
}

function requireResolvedTranscriptReferences(result: {
  frameworkStages: Array<{ transcriptSegmentIds?: string[] }>;
  transcriptSegments: Array<{ id: string }>;
}, ctx: z.RefinementCtx): void {
  const ids = new Set(result.transcriptSegments.map((segment) => segment.id));
  result.frameworkStages.forEach((stage, index) => {
    (stage.transcriptSegmentIds ?? []).forEach((id) => {
      if (!ids.has(id)) {
        ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["result", "frameworkStages", index, "transcriptSegmentIds"], message: "unresolved transcript reference" });
      }
    });
  });
}
```

The mapper must preserve `durationSec`; it must not create `actualVideoDurationSec` from a player/embed or replace invalid ranges with filtered arrays.
`mapReferenceAnalysis` parses the detail schema; the history mapper parses `ReferenceHistoryItemSchema` separately and never aliases it to the detail response schema. The failure UI maps `REFERENCE_DURATION_CONTRACT_INVALID` to an explicit non-retryable contract-failure state and does not offer a retry action.

- [ ] **Step 4 (4 min): Make embed and report functions fail closed without timestamp correction.**

```ts
export function getTimestampNavigation(videoId: string, startSec: number, durationSec: number): string {
  assertTimestampPoint(startSec, durationSec, "navigation");
  return `https://www.youtube.com/watch?v=${videoId}&t=${String(startSec)}s`;
}

function assertTimestampPoint(startSec: number, durationSec: number, field: string): void {
  if (!Number.isFinite(startSec) || !Number.isFinite(durationSec) || startSec < 0 || startSec >= durationSec) {
    throw new ReferenceReportError(`${field} timestamp is outside durationSec`);
  }
}

export function validateReferenceReportInput(input: ReferenceReportInput): void {
  const result = ReferenceAnalysisResultSchema.parse(input.result);
  assertAllRangesWithinDuration(result, input.durationSec);
  assertAllTranscriptReferencesResolve(input.result);
}

export async function createReferenceReportBlob(input: ReferenceReportInput): Promise<Blob> {
  validateReferenceReportInput(input);
  const sections = buildReferenceReportSections(input.result);
  return pdf(<ReferenceReportDocument data={sections} />).toBlob();
}

function assertAllRangesWithinDuration(result: ReferenceAnalysisResult, durationSec: number): void {
  const ranges = result.transcriptSegments.concat(result.frameworkStages, collectStyleObservations(result.frameworkStages));
  if (ranges.some((item) => !rangeWithin(item.startSec, item.endSec, durationSec))) {
    throw new ReferenceReportError("timestamp outside durationSec");
  }
}

function assertAllTranscriptReferencesResolve(result: ReferenceAnalysisResult): void {
  const ids = new Set(result.transcriptSegments.map((segment) => segment.id));
  result.frameworkStages.forEach((stage) => {
    (stage.transcriptSegmentIds ?? []).forEach((id) => {
      if (!ids.has(id)) throw new ReferenceReportError("unresolved transcript reference");
    });
  });
}
```

`formatReferenceTime` may format a valid numeric value for a label, but it must not clamp, floor, round for storage, or alter the value used by seek/report/PDF data. `buildReferenceReportSections` must throw before any unresolved record is filtered. `ReferenceActionSidebar.startReportGeneration` must surface `ReferenceReportError` and must not create a Blob or rendered canonical report.

- [ ] **Step 5 (3 min): Add Frontend invalid-state and PDF tests.**

```ts
it("returns an explicit report error and no PDF Blob for overflow", async () => {
  const input = referenceReportInput({ endSec: 84.501, durationSec: 84.5 });
  await expect(createReferenceReportBlob(input)).rejects.toBeInstanceOf(ReferenceReportError);
  expect(renderReferenceReport).not.toHaveBeenCalled();
});

it("preserves exact fractional seconds and exact boundary", () => {
  const input = referenceReportInput({ startSec: 83.125, endSec: 84.5, durationSec: 84.5 });
  expect(buildReferenceReportSections(input)[0].startSec).toBe(83.125);
  expect(buildReferenceReportSections(input)[0].endSec).toBe(84.5);
});

it("parses history without detail duration and maps duration failure as non-retryable", () => {
  expect(ReferenceHistoryItemSchema.parse({
    referenceAnalysisId: "analysis-1", sourceId: "source-1", title: null,
    platform: "YOUTUBE", platformVideoId: "abc123", status: "FAILED",
    categoryIds: [],
    createdAt: "2026-08-18T00:00:00Z", updatedAt: "2026-08-18T00:00:00Z",
  })).not.toHaveProperty("durationSec");
  expect(() => ReferenceHistoryItemSchema.parse({
    referenceAnalysisId: "analysis-1", sourceId: "source-1", title: null,
    platform: "YOUTUBE", platformVideoId: "abc123", status: "FAILED",
    durationSec: 84.5, categoryIds: [],
    createdAt: "2026-08-18T00:00:00Z", updatedAt: "2026-08-18T00:00:00Z",
  })).toThrow();
});
```

- [ ] **Step 6 (4 min): Run the Frontend focused command and commit the slice.**

Run the Vitest command from Step 2.

Expected: PASS; schema/mapper/report/PDF reject invalid data, valid fractional/boundary values remain unchanged, no invalid record is filtered or concealed, and no PDF Blob is created for invalid input.

Commit in `/Users/phw/bukae_client/apps/bukae_analyze`:

```bash
git add lib/types/api/referenceIntelligence.ts \
  lib/services/mappers/referenceIntelligenceMapper.ts \
  features/referenceIntelligence/lib/embed.ts \
  features/referenceIntelligence/ui/ReferenceEmbed.tsx \
  features/referenceIntelligence/lib/referenceReport.ts \
  features/referenceIntelligence/lib/referenceReportPdf.tsx \
  features/referenceIntelligence/ui/ReferenceReportDocument.tsx \
  features/referenceIntelligence/ui/ReferenceActionSidebar.tsx \
  lib/services/referenceIntelligence.test.ts \
  lib/services/mappers/referenceIntelligenceMapper.test.ts \
  features/referenceIntelligence/lib/embed.test.ts \
  features/referenceIntelligence/lib/referenceReport.test.ts \
  features/referenceIntelligence/lib/referenceReportPdf.test.tsx \
  features/referenceIntelligence/ui/ReferenceIndividualView.test.ts \
  features/referenceIntelligence/ui/ReferenceIntelligencePage.test.ts
git commit -m "feat: enforce authoritative reference duration in reports"
```

## Task 4: Cross-repository contract and final verification

**Files:**
- Modify: none unless a prior slice reveals a contract mismatch; any mismatch requires updating this plan and re-review before implementation.
- Test: the three focused suites from Tasks 1–3 plus documentation/gate checks in each repository.

**Interfaces:**
- Consumes: AI commit output `durationSec`, Backend public `durationSec`, Frontend parsed `durationSec`.
- Produces: one end-to-end fixture proving unchanged duration and identical range semantics across all three boundaries.

- [ ] **Step 1 (3 min): Freeze the cross-repo fixture values.**

Use the same literal values in each repository's tests:

```json
{
  "durationSec": 84.5,
  "status": "COMPLETED",
  "result": {
    "transcriptSegments": [{"id": "t1", "startSec": 0.0, "endSec": 84.5, "text": "observed content"}],
    "frameworkStages": [{"id": "stage-1", "startSec": 0.0, "endSec": 84.5, "transcriptSegmentIds": ["t1"]}],
    "observations": [{"startSec": 83.125, "endSec": 84.5, "description": "observed", "role": "editing", "intensity": "medium"}]
  }
}
```

The negative fixture changes only `endSec` to `84.501`; it must fail at AI, Backend, and Frontend boundaries. The nested result contains no `durationSec`; the activity and public response carry the single top-level value.

- [ ] **Step 2 (4 min): Verify AI output and Backend input property equality.**

Run in AI:

```bash
./venv/bin/python -m unittest \
  tests.test_benchmark_source_materializer \
  tests.test_reference_analysis_single_call \
  tests.test_reference_intelligence
```

Run in Backend:

```bash
cd /Users/phw/bukae-backend/api-server && ./gradlew test \
  --tests com.java.bukae.project.service.ReferenceIntelligenceServiceTest \
  --tests com.java.bukae.project.service.ReferenceAnalysisCanonicalResultValidatorTest \
  --tests com.java.bukae.project.service.ReferenceGuideTemplateAssemblerTest \
  --tests com.java.bukae.project.workflow.ReferenceTemporalActivitiesTest \
  --tests com.java.bukae.project.workflow.reference.ReferenceAnalysisPipelineWorkflowTest \
  --tests com.java.bukae.project.controller.ReferenceIntelligenceControllerTest \
  --tests com.java.bukae.project.persistence.ReferenceIntelligenceMigrationPostgresTest
```

Expected: both suites pass with top-level `durationSec == 84.500`, exact `endSec == 84.500` accepted, and `84.501` rejected before persistence/completion. The normalization fixture also proves `84.1239 -> 84.123` and `180.0009 -> 180.000`.

- [ ] **Step 3 (3 min): Verify Frontend consumes the same property without correction.**

Run the focused Vitest command from Task 3.

Expected: top-level `durationSec` remains `84.500`, `83.125` remains `83.125`, no player/embed duration is consulted, and invalid report/PDF creation fails before rendering.

- [ ] **Step 4 (3 min): Run repository gates and inspect diffs.**

Run in AI:

```bash
./venv/bin/python scripts/check_agent_docs.py
git diff --check
git status --short
```

Run the owning repository's documented Java/Frontend lint and typecheck commands without broadening the file scope. Expected: gates pass and only the task-owned files are modified in each repo.

- [ ] **Step 5 (4 min): Record commit hashes and final contract evidence.**

Record the three slice commits, test outputs, and the unchanged `durationSec` property in the parent task RAM handoff. Do not squash or rewrite another Lead's commit. The Task Owner sends Main only the plan path and evidence paths; no product code review request is included.

## Self-review checklist

- Spec coverage: source-specific acquisition, prompt input, AI canonical validation, Backend completion/persistence, Frontend display/report/PDF invalid state, exact-boundary pass, 0.001 overflow failure, content references, no-correction rules, tests, and exclusions each have a task.
- Marker scan: no unresolved file, symbol, command, expected output, or decision is left for the implementer.
- Type consistency: every layer uses the single top-level numeric `durationSec` property; nested AI/Backend result objects do not duplicate it, and `actualVideoDurationSec` is semantic naming only. Canonical duration is scale-three decimal/JSON number after source `ROUND_DOWN` normalization.
- History consistency: detail `ReferenceAnalysisResponseSchema` carries duration/failure; strict `ReferenceHistoryItemSchema` carries exactly `referenceAnalysisId`, `sourceId`, nullable `title`, `platform`, `platformVideoId`, `status`, `createdAt`, `updatedAt`, and `categoryIds`, with no duration/failure/result/sourceUrl/memo/schemaVersion.
- Scope: no YouTube download/ffprobe, no generation retry policy, no SQL, no production mutation, and no UI-derived duration correction.
- Contract closure: AI owns source-duration `ROUND_DOWN` normalization; Backend owns the existing v1 response envelope, top-level duration nullability, canonical-value validation, `REFERENCE_DURATION_CONTRACT_INVALID`/HTTP-200 terminal transport, and exactly-once post-authorization refund; Frontend maps that contract with `retryable=false` and no synchronous duration-specific HTTP error.
