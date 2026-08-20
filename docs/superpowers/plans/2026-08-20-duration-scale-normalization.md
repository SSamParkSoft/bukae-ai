# Duration scale normalization

Implementation base: `origin/main` `345a942d1b96f2900fd55e62dd5d543bf8b71551`,
fast-forwarded from `cff54e8798469ce17d090e02ff763bdebae8b05f` before TDD.

## Scope

Normalize only the `durationSec` contract boundary so JSON numeric integers and
floats with exact precision of at most three decimal places become a canonical
scale-three `Decimal`. Reject booleans, strings, non-finite values, non-positive
values, values above 180 seconds, and values that are not exactly representable
at three decimal places.

## TDD sequence

1. Add regression coverage for accepted numeric representations, invalid types,
   ranges, excess precision, and `analyzeIndividualReference` receiving
   `stored_result.durationSec=85.0`.
2. Run the focused contract/activity tests and record the expected RED result.
3. Implement the smallest normalization change in the canonical duration
   validator, then rerun the focused tests.
4. Run the relevant full unit suite, agent/runtime contract checks, and
   `git diff --check` before committing.

## Excluded

YouTube Data API authority, Gemini/source selection, materialization, yt-dlp,
ffprobe, downloads, Backend, Frontend, deployment, and release workflows are
unchanged. No push, PR, merge, or deployment is part of this task.
