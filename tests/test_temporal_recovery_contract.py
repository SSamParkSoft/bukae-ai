import os
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
TEMPORAL_READINESS = REPO / "ops" / "production" / "scripts" / "temporal-only-readiness.sh"
RECONCILE = REPO / "ops" / "production" / "scripts" / "reconcile-temporal-ai.sh"
SERVICE = REPO / "ops" / "production" / "systemd" / "bukae-temporal-stack.service"
INSTALL_LAYOUT = REPO / "ops" / "production" / "scripts" / "install-layout.sh"
ROLE_BOOTSTRAP = REPO / "ops" / "production" / "scripts" / "role-bootstrap.sh"
WORKFLOW = REPO / ".github" / "workflows" / "deploy-ai-worker.yml"
COMPOSE = REPO / "ops" / "production" / "compose.yaml"


def _make_executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class TemporalRecoveryContractTest(unittest.TestCase):
    def test_temporal_only_readiness_passes_without_healthy_ai_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            docker_log = root / "docker.log"
            namespace_ready = _make_executable(
                root / "namespace-ready",
                "#!/usr/bin/env bash\nprintf 'NAMESPACE=PASS\\n'\n",
            )
            (root / "compose.yaml").write_text("services: {}\n", encoding="utf-8")
            _make_executable(
                bin_dir / "docker",
                """#!/usr/bin/env python3
import os
import sys
args = sys.argv[1:]
with open(os.environ['DOCKER_LOG'], 'a', encoding='utf-8') as handle:
    handle.write(' '.join(args) + '\\n')
if args and args[0] == 'compose':
    raise SystemExit(0)
if args and args[0] == 'inspect':
    target = args[-1]
    if target == 'bukae-temporal':
        if 'HostConfig.PortBindings' in args[args.index('--format') + 1]:
            print('127.0.0.1:7233->7233/tcp')
        else:
            print('running')
    elif target == 'bukae-temporal-postgres':
        print('running')
    else:
        print('stopped')
        raise SystemExit(1)
""",
            )
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 7233))
            listener.listen(1)
            environment = os.environ | {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "DOCKER_LOG": str(docker_log),
                "TEMPORAL_ROOT": str(root),
                "TEMPORAL_NAMESPACE_READY_PATH": str(namespace_ready),
            }
            result = subprocess.run(
                ["bash", str(TEMPORAL_READINESS)],
                env=environment,
                text=True,
                capture_output=True,
                check=True,
            )
            listener.close()

            self.assertIn("TEMPORAL_ONLY_READINESS=PASS", result.stdout)
            docker_commands = docker_log.read_text(encoding="utf-8")
            self.assertIn('printf "%s:%s->%s"', docker_commands)
            self.assertNotIn('printf \\\"%s:%s->%s\\\"', docker_commands)
            self.assertNotIn("bukae-ai-worker", docker_commands)

    def test_reconcile_polls_temporal_without_local_ai_deploy_or_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            events = root / "events.log"
            _make_executable(
                bin_dir / "systemctl",
                """#!/usr/bin/env bash
printf 'systemctl %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == start ]]; then exit 0; fi
if [[ "$1" == is-active ]]; then printf 'active\\n'; exit 0; fi
exit 1
""",
            )
            _make_executable(
                bin_dir / "docker",
                """#!/usr/bin/env bash
printf 'docker %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == inspect ]]; then
  printf '0.0.0.0:7233->7233/tcp\\n'
  exit 0
fi
if [[ "$1" == compose ]]; then exit 0; fi
exit 1
""",
            )
            readiness = _make_executable(
                root / "temporal-only-readiness",
                """#!/usr/bin/env bash
count_file="${EVENTS_LOG}.count"
count="$(cat "$count_file" 2>/dev/null || printf '0')"
count=$((count + 1))
printf '%s' "$count" > "$count_file"
printf 'readiness-%s\\n' "$count" >> "$EVENTS_LOG"
if (( count < 3 )); then
  printf 'TEMPORAL_ONLY_READINESS=BLOCKED:startup\\n' >&2
  exit 1
fi
printf 'TEMPORAL_ONLY_READINESS=PASS\\n'
""",
            )
            ai_deploy = _make_executable(
                root / "ai-worker-deploy",
                """#!/usr/bin/env bash
printf 'ai-deploy\\n' >> "$EVENTS_LOG"
""",
            )
            environment = os.environ | {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "EVENTS_LOG": str(events),
                "TEMPORAL_ONLY_READINESS_PATH": str(readiness),
                "AI_WORKER_DEPLOY_SCRIPT": str(ai_deploy),
                "DOCKER_BIN": str(bin_dir / "docker"),
                "TEMPORAL_COMPOSE_FILE": str(root / "compose.yaml"),
                "TEMPORAL_RECONCILE_POLL_ATTEMPTS": "5",
                "TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS": "1",
            }
            result = subprocess.run(
                ["bash", str(RECONCILE)],
                env=environment,
                text=True,
                capture_output=True,
                check=True,
            )

            event_text = events.read_text(encoding="utf-8")
            self.assertIn("systemctl start --no-block bukae-temporal-stack.service", event_text)
            self.assertIn(
                f"docker compose --project-name bukae-temporal --file {root / 'compose.yaml'} up -d --no-deps --force-recreate temporal",
                event_text,
            )
            self.assertIn("readiness-1", event_text)
            self.assertIn("readiness-2", event_text)
            self.assertNotIn("ai-deploy", event_text)
            self.assertNotIn("backend", event_text.lower())
            self.assertNotIn("aws", RECONCILE.read_text(encoding="utf-8").lower())
            self.assertNotIn("ssm", RECONCILE.read_text(encoding="utf-8").lower())
            self.assertNotIn("temporal-postgres", event_text)
            self.assertNotIn("bukae-ai-worker", event_text)
            self.assertIn("TEMPORAL_AI_RECONCILE=PASS", result.stdout)
            self.assertIn("REMOTE_PHASE=temporal_reconcile", result.stdout)

    def test_reconcile_recreates_once_for_exact_binding_with_broken_host_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            events = root / "events.log"
            _make_executable(
                bin_dir / "timeout",
                """#!/usr/bin/env bash
printf 'timeout %s\\n' "$*" >> "$EVENTS_LOG"
exit 1
""",
            )
            _make_executable(
                bin_dir / "systemctl",
                """#!/usr/bin/env bash
printf 'systemctl %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == start ]]; then exit 0; fi
if [[ "$1" == is-active ]]; then printf 'active\\n'; exit 0; fi
exit 1
""",
            )
            _make_executable(
                bin_dir / "docker",
                """#!/usr/bin/env bash
printf 'docker %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == inspect ]]; then
  printf '127.0.0.1:7233->7233/tcp\\n'
  exit 0
fi
if [[ "$1" == compose ]]; then exit 0; fi
exit 1
""",
            )
            readiness = _make_executable(
                root / "temporal-only-readiness",
                """#!/usr/bin/env bash
printf 'readiness\\n' >> "$EVENTS_LOG"
printf 'TEMPORAL_ONLY_READINESS=PASS\\n'
""",
            )
            ai_deploy = _make_executable(
                root / "ai-worker-deploy",
                """#!/usr/bin/env bash
printf 'ai-deploy\\n' >> "$EVENTS_LOG"
""",
            )
            environment = os.environ | {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "EVENTS_LOG": str(events),
                "TEMPORAL_ONLY_READINESS_PATH": str(readiness),
                "AI_WORKER_DEPLOY_SCRIPT": str(ai_deploy),
                "DOCKER_BIN": str(bin_dir / "docker"),
                "TEMPORAL_COMPOSE_FILE": str(root / "compose.yaml"),
                "TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS": "2",
                "TEMPORAL_RECONCILE_POLL_ATTEMPTS": "1",
                "TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS": "1",
            }
            result = subprocess.run(
                ["bash", str(RECONCILE)],
                env=environment,
                text=True,
                capture_output=True,
                check=True,
            )

            event_lines = events.read_text(encoding="utf-8").splitlines()
            event_text = "\n".join(event_lines)
            self.assertIn("timeout 2 bash -c exec 3<>/dev/tcp/127.0.0.1/7233", event_text)
            recreate = "docker compose --project-name bukae-temporal --file " + str(root / "compose.yaml") + " up -d --no-deps --force-recreate temporal"
            self.assertEqual(event_lines.count(recreate), 1)
            self.assertLess(event_lines.index(recreate), event_lines.index("systemctl start --no-block bukae-temporal-stack.service"))
            self.assertNotIn("ai-deploy", event_text)
            self.assertNotIn("temporal-postgres", event_text)
            self.assertNotIn("backend", event_text.lower())
            self.assertNotIn("bukae-ai-worker", event_text)
            self.assertIn("TEMPORAL_AI_RECONCILE=PASS", result.stdout)

    def test_temporal_markers_are_allowlisted_and_readiness_failures_are_explicit(self):
        readiness = TEMPORAL_READINESS.read_text(encoding="utf-8")
        reconcile = RECONCILE.read_text(encoding="utf-8")
        for source in (readiness, reconcile):
            self.assertIn("REMOTE_PHASE", source)
            self.assertIn("REMOTE_GATE", source)
            self.assertIn("REMOTE_RESULT", source)
            self.assertIn("REMOTE_REASON", source)
            self.assertIn("artifact_stage|temporal_reconcile|ai_rollout|post_deploy_verify", source)
            self.assertIn("PASS|BLOCKED|SKIPPED|ROLLED_BACK", source)
        self.assertIn("cluster_health", readiness)
        self.assertIn("namespace", readiness)
        self.assertIn("connection_refused", readiness)
        self.assertNotIn("AI_WORKER_DEPLOY_SCRIPT", reconcile)
        self.assertNotIn("bukae-ai-worker-deploy", reconcile)

    def test_reconcile_fails_closed_without_ai_deploy_after_persistent_temporal_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            events = root / "events.log"
            _make_executable(
                bin_dir / "systemctl",
                """#!/usr/bin/env bash
printf 'systemctl %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == start ]]; then exit 0; fi
if [[ "$1" == is-active ]]; then printf 'active\\n'; exit 0; fi
exit 1
""",
            )
            _make_executable(
                bin_dir / "docker",
                """#!/usr/bin/env bash
printf 'docker %s\\n' "$*" >> "$EVENTS_LOG"
if [[ "$1" == inspect ]]; then
  printf '127.0.0.1:7233->7233/tcp\\n'
  exit 0
fi
if [[ "$1" == compose ]]; then exit 0; fi
exit 1
""",
            )
            readiness = _make_executable(
                root / "temporal-only-readiness",
                """#!/usr/bin/env bash
printf 'readiness\\n' >> "$EVENTS_LOG"
printf 'REMOTE_PHASE=temporal_reconcile REMOTE_GATE=cluster_health REMOTE_RESULT=BLOCKED REMOTE_REASON=cluster_health\\n' >&2
printf 'TEMPORAL_ONLY_READINESS=BLOCKED:cluster_health\\n' >&2
exit 1
""",
            )
            ai_deploy = _make_executable(
                root / "ai-worker-deploy",
                """#!/usr/bin/env bash
printf 'ai-deploy\\n' >> "$EVENTS_LOG"
""",
            )
            environment = os.environ | {
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "EVENTS_LOG": str(events),
                "TEMPORAL_ONLY_READINESS_PATH": str(readiness),
                "AI_WORKER_DEPLOY_SCRIPT": str(ai_deploy),
                "DOCKER_BIN": str(bin_dir / "docker"),
                "TEMPORAL_COMPOSE_FILE": str(root / "compose.yaml"),
                "TEMPORAL_RECONCILE_POLL_ATTEMPTS": "2",
                "TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS": "1",
            }
            result = subprocess.run(
                ["bash", str(RECONCILE)],
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 1)
            self.assertIn("TEMPORAL_AI_RECONCILE=BLOCKED:temporal_not_ready", result.stderr)
            self.assertIn("REMOTE_GATE=cluster_health REMOTE_RESULT=BLOCKED REMOTE_REASON=cluster_health", result.stderr)
            self.assertNotIn("REMOTE_GATE=container_state REMOTE_RESULT=BLOCKED", result.stderr)
            event_text = events.read_text(encoding="utf-8")
            self.assertEqual(event_text.splitlines().count("readiness"), 2)
            self.assertNotIn("ai-deploy", event_text)

    def test_production_wiring_and_outer_ssm_boundary(self):
        service = SERVICE.read_text(encoding="utf-8")
        install_layout = INSTALL_LAYOUT.read_text(encoding="utf-8")
        role_bootstrap = ROLE_BOOTSTRAP.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        reconcile = RECONCILE.read_text(encoding="utf-8")
        compose = COMPOSE.read_text(encoding="utf-8")

        self.assertIn("Environment=AI_IMAGE_REFERENCE=diagnostic/disabled@sha256:0000000000000000000000000000000000000000000000000000000000000000", service)
        self.assertIn("ExecStart=/usr/bin/docker compose --project-name bukae-temporal --file /etc/bukae-temporal/compose.yaml up -d --no-deps temporal", service)
        self.assertNotIn("temporal-postgres temporal", service)
        self.assertNotIn("ai-worker", service)
        self.assertIn("ExecStartPost=/usr/bin/env bash -c 'for attempt in $(seq 1 60); do /usr/local/sbin/bukae-temporal-only-readiness && exit 0; sleep 5; done; exit 1'", service)
        self.assertIn('user: "1000:1000"', compose)
        temporal_service = compose.split("  temporal:\n", 1)[1].split("  temporal-admin-tools:\n", 1)[0]
        postgres_service = compose.split("  temporal-postgres:\n", 1)[1].split("  temporal:\n", 1)[0]
        admin_service = compose.split("  temporal-admin-tools:\n", 1)[1].split("  ai-worker:\n", 1)[0]
        worker_service = compose.split("  ai-worker:\n", 1)[1].split("\nnetworks:\n", 1)[0]
        self.assertIn("networks: [temporal-private, temporal-host-publish]", temporal_service)
        self.assertNotIn("temporal-host-publish", postgres_service)
        self.assertNotIn("temporal-host-publish", admin_service)
        self.assertNotIn("temporal-host-publish", worker_service)
        self.assertIn("temporal-private:\n    name: bukae-temporal-net\n    internal: true", compose)
        self.assertIn("temporal-host-publish:\n    name: bukae-temporal-host-publish", compose)
        self.assertIn("secret_gid=1000", role_bootstrap)
        self.assertIn("stat -c '%u:%g:%a'", role_bootstrap)
        self.assertIn('== "0:${secret_gid}:640"', role_bootstrap)
        self.assertNotIn("0:600", role_bootstrap)
        self.assertIn("temporal-only-readiness.sh", install_layout)
        self.assertIn("systemctl start --no-block", reconcile)
        self.assertIn("systemctl is-active", reconcile)
        self.assertIn("HostConfig.PortBindings", reconcile)
        self.assertIn("--no-deps --force-recreate temporal", reconcile)
        self.assertIn("TEMPORAL_RECONCILE_POLL_ATTEMPTS:-60", reconcile)
        self.assertIn("TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS:-5", reconcile)
        self.assertIn('host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"', reconcile)
        self.assertIn('timeout "$host_probe_timeout_seconds" bash -c', reconcile)
        self.assertIn("test -x \"$temporal_readiness\"", reconcile)
        self.assertIn("host_ip: 127.0.0.1", compose)
        self.assertIn('published: "7233"', compose)
        self.assertIn("target: 7233", compose)
        self.assertIn("protocol: tcp", compose)
        readiness = TEMPORAL_READINESS.read_text(encoding="utf-8")
        self.assertIn("/dev/tcp/127.0.0.1/7233", readiness)
        self.assertIn('host_probe_timeout_seconds="${TEMPORAL_HOST_PROBE_TIMEOUT_SECONDS:-2}"', readiness)
        self.assertIn('timeout "$host_probe_timeout_seconds" bash -c', readiness)
        self.assertIn("operator cluster health --address temporal:7233", readiness)
        self.assertIn("base64 < scripts/ai-worker-deploy.sh | tr -d '\\n'", workflow)
        self.assertIn("base64 < ops/production/scripts/reconcile-temporal-ai.sh | tr -d '\\n'", workflow)
        self.assertIn("base64 < ops/production/scripts/temporal-only-readiness.sh | tr -d '\\n'", workflow)
        self.assertIn("base64 < ops/production/systemd/bukae-temporal-stack.service | tr -d '\\n'", workflow)
        self.assertIn("sha256sum ops/production/scripts/temporal-only-readiness.sh", workflow)
        self.assertIn("sha256sum ops/production/scripts/reconcile-temporal-ai.sh", workflow)
        self.assertIn("sha256sum scripts/ai-worker-deploy.sh", workflow)
        self.assertIn("sha256sum ops/production/compose.yaml", workflow)
        self.assertIn("sha256sum -c -", workflow)
        self.assertIn("atomic_install", workflow)
        self.assertIn("atomic_install \"${artifact_dir}/compose.yaml\" /etc/bukae-temporal/compose.yaml 600", workflow)
        self.assertIn('export AI_IMAGE_REFERENCE="${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}"', workflow)
        self.assertIn("docker compose --project-name bukae-temporal --file /etc/bukae-temporal/compose.yaml config", workflow)
        self.assertIn("port_section_count", workflow)
        self.assertIn("port_entry_count", workflow)
        self.assertIn('ingress|127.0.0.1|7233|"7233"|tcp', workflow)
        self.assertNotIn("/usr/bin/jq", workflow)
        self.assertIn("/usr/bin/docker compose --project-name bukae-temporal --file /etc/bukae-temporal/compose.yaml up -d --no-deps temporal", workflow)
        self.assertIn("mv -f \"${temporary}\" \"${destination}\"", workflow)
        self.assertIn("install -o root -g root -m \"${mode}\"", workflow)
        self.assertIn("bukae-temporal-only-readiness 700", workflow)
        self.assertIn("bukae-reconcile-temporal-ai 700", workflow)
        self.assertIn("bukae-ai-worker-deploy 700", workflow)
        self.assertIn("bukae-temporal-stack.service 644", workflow)
        self.assertIn("/usr/local/sbin/bukae-temporal-only-readiness", workflow)
        self.assertIn("/usr/local/sbin/bukae-reconcile-temporal-ai", workflow)
        self.assertIn("/usr/local/sbin/bukae-ai-worker-deploy", workflow)
        self.assertIn("systemctl daemon-reload", workflow)
        self.assertIn("aws ssm get-command-invocation", workflow)
        self.assertIn("for attempt in $(seq 1 72); do", workflow)
        self.assertIn("sleep 5", workflow)
        self.assertNotIn("aws ssm wait command-executed", workflow)


if __name__ == "__main__":
    unittest.main()
