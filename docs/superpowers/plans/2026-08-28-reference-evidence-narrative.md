# 레퍼런스 분석 근거 서술 개선 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 프레임워크 해석과 근거를 관찰 사실, 구체적 행동·반복 구조, 해석을 지지하는 이유가 이어지는 한국어 줄글로 생성하고 프레임워크 카드의 근거 명칭과 타임스탬프 표시를 정리한다.

**Architecture:** `reference_analysis.v3` JSON 계약과 백엔드 검증은 그대로 둔다. AI 생성 프롬프트가 `integratedInterpretation`과 `videoEvidence[].observation`의 품질 기준을 직접 지시하고, 프론트는 기존 문자열을 그대로 표시하면서 카드 내부 타임코드만 숨긴다.

**Tech Stack:** Python 3.11, Google Gemini JSON schema, unittest, Next.js 16, React 19, TypeScript, Vitest, Testing Library

## Global Constraints

- `overallStyle`과 전체 스타일 요약은 복구하지 않는다.
- `videoEvidence[].observation`은 별도 필드나 카드로 분리하지 않고 2~4개의 자연스러운 한국어 완결 문장으로 생성한다.
- 문단은 관찰 사실 → 구체적인 행동·반응·반복 구조 → 프레임워크 해석을 지지하는 이유 순서로 이어진다.
- `reference_analysis.v3` 키, 스키마 버전, 백엔드 계약, DB는 변경하지 않는다.
- 프레임워크 카드의 근거 영역 제목은 `연출 해석 근거`다.
- 프레임워크 카드 내부 타임스탬프만 제거하고 전체 스크립트 타임스탬프와 내부 timestamp 데이터·검증은 유지한다.
- AI 의미 품질을 Python 키워드나 정규식으로 판정하거나 규칙 기반 fallback 문장을 만들지 않는다.

---

### Task 1: AI 근거 서술 품질 고정

**Files:**
- Modify: `tests/test_reference_analysis_single_call.py`
- Modify: `src/platform/benchmark/prompts/reference_analysis_prompt.py`
- Modify: `docs/quality/prompt-registry.md`

**Interfaces:**
- Consumes: 기존 `REFERENCE_ANALYSIS_PROMPT`, `REFERENCE_ANALYSIS_RESPONSE_SCHEMA`, `reference_analysis.v3`
- Produces: 기존 JSON 키를 유지하는 강화된 `REFERENCE_ANALYSIS_PROMPT`

- [ ] **Step 1: 프롬프트 품질 계약 테스트 작성**

`tests/test_reference_analysis_single_call.py`에 다음 테스트를 추가한다.

```python
def test_reference_prompt_requires_detailed_interpretation_and_evidence_narrative(self):
    required_instructions = (
        "2 to 4 complete Korean sentences",
        "directly observable fact",
        "specific action, reaction, or repeated structure",
        "supports the stage's integratedInterpretation",
        "Do not merely repeat the stage name or contentSummary",
    )
    for instruction in required_instructions:
        self.assertIn(instruction, REFERENCE_ANALYSIS_PROMPT)

    self.assertIn("차량 안에서 한 인물이 상대의 장점을", REFERENCE_ANALYSIS_PROMPT)
    self.assertIn("장면 전체가 밝고 친밀하게 느껴지도록 만든다", REFERENCE_ANALYSIS_PROMPT)
```

- [ ] **Step 2: 테스트 실패 확인**

Run:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call.ReferenceAnalysisContractTest.test_reference_prompt_requires_detailed_interpretation_and_evidence_narrative
```

Expected: `FAIL` because current prompt only says `describe only what is visible`.

- [ ] **Step 3: AI 프롬프트 최소 수정**

`REFERENCE_ANALYSIS_PROMPT`의 framework 지시를 다음 의미로 교체한다.

```text
Each framework stage must include integratedInterpretation as a concrete Korean
narrative of 3 to 5 complete sentences. Explain what the stage visibly does,
how its scene choices and repeated interactions work together, what production
intent can reasonably be inferred, and what emotion or audience response those
choices are designed to create. Ground every inference in the linked scenes and
transcript. Do not merely repeat the stage name or contentSummary.

Each videoEvidence observation must be one natural paragraph of 2 to 4 complete
Korean sentences. Connect these three parts in order without labels or bullet
points: (1) a directly observable fact, (2) the specific action, reaction, or
repeated structure, and (3) why that evidence supports the stage's
integratedInterpretation. Do not stop at a generic scene summary.

