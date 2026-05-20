# GPU Reference Planning Smoke Test Notes

## 1. Purpose

This document records the current GPU server connection and smoke-test environment for `bukae-ai`.

Use it when Codex or a developer needs to reproduce the YouTube reference-analysis -> PT1 -> PT2 -> planning -> generation path on the GPU server without re-discovering SSH, Python, repo paths, and runtime assumptions.

Do not store API keys, cookie contents, Supabase keys, or private SSH key material in this document.

## 2. Known Connection

Local SSH alias:

```bash
ssh bukae-gpu
```

Known server facts:

| Item | Value |
| --- | --- |
| Server home | `/home/bukae` |
| Server repo | `/home/bukae/bukae-ai` |
| Python runtime | `/home/bukae/miniconda3/envs/bukae-ai/bin/python` |
| Conda env name | `bukae-ai` |
| Temporal target in `.env` | `127.0.0.1:7233` |
| Temporal namespace | `default` |
| Lifecycle task queue | `project-lifecycle` |
| Persistence task queue | `project-persistence` |

The server does not currently use `./venv/bin/python` for this repo. Use the conda Python path above for direct smoke tests.

## 3. Runtime Binaries

`ffmpeg` and `node` are available under the conda environment bin directory:

```text
/home/bukae/miniconda3/envs/bukae-ai/bin
```

The smoke script prepends the current Python executable directory to `PATH`, so running it with the conda Python should make `ffmpeg` and `node` discoverable.

If a manual command still fails with `FileNotFoundError: ffmpeg`, run with:

```bash
PATH=/home/bukae/miniconda3/envs/bukae-ai/bin:$PATH \
  /home/bukae/miniconda3/envs/bukae-ai/bin/python ...
```

## 4. Deployment Assumption

Local changes are moved to the GPU server through git.

Expected flow:

```bash
# local
cd /Users/sehyeon/bukae/bukae-ai
git status --short
git add <changed-files>
git commit -m "<message>"
git push

# server
ssh bukae-gpu 'cd /home/bukae/bukae-ai && git pull'
```

Do not manually overwrite server files unless explicitly requested. The server may have local runtime files such as cookies, `.env`, logs, temp outputs, or config files that should not be reverted.

## 5. Current Smoke Script

Script:

```text
scripts/run_reference_planning_smoke.py
```

Default test URL:

```text
https://www.youtube.com/shorts/ss-Y6DaE7EY
```

Default output root:

```text
temp/reference_planning_smoke/<run_id>/
```

Output artifacts:

| File | Meaning |
| --- | --- |
| `01_benchmark.json` | Benchmark analysis result |
| `02_pt1_questions.json` | PT1 question result |
| `03_pt2_detail.json` | PT2 detail-gap result |
| `04_planning_finalize.json` | Final planning result |
| `05_generation.json` | Scene/script/filming-guide generation result |

## 6. Server Smoke Commands

Check server repo state:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && git status --short'
ssh bukae-gpu 'cd /home/bukae/bukae-ai && git log -1 --oneline'
```

Run benchmark only:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/run_reference_planning_smoke.py --run-id gpu-youtube-compact-v3 --phase benchmark --duration-sec 60'
```

Run full pipeline reusing the benchmark output from the same `run-id`:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/run_reference_planning_smoke.py --run-id gpu-youtube-compact-v3 --reuse-benchmark --phase full --duration-sec 60'
```

Use a new `--run-id` when validating prompt or runtime changes that should not reuse previous output files.

## 7. Important Observations From 2026-05-04

### 7.1 Python path

`./venv/bin/python` was missing on the GPU server. Direct script runs should use:

```text
/home/bukae/miniconda3/envs/bukae-ai/bin/python
```

### 7.2 `ffmpeg` PATH

An earlier direct benchmark run failed because non-interactive SSH did not expose `ffmpeg` on `PATH`.

The script now prepends `Path(sys.executable).parent` to `PATH`, so this should be fixed when using the conda Python.

### 7.3 Supabase upload failures may be non-blocking

During a benchmark run, Supabase Storage upload returned `HTTP/2 402 Payment Required` for some media artifacts. The pipeline logged warnings and continued.

Interpret this as an artifact-upload/billing or storage issue, not necessarily as benchmark-analysis failure.

### 7.4 Deep-dive prompt compaction target

Before compact deep-dive evidence was introduced, the benchmark deep-dive prompt was observed around:

```text
prompt_length=150749
prompt_tokens=61611
elapsed_ms=39527
benchmark_scene_count=32
```

After deploying the compact deep-dive prompt, verify that logs show substantially smaller prompt size and include compact evidence metrics such as:

```text
compact_scene_count
compact_evidence_length
benchmark_scene_count
```

Expected direction:

- `compact_scene_count` should be at most 8.
- `prompt_length` and token count should be much lower than the previous 150k-character / 61k-token run.
- The prompt version should be the compact deep-dive version currently in the repo.

### 7.5 Product-promotion generation scene count

Product promotion generation intentionally targets the 4-scene contract:

1. Hook
2. Context / Problem
3. Proof / Story / Demonstration
4. CTA / Closing

Do not compare this count directly against the benchmark's physical scene or cut count. A source video with 32 cuts can still validly generate a 4-scene product-promotion plan.

## 8. Quick Diagnosis Checklist

If benchmark fails:

- Confirm the server has the latest git commit.
- Confirm conda Python is used.
- Confirm `ffmpeg` and `node` are visible from the conda env bin.
- Confirm YouTube cookies exist and are fresh if the downloader is blocked.
- Check whether Supabase upload failure is only a warning or an actual hard failure.

If deep dive is still too slow or too large:

- Confirm the prompt version is the compact version.
- Use a fresh `--run-id` to avoid reusing old benchmark JSON.
- Inspect logs for `compact_scene_count` and `compact_evidence_length`.

If full generation fails:

- Inspect `temp/reference_planning_smoke/<run_id>/04_planning_finalize.json`.
- Inspect `temp/reference_planning_smoke/<run_id>/05_generation.json` if it exists.
- Check whether the failure is validation-related, LLM timeout-related, or artifact-shape-related.

## 9. Security Notes

- `.env` is server-local and should not be committed.
- `youtube_cookies.txt` and platform cookie files are sensitive and should not be committed.
- SSH private keys should stay outside the repo.
- Logs may contain project IDs, user emails, signed URLs, or prompt fragments. Do not paste full logs into public documents.
