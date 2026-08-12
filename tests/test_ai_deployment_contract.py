import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "deploy-ai-worker.yml"
DEPLOY_SCRIPT = REPO / "scripts" / "ai-worker-deploy.sh"
DOCKERFILE = REPO / "Dockerfile"
REQUIREMENTS = REPO / "requirements.txt"
IMAGE_RUNTIME_SMOKE = REPO / "scripts" / "check_ai_worker_image_runtime.sh"
OPERATIONS_DOC = REPO / "docs" / "operations" / "ai-worker-ci-cd.md"


class AiDeploymentContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.deploy_script = DEPLOY_SCRIPT.read_text(encoding="utf-8")
        cls.dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        cls.requirements = REQUIREMENTS.read_text(encoding="utf-8")
        cls.image_runtime_smoke = IMAGE_RUNTIME_SMOKE.read_text(encoding="utf-8")
        cls.operations_doc = OPERATIONS_DOC.read_text(encoding="utf-8")

    def test_main_push_ci_publish_and_protected_deploy_gate(self):
        self.assertIn("pull_request:", self.workflow)
        self.assertIn("branches:\n      - main", self.workflow)
        self.assertIn("needs: publish", self.workflow)
        self.assertIn("vars.AI_CD_ENABLED == 'true'", self.workflow)
        self.assertIn("push: true", self.workflow)
        self.assertIn("platforms: linux/amd64", self.workflow)
        self.assertNotIn("AI_CD_ENABLED: true", self.workflow)
        self.assertIn("workflow_dispatch:", self.workflow)

    def test_ssm_boundary_is_ai_only_and_host_locked(self):
        self.assertIn("aws ssm send-command", self.workflow)
        self.assertIn("--document-name AWS-RunShellScript", self.workflow)
        self.assertIn("AI_IMAGE_REPOSITORY", self.workflow)
        self.assertIn("/var/lock/bukae-deploy.lock", self.deploy_script)
        self.assertIn("flock -w 900", self.deploy_script)
        self.assertIn("container_name=\"bukae-ai-worker\"", self.deploy_script)
        self.assertNotIn("docker compose", self.deploy_script)
        self.assertNotIn("docker system prune", self.deploy_script)
        self.assertNotIn("down -v", self.deploy_script)

    def test_ssm_uses_exact_checkout_json_wait_and_sanitized_status(self):
        self.assertIn("ref: " + "$" + "{{ github.sha }}", self.workflow)
        for source in (
            "scripts/ai-worker-deploy.sh",
            "ops/production/scripts/reconcile-temporal-ai.sh",
            "ops/production/scripts/temporal-only-readiness.sh",
            "ops/production/systemd/bukae-temporal-stack.service",
            "ops/production/compose.yaml",
        ):
            self.assertIn(f"base64 < {source} | tr -d '\\n'", self.workflow)
        self.assertNotIn('payload="$(cat ', self.workflow)
        self.assertIn("mktemp -d /var/tmp/bukae-ai-artifacts.XXXXXX", self.workflow)
        self.assertIn("sha256sum -c -", self.workflow)
        self.assertIn("compose_sha256", self.workflow)
        self.assertIn("atomic_install \"${artifact_dir}/compose.yaml\" /etc/bukae-temporal/compose.yaml 600", self.workflow)
        self.assertIn('export AI_IMAGE_REFERENCE="${AI_IMAGE_REPOSITORY}@${AI_IMAGE_DIGEST}"', self.workflow)
        self.assertIn("docker compose --project-name bukae-temporal --file /etc/bukae-temporal/compose.yaml config", self.workflow)
        self.assertIn("port_section_count", self.workflow)
        self.assertIn("port_entry_count", self.workflow)
        self.assertIn('ingress|127.0.0.1|7233|"7233"|tcp', self.workflow)
        self.assertNotIn("/usr/bin/jq", self.workflow)
        self.assertIn("/usr/bin/docker compose --project-name bukae-temporal --file /etc/bukae-temporal/compose.yaml up -d --no-deps temporal", self.workflow)
        self.assertIn("set -euo pipefail", self.workflow)
        self.assertIn("artifact_dir=", self.workflow)
        checksum_index = self.workflow.index("sha256sum -c -")
        self.assertLess(checksum_index, self.workflow.index("atomic_install"))
        self.assertLess(checksum_index, self.workflow.index("systemctl daemon-reload"))
        self.assertLess(checksum_index, self.workflow.index("/usr/bin/env bash /usr/local/sbin/bukae-reconcile-temporal-ai"))
        metadata_index = self.workflow.index("secret_paths=(")
        self.assertGreater(metadata_index, checksum_index)
        self.assertIn("chown 0:1000", self.workflow)
        self.assertIn("chmod 640", self.workflow)
        self.assertIn("stat -c '%u:%g:%a'", self.workflow)
        self.assertIn("= '0:1000:640'", self.workflow)
        self.assertLess(metadata_index, self.workflow.index("atomic_install"))
        self.assertLess(metadata_index, self.workflow.index("systemctl daemon-reload"))
        self.assertLess(metadata_index, self.workflow.index("/usr/bin/env bash /usr/local/sbin/bukae-reconcile-temporal-ai"))
        self.assertIn("exec /usr/bin/env bash -s <<'REMOTE_BASH'", self.workflow)
        self.assertLess(
            self.workflow.index("exec /usr/bin/env bash -s <<'REMOTE_BASH'"),
            self.workflow.index("artifact_dir=\"$(mktemp -d /var/tmp/bukae-ai-artifacts.XXXXXX)\""),
        )
        self.assertIn("/usr/bin/env bash /usr/local/sbin/bukae-reconcile-temporal-ai", self.workflow)
        self.assertIn('rm -rf "${artifact_dir}"', self.workflow)
        self.assertIn("parameters_json=\"$(jq -n --arg command \"$commands\" '{commands:[$command]}')\"", self.workflow)
        self.assertIn("--parameters \"$parameters_json\"", self.workflow)
        self.assertIn("command_id=\"$(aws ssm send-command", self.workflow)
        self.assertIn("aws ssm get-command-invocation", self.workflow)
        self.assertIn("for attempt in $(seq 1 72); do", self.workflow)
        self.assertIn("sleep 5", self.workflow)
        self.assertNotIn("aws ssm wait command-executed", self.workflow)
        self.assertIn("StatusDetails:StatusDetails", self.workflow)
        self.assertIn("remote_status\" = Success", self.workflow)
        self.assertNotIn('--parameters "commands=', self.workflow)

    def test_deployment_has_ordered_secret_safe_remote_phases_and_marker_filter(self):
        phase_a = self.workflow.index("Stage artifacts and reconcile Temporal through SSM")
        phase_b = self.workflow.index("Deploy immutable AI worker through SSM")
        phase_c = self.workflow.index("Verify AI worker availability through SSM")
        self.assertLess(phase_a, phase_b)
        self.assertLess(phase_b, phase_c)
        for field in ("REMOTE_PHASE", "REMOTE_GATE", "REMOTE_RESULT", "REMOTE_REASON"):
            self.assertIn(field, self.workflow)
        for value in (
            "artifact_stage", "temporal_reconcile", "ai_rollout", "post_deploy_verify",
            "artifact_checksum", "host_listener", "cluster_health", "namespace",
            "image_digest", "worker_metrics", "worker_logs", "rollback",
            "PASS", "BLOCKED", "SKIPPED", "ROLLED_BACK", "invalid_marker",
        ):
            self.assertIn(value, self.workflow)
        self.assertIn("StandardOutputContent", self.workflow)
        self.assertIn("StandardErrorContent", self.workflow)
        self.assertIn("invalid_marker", self.workflow)
        self.assertNotIn("printf '%s\\n' \"$invocation_json\"", self.workflow)

    def test_temporal_failure_cannot_invoke_ai_and_post_deploy_excludes_analysis(self):
        phase_a = self.workflow.index("Stage artifacts and reconcile Temporal through SSM")
        phase_b = self.workflow.index("Deploy immutable AI worker through SSM")
        phase_c = self.workflow.index("Verify AI worker availability through SSM")
        temporal_phase = self.workflow[phase_a:phase_b]
        ai_phase = self.workflow[phase_b:phase_c]
        post_deploy_phase = self.workflow[phase_c:]
        self.assertNotIn("/usr/bin/env bash /usr/local/sbin/bukae-ai-worker-deploy", temporal_phase)
        self.assertNotIn("AI_WORKER_DEPLOY_SCRIPT", temporal_phase)
        self.assertIn("bukae-ai-worker-deploy", ai_phase)
        self.assertIn("AI_READINESS=PASS", post_deploy_phase)
        self.assertIn("{{.Config.Image}}", post_deploy_phase)
        self.assertNotIn("{{join .RepoDigests", post_deploy_phase)
        self.assertIn("bukae_worker_up 1", post_deploy_phase)
        self.assertIn("bukae_temporal_client_up 1", post_deploy_phase)
        self.assertNotIn("emit_remote_marker post_deploy_verify worker_logs", post_deploy_phase)
        self.assertIn("emit_remote_marker ai_rollout worker_logs PASS none", ai_phase)
        self.assertNotIn("analysis", post_deploy_phase.lower())

    def test_post_deploy_retains_only_current_tagged_worker_image(self):
        phase_c = self.workflow.index("Verify AI worker availability through SSM")
        post_deploy_phase = self.workflow[phase_c:]
        retention_index = post_deploy_phase.index("retain_current_worker_image")
        self.assertGreater(retention_index, post_deploy_phase.index("AI_READINESS=PASS"))
        for expected in (
            "docker inspect --format '{{.Image}}' bukae-ai-worker",
            "docker image ls --no-trunc",
            "docker image rm",
            "*/bukae-ai-worker",
            "sort -u",
            "${#worker_image_ids[@]}",
            "image_retention",
            "image_in_use",
            "retention_mismatch",
        ):
            self.assertIn(expected, post_deploy_phase)
        retention_phase = post_deploy_phase[retention_index:]
        for forbidden in (
            "--force",
            "docker image prune",
            "docker system prune",
            "docker container",
            "docker volume",
            "docker rm",
            "docker stop",
            "docker start",
            "docker create",
            "docker run",
        ):
            self.assertNotIn(forbidden, retention_phase)

    def test_automatic_deploy_keeps_bounded_rollback_without_idle_gate(self):
        self.assertNotIn("idle-approved-until", self.deploy_script)
        self.assertNotIn("AI_DEPLOY_GATE_PATH", self.deploy_script)
        self.assertNotIn("approved_until", self.deploy_script)
        self.assertNotIn("approval_id", self.deploy_script)
        self.assertIn("docker stop --time 60", self.deploy_script)
        self.assertIn("old_image_id", self.deploy_script)
        self.assertIn("RESTORED_PREVIOUS_IMAGE", self.deploy_script)
        self.assertNotIn("running_activities", self.deploy_script)
        self.assertNotIn("worker_running_activities", self.deploy_script)
        self.assertIn("pulled_repo_digest", self.deploy_script)
        self.assertIn("startup_log", self.deploy_script)
        self.assertIn("Temporal worker 등록 완료:.*ProjectWorkflow", self.deploy_script)
        self.assertIn("ReferenceIntelligenceAiWorker 등록 완료", self.deploy_script)
        self.assertIn("FIRST_DEPLOY_NO_PREVIOUS_IMAGE", self.deploy_script)

    def test_pull_preflight_is_single_bounded_and_reports_only_fixed_failures(self):
        self.assertNotIn("pull_attempts=", self.deploy_script)
        self.assertNotIn("pull_backoff_seconds=", self.deploy_script)
        self.assertIn("pull_timeout_seconds=210", self.deploy_script)
        self.assertIn('timeout "${pull_timeout_seconds}" docker pull "${image}"', self.deploy_script)
        self.assertIn("image_pull", self.deploy_script)
        self.assertIn("image_digest", self.deploy_script)
        self.assertIn("existing_worker_stop", self.deploy_script)
        self.assertIn("helper_exit:unhandled_exit", self.deploy_script)
        self.assertIn("trap on_exit EXIT", self.deploy_script)
        self.assertLess(
            self.deploy_script.index("pull_verified_image"),
            self.deploy_script.index('if [ "${has_previous}" = true ]; then'),
        )
        self.assertIn('status_file="/var/lib/bukae-ai-worker/rollback/status-$DEPLOY_RUN_ID.json"', self.workflow)
        self.assertIn('REMOTE_GATE=remote_output REMOTE_RESULT=BLOCKED REMOTE_REASON=invalid_marker', self.workflow)
        self.assertIn("grep -Fxq 'REMOTE_PHASE=ai_rollout REMOTE_GATE=image_pull REMOTE_RESULT=BLOCKED REMOTE_REASON=image_pull' \"$rollout_log\"", self.workflow)
        self.assertIn("REMOTE_GATE=helper_exit REMOTE_RESULT=BLOCKED REMOTE_REASON=unhandled_exit", self.workflow)
        self.assertIn("grep -Fxq 'REMOTE_PHASE=ai_rollout REMOTE_GATE=helper_exit REMOTE_RESULT=BLOCKED REMOTE_REASON=unhandled_exit' \"$rollout_log\"", self.workflow)
        self.assertIn("grep -qx '{\"phase\":\"ai_rollout\",\"gate\":\"helper_exit\",\"reason\":\"unhandled_exit\"}' \"$status_file\"", self.workflow)
        self.assertNotIn('cat "$rollout_log"', self.workflow)
        self.assertIn('status_file="${rollback_dir}/status-${DEPLOY_RUN_ID}.json"', self.deploy_script)
        self.assertIn('write_status started none', self.deploy_script)
        self.assertIn('emit_failure_marker image_pull', self.deploy_script)

    def test_runtime_limits_labels_and_protected_diagnostics(self):
        for expected in (
            "create --name",
            "docker network connect",
            "--network host",
            "--read-only",
            "--tmpfs /tmp/bukae-ai",
            "--restart unless-stopped",
            "--pids-limit 256",
            "--cpus 1.0",
            "--memory 512m",
            "--memory-swap 768m",
            "--log-opt max-size=50m",
            "--log-opt max-file=5",
            "com.bukae.service=bukae-ai-worker",
            "com.bukae.slot=active",
            "com.bukae.version=",
            "chmod 600",
        ):
            self.assertIn(expected, self.deploy_script)

    def test_work_root_is_non_root_owned_in_image_and_tmpfs(self):
        tmpfs_contract = "--tmpfs /tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m"
        self.assertEqual(self.deploy_script.count(tmpfs_contract), 2)
        self.assertIn(
            "install --directory --owner=10001 --group=10001 --mode=0750 /tmp/bukae-ai",
            self.dockerfile,
        )
        self.assertLess(self.dockerfile.index("/tmp/bukae-ai"), self.dockerfile.index("USER bukae"))

    def test_ytdlp_ejs_runtime_is_pinned_and_smoke_tested_offline(self):
        self.assertIn("yt-dlp[default]==2026.7.4", self.requirements)
        self.assertIn("FROM --platform=${TARGETPLATFORM} debian:bookworm-slim AS deno-runtime", self.dockerfile)
        self.assertIn("ARG DENO_VERSION=2.4.0", self.dockerfile)
        self.assertIn(
            "ARG DENO_SHA256=87666ac59907bcfd63948c61169fcaf3a853962ddf575de2b564541f78dace69",
            self.dockerfile,
        )
        self.assertIn("sha256sum --check", self.dockerfile)
        self.assertIn("COPY --from=deno-runtime /opt/deno/deno /usr/local/bin/deno", self.dockerfile)
        self.assertIn("TMPDIR=/tmp/bukae-ai", self.dockerfile)
        self.assertIn("DENO_DIR=/tmp/bukae-ai/deno", self.dockerfile)
        self.assertIn("XDG_CACHE_HOME=/tmp/bukae-ai/cache", self.dockerfile)
        final_apt_install = "ca-certificates ffmpeg"
        self.assertLess(
            self.dockerfile.index(final_apt_install),
            self.dockerfile.index("TMPDIR=/tmp/bukae-ai"),
        )
        self.assertNotIn("install.sh | sh", self.dockerfile)
        self.assertIn("load: true", self.workflow)
        self.assertIn("scripts/check_ai_worker_image_runtime.sh", self.workflow)
        self.assertIn(
            'test "$(yt-dlp --version)" = "2026.07.04"',
            self.image_runtime_smoke,
        )

    def test_tiktok_cookie_mount_is_root_controlled_and_fail_closed(self):
        self.assertIn('tiktok_cookie_host_path="${AI_TIKTOK_COOKIES_HOST_PATH:-/etc/bukae-ai-worker/secrets/tiktok_cookies.txt}"', self.deploy_script)
        self.assertIn('tiktok_cookie_container_path="${AI_TIKTOK_COOKIES_CONTAINER_PATH:-/run/secrets/bukae/tiktok_cookies.txt}"', self.deploy_script)
        self.assertIn('TIKTOK_COOKIES_FILE=${tiktok_cookie_container_path}', self.deploy_script)
        self.assertIn("'0:10001:750'", self.deploy_script)
        self.assertIn("'0:10001:640'", self.deploy_script)
        self.assertIn('--mount "type=bind,src=${tiktok_cookie_host_path},dst=${tiktok_cookie_container_path},readonly"', self.deploy_script)
        self.assertIn("prepare_tiktok_cookie_mount \"${runtime_env}\"", self.deploy_script)
        self.assertIn("verify_tiktok_cookie_mount", self.deploy_script)
        self.assertIn("verify_tiktok_cookie_readable", self.deploy_script)
        self.assertNotIn("tiktok_cookies.txt", self.workflow)

    def test_operations_document_keeps_tiktok_cookie_off_image_and_github(self):
        self.assertIn("TIKTOK_COOKIES_FILE=/run/secrets/bukae/tiktok_cookies.txt", self.operations_doc)
        self.assertIn("root:10001 0640", self.operations_doc)
        self.assertIn("Session Manager", self.operations_doc)
        self.assertIn("Never put the cookie in GitHub", self.operations_doc)

    def test_network_worker_overrides_host_temporal_target_after_env_file(self):
        self.assertNotIn(
            "grep -qx 'TEMPORAL_TARGET_HOST=temporal:7233' \"${runtime_env}\"",
            self.deploy_script,
        )
        env_file_index = self.deploy_script.index('--env-file "${run_env_file}"')
        override_index = self.deploy_script.index('--env "TEMPORAL_TARGET_HOST=${temporal_target}"')
        self.assertGreater(override_index, env_file_index)

    def test_documentation_preserves_false_default_and_monitoring_boundary(self):
        self.assertIn("AI_CD_ENABLED", self.operations_doc)
        self.assertIn("absent or not exactly `true`", self.operations_doc)
        self.assertIn("Duplicate-free interruption is not claimed", self.operations_doc)
        self.assertIn("Loki/Grafana continuity is not claimed", self.operations_doc)
        self.assertIn("FIRST_DEPLOY_NO_PREVIOUS_IMAGE", self.operations_doc)
        self.assertIn("RepoDigest", self.operations_doc)
        self.assertIn("Never commit `.env`", self.operations_doc)

