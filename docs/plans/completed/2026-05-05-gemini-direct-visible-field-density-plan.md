# Gemini Direct visible-field density plan

Status: completed
Closed at: 2026-05-12
Completion note: visible-field density rules are reflected in the Gemini direct prompt, normalizer, and tests.

## Goal

Make the benchmark-analysis result feel concrete without expanding the frontend-facing DTO.

The current Gemini direct path can return useful detailed objects such as
`editingAnalysis`, `subtitleAnalysis`, `audioNarrationAnalysis`, and `ctaAnalysis`,
but the analyze UI mainly renders a smaller set of fields. Extra hidden fields
increase prompt/context size and make the planning input harder to reason about.

The implementation direction is:

- Do not add new public analysis fields.
- Do not rely on hidden detail objects for quality.
- Fold useful observations into fields already visible in the analyze UI.
- Use the normalizer only for validation, enum normalization, and derived numeric
  evidence. Do not invent fallback analysis text.

## Visible field contract

### Thumbnail

Rendered fields:

- `thumbnail.mainText`
- `thumbnail.layoutComposition`
- `thumbnail.colors`
- `thumbnail.textRatio`
- `thumbnail.facePresence`
- `thumbnail.numberEmphasis`
- `thumbnail.ctrGrade`
- `thumbnail.emotionTrigger`
- `thumbnail.coreAnalysis`
- `thumbnail.evidence`

Quality target:

- `coreAnalysis` explains the click/curiosity mechanism and gives a visual basis.
- `evidence` contains concrete observed facts: text placement, background/product,
  color contrast, face/no-face, number emphasis, or visual hierarchy.
- The language is concise and product-like: visible observation first, then why
  it changes the viewer's decision. Generic phrases such as "신뢰감을 줍니다" or
  "호기심을 유발합니다" are insufficient unless tied to a concrete frame, caption,
  product action, sound, or layout.

### Hook

Rendered fields:

- `hook.coreCard.hookRange`
- `hook.coreCard.openingType`
- `hook.coreCard.emotionTrigger`
- `hook.coreCard.pacing`
- `hook.coreAnalysis`
- `hook.evidence`

Derived by frontend:

- `avgCutLengthSec` is currently parsed from `hook.evidence` using the text pattern
  `평균 컷 길이: n초`.

Quality target:

- `coreAnalysis` describes what appears in the first seconds and why it prevents
  drop-off.
- `evidence` includes first text/action/product exposure.
- A derived `평균 컷 길이: n초` evidence line is only exposed when
  `storySegments[].sceneCount` gives a real cut-count basis. Story block count
  alone is not presented as average cut length.

### Structure

Rendered fields:

- `structure.overview`
- `structure.directorComment`
- `structure.targetAudience`
- `structure.targetAudienceKeywords`
- `structure.scenes[].time_range`
- `structure.scenes[].scene_role`
- `structure.scenes[].scene_point`
- `structure.scenes[].why_it_works`
- `structure.editingDirections[].title`
- `structure.editingDirections[].summary`
- `structure.viralPointCards[].title`
- `structure.viralPointCards[].summary`
- `structure.trendContext`
- `structure.ctaStrategy`

Quality target:

- `directorComment` is never empty and explains why the reference works, which
  structure is transferable, and what should not be copied literally.
- `directorComment` is treated as the bridge into planning, not as a generic
  summary. It must include transfer language such as "다음 기획", "새 콘텐츠",
  "적용", "복제", or "바꿔야 한다".
- Visible analysis paragraphs follow an observation -> mechanism -> structural
  role -> transfer rule pattern where applicable.
- `scenes[].scene_point` contains visual action, caption/audio cue, and scene
  purpose in the same visible sentence.
- `scenes[].why_it_works` contains mechanism and observed evidence.
- `problem_setup` is only used when explicit pain, conflict, misconception,
  missing information, risk, or limitation appears. Ordinary middle steps,
  demonstrations, usage, or method progression should use `proof_or_demo`,
  `payoff`, or `resolution`.
- `editingDirections` has at least four visible rows: cut rhythm, text/graphic,
  camera/composition, and audio/sound. Hidden detailed objects are absorbed here.
- `viralPointCards[].summary` includes mechanism and evidence because the UI does
  not display separate `mechanism` or `evidence` fields.
- `ctaStrategy` includes explicit/implicit classification, observed closing cue,
  and expected viewer action.

## Implementation tasks

1. Prompt rewrite
   - Tell Gemini to optimize for visible fields only.
   - Tell Gemini to fold subtitle/audio/CTA detail into `editingDirections`,
     `viralPointCards.summary`, `ctaStrategy`, and `directorComment`.
   - Keep English only for required schema keys and enum values.

2. Schema simplification
   - Remove hidden required objects from `normalized_analysis_tabs.structure`:
     `editingAnalysis`, `subtitleAnalysis`, `audioNarrationAnalysis`, `ctaAnalysis`.
   - Keep top-level compact fields used by planning.
   - Keep `viralPointCards.mechanism/evidence` optional or remove from required
     behavior; visible summary is the source of truth.

3. Normalizer tightening
   - Validate visible fields only.
   - Fail if visible required analysis is empty:
     `thumbnail.coreAnalysis`, `hook.coreAnalysis`, `structure.directorComment`,
     `structure.ctaStrategy`, `structure.trendContext`, `structure.scenes`,
     `structure.editingDirections`, `structure.viralPointCards`.
   - Inject derived average cut length evidence into `hook.evidence` only when
     `storySegments[].sceneCount` gives a cut-count basis. This is deterministic
     metric derivation, not fallback copywriting.
   - Reject average-cut claims that are not backed by story segment cut counts or
     conflict with the derived value.
   - Keep semantic judgment in the prompt or a future LLM review/repair step.
     The normalizer must not use keyword/token heuristics for thin fields,
     transfer language, title repetition, or generic effect phrases.

4. Frontend mapper compatibility
   - Map `structure.directorComment` into the existing domain model so the
     already-rendered Director Comment card can show it.
   - Do not add UI or DTO fields.

5. Tests
   - Normalization fails on empty visible analysis fields.
   - Normalization fails on too few editing directions.
   - Average cut length evidence is injected from story segment cut counts only.
   - Average cut length claims fail without cut-count basis or when inconsistent.
   - Generic or concise analysis text is not failed by the normalizer when the
     required DTO fields are present.
   - Hidden detail objects are no longer required.
   - Director comment maps into the existing analyze view model.

## Non-goals

- No new frontend UI section.
- No larger raw analysis object for planning.
- No rule-based fallback copy.
- No silent synthetic director comments.
