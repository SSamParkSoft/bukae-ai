# Temporal Runtime Guide

This guide covers the helper scripts in `scripts/` for running the GPU-side Temporal server and the `bukae-ai` Temporal worker with background processes and log tails.

## Files

- `scripts/manage_temporal_server.sh`
  - Starts, stops, restarts, checks status, and tails the Temporal dev server.
- `scripts/manage_temporal_worker.sh`
  - Starts, stops, restarts, checks status, and tails the `bukae-ai` Temporal worker.
- `scripts/tail_temporal_stack.sh`
  - Tails both Temporal server and worker logs in one terminal.

## Assumptions

- You are running on the GPU machine as user `bukae`.
- The repo lives at `/home/bukae/bukae-ai`.
- The Temporal runtime home is `/home/bukae/temporal`.
- The Temporal CLI is installed at `/home/bukae/.temporalio/bin/temporal`.
- The worker conda env is named `bukae-ai`.

## Log and PID locations

- Temporal server log: `/home/bukae/temporal/logs/temporal.log`
- Temporal server PID: `/home/bukae/temporal/run/temporal.pid`
- Worker log: `/home/bukae/bukae-ai/logs/bukae-ai-temporal.log`
- Worker PID: `/home/bukae/bukae-ai/run/bukae-ai-temporal.pid`

## One-time setup

```bash
cd /home/bukae/bukae-ai
chmod +x scripts/manage_temporal_worker.sh scripts/manage_temporal_server.sh scripts/tail_temporal_stack.sh
mkdir -p logs run /home/bukae/temporal/logs /home/bukae/temporal/run
```

## Temporal server

Start:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh start
```

Stop:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh stop
```

Restart:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh restart
```

Status:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh status
```

Tail log:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_server.sh tail
```

## `bukae-ai` worker

Start:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh start
```

Stop:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh stop
```

Restart:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh restart
```

Status:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh status
```

Tail log:

```bash
cd /home/bukae/bukae-ai
./scripts/manage_temporal_worker.sh tail
```

Force colored log output when tailing through SSH or a non-interactive shell:

```bash
cd /home/bukae/bukae-ai
BUKAE_LOG_COLOR=always ./scripts/manage_temporal_worker.sh tail
```

Pretty tail JSON worker logs without changing the stored log format:

```bash
cd /home/bukae/bukae-ai
./scripts/tail_worker_pretty.sh
```

## Tail both logs together

```bash
cd /home/bukae/bukae-ai
./scripts/tail_temporal_stack.sh
```

Force colored stack logs:

```bash
cd /home/bukae/bukae-ai
BUKAE_LOG_COLOR=always ./scripts/tail_temporal_stack.sh
```

## Typical workflow

### First boot

1. Start the Temporal server.
2. Verify `7233` is listening.
3. Start the worker.
4. Tail both logs until you see the worker connect cleanly.

### After code changes in `bukae-ai`

1. Restart only the worker.
2. Leave the Temporal server running unless you changed Temporal runtime state or server options.

### After Temporal runtime changes

1. Restart the Temporal server.
2. Restart the worker.

## Troubleshooting

### `address already in use`

- Another process is already bound to `7233`.
- The helper script now tries to recover a missing PID file from the real running Temporal process before starting a new one.
- If the bound process is not the Temporal dev server, the script will fail and print the conflicting PID so you can inspect it.

### `ModuleNotFoundError`

- The conda environment is missing a package.
- Install the missing package into `bukae-ai` and restart the worker.

### Worker starts but stays quiet

- This is often normal.
- The worker may be connected and waiting for workflow tasks.
- Check the EC2 `api-server` side and trigger a workflow to verify end-to-end connectivity.
- A healthy startup should now log worker bootstrap, connect attempt, client connected, and worker registration lines before it goes idle.

### PID file exists but process is gone

- The helper script will remove the stale PID file automatically during `stop`/`status`.
- Run `start` or `restart` after that to relaunch cleanly.

### Duplicate worker processes

- The worker helper now detects duplicate `python -m src.platform.temporal_worker` processes.
- `status` warns when duplicates are present.
- `stop` terminates all matching worker processes so you can relaunch a single clean worker.

## Notes

- The helper scripts use `nohup` and PID files, so they are safe to run from an SSH session.
- `tail -F` is used so log following survives file rotation.
- `127.0.0.1:7233` is always correct for processes that run on the GPU machine itself.
- For the EC2 `api-server`, `127.0.0.1:7233` is correct only when a reverse SSH tunnel terminates on the EC2 host at that address.
- Without a reverse tunnel, the EC2 `api-server` must point at the GPU machine's reachable Temporal address instead.