FAKE_DOCKER = r"""#!/usr/bin/env python3
import json
import os
import sys

state_path = os.environ["FAKE_DOCKER_STATE"]
with open(state_path, encoding="utf-8") as handle:
    state = json.load(handle)
args = sys.argv[1:]
state.setdefault("commands", []).append(args)

def save():
    with open(state_path, "w", encoding="utf-8") as handle:
        json.dump(state, handle)

if args and args[0] == "ps":
    if state["container_present"]:
        print("fake-container-id")
elif args and args[0] == "network":
    if len(args) > 1 and args[1] == "connect":
        network = args[2]
        if network not in state.setdefault("container_networks", []):
            state["container_networks"].append(network)
        save()
elif args and args[0] == "inspect":
    target = args[-1]
    if "--format" not in args:
        print("fake-inspect")
    else:
        fmt = args[args.index("--format") + 1]
        if target == "bukae-temporal" and fmt == "{{.State.Running}}":
            print("true")
        elif "RepoDigests" in fmt:
            print(state["repository"] + "@" + state["digest"])
        elif fmt == "{{.Image}}":
            print(state["current_image"])
        elif fmt == "{{.RestartCount}}":
            print("0")
        elif fmt == "{{.State.OOMKilled}}":
            print("false")
        elif ".Mounts" in fmt:
            print("false")
        elif ".Config.Env" in fmt:
            print("SAFE_RUNTIME=1")
        elif ".HostConfig.NetworkMode" in fmt:
            print("bukae-temporal-net")
        elif ".NetworkSettings.Networks" in fmt:
            print("bukae-temporal-net")
            print("bukae-ai-egress")
        elif ".State.Running" in fmt:
            print("true 0 false" if state["container_present"] else "false 0 false")
elif args and args[0] == "pull":
    remaining = state.get("pull_failures_remaining", 0)
    if remaining:
        state["pull_failures_remaining"] = remaining - 1
        save()
        raise SystemExit(1)
elif len(args) >= 2 and args[0] == "image" and args[1] == "inspect":
    fmt = args[args.index("--format") + 1]
    if fmt == "{{.Architecture}}":
        print("amd64")
    elif "RepoDigests" in fmt:
        print(state["repository"] + "@" + state["digest"])
elif args and args[0] == "stop":
    if state.get("stop_fails"):
        raise SystemExit(1)
    state["container_present"] = False
    save()
elif args and args[0] == "rm":
    state["container_present"] = False
    save()
elif args and args[0] == "create":
    image = args[-1]
    state["current_image"] = image
    state["container_networks"] = [args[args.index("--network") + 1]]
    state["ready"] = image != state["new_image"] or state["new_ready"]
    save()
elif args and args[0] == "start":
    state["container_present"] = True
    save()
elif args and args[0] == "exec":
    if not state.get("ready"):
        raise SystemExit(1)
elif args and args[0] == "run":
    image = args[-1]
    state["container_present"] = True
    state["current_image"] = image
    state["ready"] = image != state["new_image"] or state["new_ready"]
    save()
    print("fake-new-container")
elif args and args[0] == "logs":
    if state.get("ready"):
        print("Temporal client 연결 완료")
        print("Temporal worker 등록 완료: task_queue=project-lifecycle workflows=['ProjectWorkflow']")
        print("ReferenceIntelligenceAiWorker 등록 완료: task_queue=reference-intelligence-analysis")
save()
"""