Bad: "차량 안에서 서로 칭찬한다."
Good: "차량 안에서 한 인물이 상대의 장점을 구체적으로 언급하면 상대가 웃거나 맞장구치고, 이어서 다음 인물에게도 같은 방식의 칭찬이 반복된다. 이처럼 칭찬과 긍정적인 반응이 인물마다 순차적으로 이어지는 대화 구조는 각자의 성격과 관계성을 자연스럽게 드러낸다. 동시에 서로를 편안하게 인정하는 분위기를 형성해, 장면 전체가 밝고 친밀하게 느껴지도록 만든다."
```

타임스탬프 범위, 서버 소유 linkage, JSON 키 지시는 유지한다.

- [ ] **Step 4: 품질 문서 갱신**

`docs/quality/prompt-registry.md`의 benchmark prompt 표에 아래 행을 추가하거나 기존 레퍼런스 행을 갱신한다.

```markdown
| `src/platform/benchmark/prompts/reference_analysis_prompt.py` | active-reference | reference analysis Gemini direct generation | V3 프레임워크별 상세 통합 해석과 관찰·행동 구조·해석 연결 근거 생성 |
```

- [ ] **Step 5: AI 테스트 통과 확인**

Run:

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence tests.test_common_reference_insights
./venv/bin/python scripts/check_agent_docs.py
```

Expected: all tests `OK`; docs check exit `0`.

- [ ] **Step 6: AI 변경 커밋**

```bash
git add tests/test_reference_analysis_single_call.py src/platform/benchmark/prompts/reference_analysis_prompt.py docs/quality/prompt-registry.md
git commit -m "fix(reference): 분석 근거 서술 품질 강화"
```

---

### Task 2: 프론트 근거 명칭과 카드 타임스탬프 정리

**Files:**
- Modify: `apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceIndividualView.test.ts`
- Modify: `apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceIndividualView.tsx`

**Interfaces:**
- Consumes: 기존 `ReferenceAnalysisView`와 `videoEvidence[].observation: string`
- Produces: `연출 해석 근거` 제목, 프레임워크 카드 안에서 타임코드를 렌더링하지 않는 UI

- [ ] **Step 1: 프론트 회귀 테스트 작성**

기존 테스트를 다음 계약으로 확장한다.

```ts
it('renders detailed evidence without framework-card timecodes', () => {
  const response = ReferenceAnalysisStatusResponseSchema.parse(basicResponse)
  const analysis = toReferenceAnalysisView(response)
  render(createElement(ReferenceIndividualView, { analysis, showEmbed: false }))

  fireEvent.click(screen.getByRole('button', { name: '영상 프레임워크' }))
  expect(screen.getByText('연출 해석 근거')).toBeTruthy()
  expect(screen.queryByText('영상 근거')).toBeNull()
  expect(screen.queryByText('타임스탬프 0:00–0:01')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '전체 스크립트' }))
  expect(screen.getByText('타임스탬프 0:00–0:01')).toBeTruthy()
})
```

실제 `ReferenceTimecode`의 접근 가능한 이름 포맷이 다르면 기존 컴포넌트 출력과 일치하도록 exact string만 조정한다.

- [ ] **Step 2: 테스트 실패 확인**

Run:

```bash
pnpm vitest run --exclude '.worktrees/**' features/referenceIntelligence/ui/ReferenceIndividualView.test.ts
```

Expected: `FAIL`; `영상 근거`와 카드 내부 timecode가 존재한다.

- [ ] **Step 3: 프레임워크 카드 렌더링 최소 수정**

`ReferenceIndividualView.tsx`에서 다음 세 `ReferenceTimecode` 렌더링만 제거한다.

```tsx
// stage header ReferenceTimecode 제거
// linkedTranscriptSegments 안 ReferenceTimecode 제거
// stage.videoEvidence 안 ReferenceTimecode 제거
```

근거 제목을 바꾼다.

```tsx
<h4 className="font-13-md text-[#e8fff7]">연출 해석 근거</h4>
```

`전체 스크립트`의 `ReferenceTimecode`와 `ReferenceEmbed` import는 유지한다.

- [ ] **Step 4: 프론트 테스트 통과 확인**

Run:

```bash
pnpm vitest run --exclude '.worktrees/**' features/referenceIntelligence/ui/ReferenceIndividualView.test.ts
```

