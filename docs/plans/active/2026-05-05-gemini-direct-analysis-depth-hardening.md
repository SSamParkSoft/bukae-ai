# Gemini Direct Analysis Depth Hardening Plan

## Goal

Gemini direct benchmark analysis should read as concrete reference analysis, not
generic short-form commentary.

The frontend DTO must stay unchanged. The improvement folds stronger analysis
into visible fields that already render in the benchmark-analysis page.

## Current Problem

Recent outputs are structurally complete, but several fields are still too thin:

- scene summaries can use generic labels such as `problem_setup` for ordinary
  progression steps.
- viral point summaries can explain the mechanism without enough observed
  evidence.
- CTA strategy can classify the ending but omit the final cue and expected
  viewer action.
- editing directions can name a technique without explaining where it appears
  and why it works.

## Design Principles

Follow `docs/quality/prompt-engineering-guidelines.md`:

- Put execution philosophy in the prompt instruction.
- Write rules as a decision order.
- Prefer "do X instead" over only "do not X".
- Use short good/bad examples only where the model is likely to drift.
- Keep validation in runtime code; do not rely on prompt text alone.

Follow `docs/plans/active/gemini-direct-visible-field-density-plan.md`:

- Do not add frontend fields.
- Do not rely on hidden detail objects.
- Do not synthesize fallback copy in the normalizer.
- Fail when visible analysis is too thin.

## Target Output Shape

Every visible analysis paragraph should contain:

1. Observation: actual text, action, visual composition, color, sound, cut, or
   closing cue seen in the video.
2. Mechanism: why the observed element creates attention, trust, appetite,
   saving intent, purchase intent, sharing, or completion.
3. Structural role: what this moment does in the overall short-form arc.
4. Transfer rule: how the user can adapt the structure without copying the
   reference literally.

## Scene Role Policy

Do not hard-code domain-specific scene roles such as recipe-specific or product-
specific labels. Keep the public enum stable:

- `hook`
- `problem_setup`
- `proof_or_demo`
- `payoff`
- `cta`
- `resolution`

Make role meaning stricter instead:

- `problem_setup` is only for explicit pain, conflict, misconception, missing
  information, risk, or limitation.
- Ordinary middle steps, demonstrations, assembly, usage, explanation, or method
  progression should use `proof_or_demo`.
- Result, reveal, transformation, completed state, sensory reward, or emotional
  closure should use `payoff` or `resolution`.
- `cta` requires a direct or strongly implied action such as save, share, comment,
  buy, visit, follow, inquire, or try.

## Implementation Tasks

1. Prompt hardening
   - Add the observation/mechanism/role/transfer formula.
   - Add stricter scene role definitions.
   - Add generic bad/good examples that do not bias to a single category.
   - Require CTA type, closing cue, and expected action in `ctaStrategy`.

2. Normalizer hardening
   - Reject generic scene points such as "과정을 보여줌" without observable
     action or cue.
   - Reject `problem_setup` when the scene text has no pain/conflict/risk signal.
   - Reject viral point summaries that lack observation and mechanism signals.
   - Reject CTA strategy without CTA classification and expected action.
   - Require editing direction coverage across cut, graphic/text, audio/sound,
     camera/visual, and emphasis/color/space.
   - Keep deterministic metric derivation, but do not create fallback copy.

3. Tests
   - Add failure tests for generic scenes, unsupported `problem_setup`, thin
     viral summaries, incomplete CTA, and missing editing coverage.
   - Keep existing compatibility tests for visible DTO shape and Korean labels.

4. Verification
   - Run focused normalizer tests.
   - Run benchmark/runtime/planning smoke unit tests affected by raw payload.
   - Run docs checks.

## Completion Criteria

- No frontend DTO or `bukae_client` changes.
- Thin generic analysis fails in the normalizer.
- Valid sample analysis contains observed evidence, mechanism, and transfer
  cues.
- Existing benchmark raw payload compatibility remains intact.
- Unit tests pass without adding fallback copy.
