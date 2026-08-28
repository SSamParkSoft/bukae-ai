# Scene Korean display-text enforcement design

## Decision

Keep `reference_analysis.v3` JSON shape unchanged and enforce natural Korean
only for generated scene display text.  The initial reference-analysis prompt,
canonical validator, and existing `scenes` field-family repair participate in
the same policy.  Backend, Frontend, Common V3, captions, and transport keys
are outside this change.

## Scoped paths

For every `scenes[i]`, require at least one Hangul syllable in each nonblank
generated descriptive value:

- `subject`
- `action`
- `camera`
- `framing`
- `composition`
- every `audioSignals[j]`
- `visibleContent`
- `narrativeFunction`

Proper nouns and technical tokens may appear within a value, but cannot be its
only descriptive content. `captionSignals` is excluded: it remains the
verbatim observed source subtitle signal, without translation or a Hangul
requirement. IDs, timestamps, stage `role`, and server-owned evidence linkage
remain outside this policy.

## Initial generation

The initial V3 prompt must explicitly name the scoped scene paths and require
natural Korean display text.  It must preserve observable video meaning and
must not translate or rewrite `captionSignals`. The provider JSON Schema stays
structural (`string`/array) because it cannot express a reliable Hangul rule.

## Canonical validation and repair

Canonical validation applies the existing Korean narrative predicate to every
scoped path. A non-Hangul-only value raises `ReferenceIntelligenceContractError`
with safe exact path (for example `scenes[2].camera` or
`scenes[2].audioSignals[0]`) and `validation_rule=KOREAN_NARRATIVE_REQUIRED`.
No raw provider value enters the diagnostic.

The existing repair-family router maps those paths to the existing `scenes`
family. The repair response remains a closed whole-`scenes` replacement; no
new schema or partial transport is introduced. When its validation rule is
`KOREAN_NARRATIVE_REQUIRED`, the repair prompt explicitly tells Gemini to
rewrite the invalid scene field(s) as natural Korean, preserve the observed
meaning, and include Hangul. It must not rewrite captions, invent observations,
or change sibling result families.

## Lifecycle and termination

The existing lifecycle is unchanged: one initial generation plus at most three
field-family repairs, with full canonical validation after each merge. A valid
first response still makes one Gemini call. After exhausted semantic repairs,
the current warning-success policy remains: persistable structural V3 data is
returned with safe warning metadata rather than failing solely for residual
semantic Korean quality. Required keys, JSON shape, primitive types, finite
values, and all non-validation failures remain terminal and do not acquire a
fallback.

## Required regression coverage

1. The initial prompt names all eight scoped scene fields, requires natural
   Korean/Hangul, and explicitly excludes `captionSignals` from translation.
2. Each scoped English-only scalar and `audioSignals` item produces
   `KOREAN_NARRATIVE_REQUIRED` with its exact `scenes[...]` path; English
   `captionSignals` remains accepted unchanged.
3. The scenes repair prompt carries the exact failing path and the Korean
   rewrite/meaning-preservation requirement.
4. A first invalid scenes response followed by a valid whole-scenes repair
   succeeds; a valid first response stays one call; three failed semantic
   repairs retain the existing warning-success behavior.

## Self-review

- No response-schema, Backend, Frontend, Common V3, caption, or deployment
  change is implied.
- The design does not add retries, calls, generic fallback, or translation of
  observed subtitles.
- It distinguishes strict generated display text from verbatim source text and
  preserves safe diagnostic and bounded-repair constraints.
