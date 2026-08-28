# Reference V3 validation field-family repair design

## Baseline

The canonical individual result remains `reference_analysis.v3`. The named
`b2aede79ed81dfc797f99bb3855e9d012a6dc629` is not a V3 baseline: its Git
author time is 2026-08-20 18:19:52 KST, its literal is
`reference_analysis.v2`, and it requires V2-only `overallStyle` and
`exportPrompt`. It is excluded as provenance.

The time-correlated V3 candidate is main merge
`58309fa8895e81c44b48f5ac140d814b5277863c` (2026-08-28 16:14:18 KST, PR
#123), which precedes the successful persisted V3 record reported around
16:20 KST. It contains the closed five-key V3 root and server-owned evidence
linkage normalization. Local Git history cannot prove that this exact SHA was
the production image; it is a candidate, not an asserted deployment fact.

Therefore the normative baseline is the exact successful persisted
`reference_analysis.v3` schema/fixture behavior: the closed root
`schemaVersion`, `videoSummary`, `transcriptSegments`, `scenes`, and
`frameworkStages`, with closed V3 stages containing
`integratedInterpretation` and `videoEvidence`. The controlling source
evidence is candidate `58309fa`'s
`src/platform/reference_intelligence/contracts.py` (`REFERENCE_RESULT_FIELDS`,
`REFERENCE_STAGE_FIELDS`, `_canonical_transcript_segments`,
`_canonical_scenes`, `_strict_range`, `_canonical_video_evidence`, and
`build_reference_analysis_result`) together with its
`tests/fixtures/reference-analysis-common-insights-20260827/basic-v3-completed.json`.
It rejects unknown keys, validates the V3 literal, caller UUIDs, canonical
duration, closed nested keys, non-empty/typed arrays, finite ordered ranges,
and the V3 persistence response before return. No V2 field is reintroduced.

This design restores that successful V3 schema/fixture behavior. It does not
change the V3 response shape, prompts, reports, scenes, narrative content
model, evidence text, or Common V3 contract.

## Data flow

```text
Gemini structured V3 response
  -> parse response
  -> full baseline canonical validation
  -> valid: return canonical V3 result
  -> validation failure: classify field family only
       -> Gemini returns replacement only for that field family
       -> merge replacement into latest parsed V3 object
       -> full baseline canonical validation again
```

The repair request contains the field family, safe validation path/rule/category, and authoritative duration when applicable. It never contains a raw validation value unless that value is the allowed field-family source material required by the typed repair schema. It must request only the replacement family, never a complete regenerated result.

## Error classification

Repair is available only for a parsed Gemini `ReferenceIntelligenceContractError` from individual V3 canonical validation. Families are transcript timing, scene timing/coverage, stage/scene relationships, evidence relationships, and narrative fields.

The following never enter repair: JSON parse failure, Gemini transport/provider failure, source acquisition/materialization failure, storage/infrastructure failure, unexpected code exception, or backend transport failure. They retain their existing typed failure behavior.

## Rounds and termination

- A repair response may modify only its declared field family; merge rejects unknown replacement keys and changes outside that family.
- Full baseline canonical validation runs after every merge.
- The maximum is three repair rounds for one individual analysis.
- Before success, required keys, closed JSON shape, primitive types, finite/representable values, and Backend transport-required V3 fields are deterministically normalized to a persistable response. They are never accepted as malformed.
- After round three, remaining content or semantic-quality violations become warnings and the latest persistable canonical result returns successfully. Warnings contain only safe path/rule/category metadata, never raw user/video content.
- If a remaining violation prevents a persistable V3 response (missing key, wrong type, invalid JSON shape, non-finite/unrepresentable value, or transport contract break), it remains terminal even after round three.

There is no full-result regeneration, generic retry framework, old-version fallback, or implicit fourth call.

## Tests

- Baseline valid V3 fixture remains accepted unchanged with one Gemini call.
- Each repair family has an engine-boundary test: invalid parsed result, typed field-family replacement, merge, full validation, valid final V3 result.
- Three rounds exhaust correctly: semantic-only residue produces safe warnings and success; structural residue is terminal.
- Repair schema rejects unknown keys and cross-family modification.
- Parse/transport/source/infrastructure failures make no repair request.
- Verify focused reference suites, runtime contract check, and `git diff --check`.

## Risks and invariants

Field-family boundaries must remain explicit; repair may not fabricate evidence or silently replace unrelated valid content. Canonical validation, closed V3 transport shape, and Common V3 inputs remain authoritative. Backend owns persistence; this design does not alter Backend, Frontend, database, or deployment contracts.