FAKE_CURL = r"""#!/usr/bin/env python3
import json
import os

with open(os.environ["FAKE_DOCKER_STATE"], encoding="utf-8") as handle:
    state = json.load(handle)
if state.get("ready"):
    print("bukae_worker_up 1")
    print("bukae_temporal_client_up 1")
else:
    raise SystemExit(22)
"""


class AiDeploymentFakeToolTest(unittest.TestCase):
    def _run_helper(
        self,
        *,
        existing,
        new_ready,
        tiktok_cookie=False,
        pull_failures=0,
        stop_fails=False,
        unhandled_after_started=False,
    ):
        with tempfile.TemporaryDirectory(prefix="ai-deploy-fixture-") as temp_dir:
            root = Path(temp_dir)
            fake_bin = root / "bin"
            fake_bin.mkdir()
            state_path = root / "state.json"
            repository = "example/bukae-ai-worker"
            state = {
                "repository": repository,
                "digest": "sha256:" + "a" * 64,
                "new_image": repository + "@sha256:" + "a" * 64,
                "new_ready": new_ready,
                "ready": existing,
                "container_present": existing,
                "current_image": "sha256:old-image" if existing else "",
                "other_container_image": "example/unrelated:keep",
                "container_networks": ["bukae-temporal-net", "bukae-ai-egress"] if existing else [],
                "commands": [],
                "pull_failures_remaining": pull_failures,
                "stop_fails": stop_fails,
            }
            state_path.write_text(json.dumps(state), encoding="utf-8")

            scripts = {
                "docker": FAKE_DOCKER,
                "curl": FAKE_CURL,
                "stat": "#!/bin/sh\ncase \"$3\" in */rollback) printf '0:0:700\\n' ;; */secrets) printf '0:10001:750\\n' ;; */tiktok_cookies.txt) printf '0:10001:640\\n' ;; *) printf '0:600\\n' ;; esac\n",
                "flock": "#!/bin/sh\nexit 0\n",
                "sleep": "#!/bin/sh\nexit 0\n",
            }
            for name, content in scripts.items():
                path = fake_bin / name
                path.write_text(content, encoding="utf-8")
                path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            runtime_env = root / "runtime.env"
            cookie_lines = ""
            cookie_host = None
            if tiktok_cookie:
                cookie_host = root / "secrets" / "tiktok_cookies.txt"
                cookie_host.parent.mkdir()
                cookie_host.write_text("nonsecret-cookie-fixture\n", encoding="utf-8")
                cookie_lines = "TIKTOK_COOKIES_FILE=/run/secrets/bukae/tiktok_cookies.txt\n"
                if tiktok_cookie == "duplicate":
                    cookie_lines += "TIKTOK_COOKIES_FILE=/run/secrets/bukae/tiktok_cookies.txt\n"
            runtime_env.write_text(
                "SAFE_RUNTIME=1\n"
                "TEMPORAL_ENABLED=true\n"
                "TEMPORAL_TARGET_HOST=127.0.0.1:7233\n"
                "TEMPORAL_NAMESPACE=default\n"
                "TEMPORAL_MAX_CONCURRENT_WORKFLOW_TASK_POLLS=2\n",
                encoding="utf-8",
            )
            if cookie_lines:
                runtime_env.write_text(
                    runtime_env.read_text(encoding="utf-8") + cookie_lines,
                encoding="utf-8",
            )
            runtime_env.chmod(0o600)
            rollback_dir = root / "rollback"
            lock_path = root / "deploy.lock"

            env = os.environ.copy()
            env.update(
                {
                    "PATH": str(fake_bin) + os.pathsep + env["PATH"],
                    "FAKE_DOCKER_STATE": str(state_path),
                    "AI_IMAGE_REPOSITORY": repository,
                    "AI_IMAGE_TAG": "new-tag",
                    "AI_IMAGE_DIGEST": state["digest"],
                    "DEPLOY_RUN_ID": "fixture-run",
                    "AI_DEPLOY_LOCK_PATH": str(lock_path),
                    "AI_DEPLOY_RUNTIME_ENV": str(runtime_env),
                    "AI_DEPLOY_ROLLBACK_DIR": str(rollback_dir),
                }
            )
            if cookie_host is not None:
                env["AI_TIKTOK_COOKIES_HOST_PATH"] = str(cookie_host)
            deploy_script = DEPLOY_SCRIPT
            if unhandled_after_started:
                deploy_script = root / "ai-worker-deploy-unhandled-fixture.sh"
                deploy_script.write_text(
                    DEPLOY_SCRIPT.read_text(encoding="utf-8").replace(
                        "started_status_recorded=true\n",
                        "started_status_recorded=true\nfalse\n",
                        1,
                    ),
                    encoding="utf-8",
                )
                deploy_script.chmod(deploy_script.stat().st_mode | stat.S_IXUSR)
            result = subprocess.run(
                ["bash", str(deploy_script)],
                cwd=REPO,
                env=env,
                text=True,
                capture_output=True,
            )
            final_state = json.loads(state_path.read_text(encoding="utf-8"))
            diagnostics = {
                path.name: path.read_text(encoding="utf-8")
                for path in rollback_dir.glob("*.json")
            }
            return result, final_state, diagnostics

    def test_first_deploy_failure_needs_no_idle_gate_and_cleans_new_container(self):
        result, state, diagnostics = self._run_helper(existing=False, new_ready=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(state["container_present"])
        self.assertIn("FIRST_DEPLOY_NO_PREVIOUS_IMAGE", diagnostics["failed-fixture-run.json"])
        self.assertEqual(state["other_container_image"], "example/unrelated:keep")
        self.assertEqual(state["container_networks"], ["bukae-temporal-net", "bukae-ai-egress"])

    def test_networked_create_overrides_host_runtime_target(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0)
        create = next(command for command in state["commands"] if command[:1] == ["create"])
        self.assertIn("--env-file", create)
        self.assertIn("TEMPORAL_TARGET_HOST=temporal:7233", create)
        self.assertGreater(
            create.index("TEMPORAL_TARGET_HOST=temporal:7233"),
            create.index("--env-file"),
        )

    def test_tiktok_cookie_mount_is_read_only_for_the_network_worker(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True, tiktok_cookie=True)
        self.assertEqual(result.returncode, 0)
        create = next(command for command in state["commands"] if command[:1] == ["create"])
        self.assertIn("--mount", create)
        mount = create[create.index("--mount") + 1]
        self.assertTrue(mount.startswith("type=bind,src="))
        self.assertTrue(mount.endswith("dst=/run/secrets/bukae/tiktok_cookies.txt,readonly"))

    def test_duplicate_tiktok_cookie_runtime_key_fails_before_existing_worker_stop(self):
        result, state, _ = self._run_helper(existing=True, new_ready=True, tiktok_cookie="duplicate")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(state["container_present"])
        self.assertNotIn(["pull", "example/bukae-ai-worker:new-tag"], state["commands"])
        self.assertFalse(any(command[:1] == ["stop"] for command in state["commands"]))

    def test_bounded_pull_failure_preserves_old_worker_and_records_only_image_pull(self):
        result, state, diagnostics = self._run_helper(existing=True, new_ready=True, pull_failures=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(state["container_present"])
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertEqual(sum(command[:1] == ["pull"] for command in state["commands"]), 1)
        self.assertFalse(any(command[:1] == ["stop"] for command in state["commands"]))
        self.assertEqual(
            diagnostics["status-fixture-run.json"],
            '{"phase":"ai_rollout","gate":"image_pull","reason":"image_pull"}\n',
        )

    def test_unhandled_post_start_exit_records_only_helper_exit(self):
        result, state, diagnostics = self._run_helper(
            existing=True,
            new_ready=True,
            unhandled_after_started=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(state["container_present"])
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertFalse(any(command[:1] == ["stop"] for command in state["commands"]))
        self.assertEqual(
            diagnostics["status-fixture-run.json"],
            '{"phase":"ai_rollout","gate":"helper_exit","reason":"unhandled_exit"}\n',
        )
        self.assertEqual(
            result.stdout,
            "REMOTE_PHASE=ai_rollout REMOTE_GATE=helper_exit REMOTE_RESULT=BLOCKED REMOTE_REASON=unhandled_exit\n",
        )

    def test_existing_worker_stop_failure_records_gate_without_candidate_creation(self):
        result, state, diagnostics = self._run_helper(existing=True, new_ready=True, stop_fails=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(state["container_present"])
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertFalse(any(command[:1] == ["create"] for command in state["commands"]))
        self.assertEqual(
            diagnostics["status-fixture-run.json"],
            '{"phase":"ai_rollout","gate":"existing_worker_stop","reason":"existing_worker_stop"}\n',
        )

    def test_existing_deploy_failure_restores_previous_image_without_other_mutation(self):
        result, state, diagnostics = self._run_helper(existing=True, new_ready=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(state["container_present"])
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertEqual(state["other_container_image"], "example/unrelated:keep")
        self.assertEqual(state["container_networks"], ["bukae-temporal-net", "bukae-ai-egress"])
        self.assertIn("RESTORED_PREVIOUS_IMAGE", diagnostics["rollback-fixture-run.json"])
        self.assertGreaterEqual(sum(command[:1] == ["stop"] for command in state["commands"]), 2)
        digest_index = next(
            index
            for index, command in enumerate(state["commands"])
            if command[:2] == ["image", "inspect"] and "RepoDigests" in " ".join(command)
        )
        stop_index = next(index for index, command in enumerate(state["commands"]) if command[:1] == ["stop"])
        self.assertLess(digest_index, stop_index)


if __name__ == "__main__":
    unittest.main()
