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
            self.assertNotIn("bukae-ai-worker", docker_log.read_text(encoding="utf-8"))

    def test_reconcile_polls_temporal_before_local_ai_deploy_without_backend_or_ssm(self):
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

            event_text = events.read_text(encoding="utf-8")
            self.assertIn("systemctl start --no-block bukae-temporal-stack.service", event_text)
            self.assertIn(
                f"docker compose --project-name bukae-temporal --file {root / 'compose.yaml'} up -d --no-deps --force-recreate temporal",
                event_text,
            )
            self.assertLess(event_text.index("readiness"), event_text.index("ai-deploy"))
            self.assertNotIn("temporal-postgres", event_text)
            self.assertNotIn("bukae-ai-worker", event_text)
            self.assertNotIn("backend", event_text.lower())
            self.assertNotIn("aws", RECONCILE.read_text(encoding="utf-8").lower())
            self.assertNotIn("ssm", RECONCILE.read_text(encoding="utf-8").lower())
            self.assertIn("TEMPORAL_AI_RECONCILE=PASS", result.stdout)

    def test_production_wiring_and_outer_ssm_boundary(self):
        service = SERVICE.read_text(encoding="utf-8")
        install_layout = INSTALL_LAYOUT.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        reconcile = RECONCILE.read_text(encoding="utf-8")
        compose = COMPOSE.read_text(encoding="utf-8")

        self.assertIn("ExecStartPost=/usr/local/sbin/bukae-temporal-only-readiness", service)
        self.assertIn("temporal-only-readiness.sh", install_layout)
        self.assertIn("systemctl start --no-block", reconcile)
        self.assertIn("systemctl is-active", reconcile)
        self.assertIn("TEMPORAL_RECONCILE_POLL_ATTEMPTS:-24", reconcile)
        self.assertIn("TEMPORAL_RECONCILE_POLL_INTERVAL_SECONDS:-5", reconcile)
        self.assertIn("scripts/ai-worker-deploy.sh", reconcile)
        self.assertIn("/usr/local/sbin/bukae-ai-worker-deploy", reconcile)
        self.assertIn('test -x "$ai_worker_deploy"', reconcile)
        self.assertIn("test -x \"$temporal_readiness\"", reconcile)
        self.assertIn("host_ip: 127.0.0.1", compose)
        self.assertIn('published: "7233"', compose)
        self.assertIn("target: 7233", compose)
        self.assertIn("protocol: tcp", compose)
        readiness = TEMPORAL_READINESS.read_text(encoding="utf-8")
        self.assertIn('/dev/tcp/127.0.0.1/7233', readiness)
        self.assertIn('printf "%s:%s->%s"', readiness)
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
        self.assertIn("config --format json", workflow)
        self.assertIn("($ports | length) == 1", workflow)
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
        self.assertIn("aws ssm wait command-executed", workflow)
        self.assertIn("aws ssm get-command-invocation", workflow)


if __name__ == "__main__":
    unittest.main()