Expected: test file passes.

- [ ] **Step 5: 프론트 변경 커밋**

```bash
git add apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceIndividualView.test.ts apps/bukae_analyze/features/referenceIntelligence/ui/ReferenceIndividualView.tsx
git commit -m "[analyze] fix: 연출 해석 근거 표시 개선"
```

---

### Task 3: 최종 검증과 배포

**Files:**
- Verify only: AI and frontend changed files
- Generated cleanup: `apps/bukae_analyze/.next-e2e/`, temporary `tsconfig.json` additions

**Interfaces:**
- Consumes: Task 1 AI commit, Task 2 frontend commit
- Produces: merged main branches, AI worker rollout, Vercel frontend deployment

- [ ] **Step 1: AI 최종 게이트**

```bash
./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_reference_intelligence tests.test_common_reference_insights
./venv/bin/python scripts/check_agent_docs.py
```

Expected: exit `0`.

- [ ] **Step 2: 프론트 최종 게이트**

```bash
pnpm --filter bukae_analyze lint
pnpm --filter bukae_analyze typecheck
pnpm vitest run --exclude '.worktrees/**'
pnpm --filter bukae_analyze exec next build --webpack
```

Expected: exit `0`; existing warnings allowed, errors not allowed.

- [ ] **Step 3: 원격 브랜치와 PR 갱신**

AI:

```bash
git push -u origin codex/reference-evidence-narrative-20260828
gh pr create --base main --head codex/reference-evidence-narrative-20260828 \
  --title "fix(reference): 분석 근거 서술 품질 강화" \
  --body $'## 변경\n- 프레임워크 통합 해석을 3~5문장의 구체적 서술로 강화\n- 영상 근거를 관찰·행동 구조·해석 연결이 이어지는 2~4문장으로 강화\n- V3 JSON 계약과 백엔드 계약은 유지\n\n## 검증\n- reference analysis 단위 테스트\n- reference intelligence/common insights 회귀 테스트\n- agent docs 검사'
```

Frontend:

```bash
git push origin develop
```

기존 PR #218이 새 frontend commit을 포함하는지 `gh pr view 218 --json headRefOid`로 확인한다.

- [ ] **Step 4: main 병합**

GitHub Actions 한도 초과로 job step이 0개인 경우에만 로컬 동일 게이트 결과를 근거로 병합한다. 코드 테스트가 실제 실행되어 실패한 경우 병합하지 않는다.

AI PR을 main에 병합하고, frontend PR #218을 main에 병합한다. `develop`은 삭제하지 않는다.

- [ ] **Step 5: AI 수동 배포**

기존 검증된 수동 배포 스크립트를 사용한다.

```bash
/Users/phw/bukae-ai/.bukae-memory/ram/20260828043000-a1d3e5/manual-ai-deploy.sh
```

스크립트가 새 image digest를 출력한 뒤 `post_deploy_verify`의 `image_digest`, `worker_container`, `worker_metrics`, `image_retention`이 모두 `PASS`인지 확인한다. 이미 image push까지 완료된 digest에서만 실패하면 출력된 digest를 `IMAGE_DIGEST`로 복사한 뒤 다음 명령을 사용한다.

```bash
/Users/phw/bukae-ai/.bukae-memory/ram/20260828043000-a1d3e5/manual-ai-deploy.sh --resume-digest "$IMAGE_DIGEST"
```

- [ ] **Step 6: 프론트 배포 확인**

PR #218 merge SHA에 대응하는 `Vercel – bukae-analyze` production deployment가 `SUCCESS`인지 확인한다. 배포 실패 시 main을 다시 변경하지 않고 Vercel 로그를 먼저 조사한다.

- [ ] **Step 7: 운영 스모크 확인**

- 새 레퍼런스 분석 1건을 실행한다.
- 프레임워크 해석이 3~5문장의 구체적 줄글인지 확인한다.
- `연출 해석 근거`가 관찰 → 행동·반응·반복 → 해석 지지 이유를 2~4문장으로 연결하는지 확인한다.
- 프레임워크 카드에 타임스탬프가 없고 전체 스크립트에는 남아 있는지 확인한다.

실제 외부 영상 분석은 Gemini 비용과 사용자 데이터 변경을 발생시키므로 자동 실행하지 않고, 배포 후 사용자 화면에서 한 번 확인한다.
