import contextlib
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "deploy-ai-worker.yml"
DEPLOY_SCRIPT = REPO / "scripts" / "ai-worker-deploy.sh"
INSTALL = REPO / "ops" / "production" / "scripts" / "install-layout.sh"
RUNNER_SERVICE = REPO / "ops" / "production" / "systemd" / "bukae-github-runner.service"
SUDOERS = REPO / "ops" / "production" / "sudoers" / "bukae-deploy-runner"
IMAGE_SMOKE = REPO / "scripts" / "check_ai_worker_image_runtime.sh"

class AiDeploymentContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.deploy_script = DEPLOY_SCRIPT.read_text(encoding="utf-8")

    def test_hosted_ci_unique_cache_and_local_deploy(self):
        self.assertIn("runs-on: ubuntu-latest", self.workflow)
        self.assertIn("cache-to: type=gha,mode=max,scope=bukae-ai-worker", self.workflow)
        self.assertIn("if: github.event_name != 'push' || github.ref != 'refs/heads/main'", self.workflow)
        self.assertEqual(self.workflow.count("python -m unittest discover -s tests"), 1)
        self.assertNotIn("python -m unittest tests.test_ai_deployment_contract tests.test_production_artifacts", self.workflow)
        publish = self.workflow[self.workflow.index("  publish:\n"):self.workflow.index("  deploy:\n")]
        self.assertNotIn("needs: ci", publish)
        self.assertNotIn("aws ssm", self.workflow)
        self.assertNotIn("AWS_ROLE_ARN", self.workflow)
        self.assertIn("- name: Deploy immutable AI image locally\n        if: vars.AI_CUTOVER_ENABLED == 'true'", self.workflow)
        self.assertNotIn("workflow_dispatch')", self.workflow)

    def test_root_helper_runtime_contract(self):
        for value in (
            "/usr/local/sbin/bukae-deploy-ai",
            "sudo --preserve-env=",
            "SUPABASE_URL",
            "BUKAE_API_INTERNAL_TOKEN",
            "DOCKER_USERNAME",
            "DOCKERHUB_TOKEN",
        ):
            self.assertIn(value, self.workflow)
        self.assertIn('lock_path="${AI_DEPLOY_LOCK_PATH:-/run/lock/bukae-production-deploy.lock}"'.replace("@", "$"), self.deploy_script)
        self.assertIn("render_runtime_env()", self.deploy_script)
        self.assertIn("chown root:root", self.deploy_script)
        self.assertNotIn("tiktok_cookie", self.deploy_script)

    def test_deploy_uses_ephemeral_docker_hub_auth_without_token_logging(self):
        self.assertIn("configure_docker_hub_auth()", self.deploy_script)
        self.assertIn('mktemp -d "${rollback_dir}/docker-config.XXXXXX"', self.deploy_script)
        self.assertIn('docker login --username "${DOCKER_USERNAME}" --password-stdin', self.deploy_script)
        self.assertIn("unset DOCKERHUB_TOKEN", self.deploy_script)
        self.assertIn('rm -rf "${docker_config}"', self.deploy_script)
        self.assertNotIn('echo "${DOCKERHUB_TOKEN}"', self.deploy_script)
        self.assertNotIn('printf \'%s\\n\' "${DOCKERHUB_TOKEN}"', self.deploy_script)
        sudoers = SUDOERS.read_text(encoding="utf-8")
        self.assertIn("DOCKER_USERNAME DOCKERHUB_TOKEN", sudoers)

    def test_layout_runner_and_sudoers_contract(self):
        layout = INSTALL.read_text(encoding="utf-8")
        self.assertIn("/etc/bukae-temporal/compose.yaml", layout)
        for forbidden in ("bukae-github-runner.service", "BUKAE_BACKEND", "bukae-deploy-api", "smoke-check.sh", "docker ", "systemctl "):
            self.assertNotIn(forbidden, layout)
        self.assertIn("User=bukae-deploy", RUNNER_SERVICE.read_text(encoding="utf-8"))
        self.assertIn("/usr/local/sbin/bukae-deploy-ai", SUDOERS.read_text(encoding="utf-8"))
        self.assertIn("BUKAE_AI_SELF_BOOTSTRAP", SUDOERS.read_text(encoding="utf-8"))

    def test_workflow_installs_only_ai_owned_assets_before_cutover(self):
        self.assertIn("Install AI-owned shared runtime assets", self.workflow)
        for required in ("sudo install", "scripts/ai-worker-deploy.sh", "sudo systemctl daemon-reload"):
            self.assertIn(required, self.workflow)
        for forbidden in ("bukae-backend", "build_api_ssm_parameters.sh", "smoke-check.sh", "bukae-github-runner.service", "docker compose up"):
            self.assertNotIn(forbidden, self.workflow)

    def test_prestop_runtime_validation_is_names_only_and_precedes_rollout(self):
        start = self.workflow.index("- name: Validate runtime input presence")
        end = self.workflow.index("- name: Prepare non-secret runtime configuration")
        validation = self.workflow[start:end]
        self.assertLess(start, end)
        for required in ("SUPABASE_URL", "BUKAE_API_INTERNAL_BASE_URL", "SUPABASE_KEY", "GEMINI_API_KEY", "YOUTUBE_DATA_API_KEY", "APIFY_TOKEN", "APIFY_TIKTOK_TOKEN", "BUKAE_API_INTERNAL_TOKEN"):
            self.assertIn(required, validation)
        self.assertIn('[[ -n "${!required_name:-}" ]] || exit 1', validation)
        for forbidden in ("sudo", "bukae-deploy-ai", "docker", "container", "temporal", "printf", "echo"):
            self.assertNotIn(forbidden, validation.lower())

    def test_non_secret_runtime_variables_use_a_file_not_json(self):
        for retired in (
            "BENCHMARK_ACTIVITY_CONCURRENCY", "BENCHMARK_PROGRESS_DB_SINK_ENABLED",
            "TEMPORAL_PROJECT_TASK_QUEUE", "TEMPORAL_PROJECT_PERSISTENCE_TASK_QUEUE",
            "TEMPORAL_MAX_CONCURRENT_WORKFLOW_TASKS", "TEMPORAL_MAX_CONCURRENT_WORKFLOW_TASK_POLLS",
            "GENERATION_GUIDE_MODEL_NAME", "GENERATION_REFERENCE_CAPTURE_FFMPEG_CONCURRENCY",
            "GEMINI_FAST_MODEL_NAME", "GEMINI_REVIEW_MODEL_NAME",
            "GEMINI_REQUEST_TIMEOUT_SECONDS", "AI_OBSERVABILITY_SINK_ENABLED",
        ):
            self.assertNotIn(retired, self.workflow)
            self.assertNotIn(retired, self.deploy_script)
        self.assertIn("AI_RUNTIME_VARIABLES_FILE", self.workflow)
        self.assertNotIn("RUNTIME_VARIABLES_JSON", self.workflow)
        self.assertNotIn("json.loads", self.deploy_script)
        self.assertIn('while IFS= read -r line', self.deploy_script)

    def test_instagram_uri_flag_is_exported_by_workflow(self):
        name = "SOCIAL_EXTERNAL_URI_INSTAGRAM_ENABLED"
        preparation = self.workflow.split('- name: Prepare non-secret runtime configuration', 1)[1].split('- name: Deploy immutable AI image locally', 1)[0]
        self.assertIn(f'{name}: ${{{{ vars.{name} }}}}', preparation)
        export_loop = next(line for line in preparation.splitlines() if 'for name in ' in line)
        self.assertIn(name, export_loop.split())

    def test_files_upload_concurrency_crosses_workflow_runtime_file_boundary(self):
        name = 'GEMINI_FILES_FALLBACK_CONCURRENCY'
        preparation = self.workflow.split('- name: Prepare non-secret runtime configuration', 1)[1].split('- name: Deploy immutable AI image locally', 1)[0]
        self.assertIn('environment: {name: ai-production}', self.workflow)
        self.assertIn(f'{name}: ${{{{ vars.{name} }}}}', preparation)
        export_loop = next(line for line in preparation.splitlines() if 'for name in ' in line)
        self.assertIn(name, export_loop.split())
        self.assertIn(f'{name}=*', self.deploy_script)

    def test_ideation_configuration_crosses_every_deployment_boundary(self):
        validation = self.workflow.split('- name: Validate runtime input presence', 1)[1].split('- name: Prepare non-secret runtime configuration', 1)[0]
        deployment = self.workflow.split('- name: Deploy immutable AI image locally', 1)[1]
        preserve = next(line for line in deployment.splitlines() if 'sudo --preserve-env=' in line)
        sudoers = SUDOERS.read_text(encoding='utf-8')
        for name in ('OPENAI_API_KEY', 'REFERENCE_IDEATION_MODEL', 'REFERENCE_IDEATION_REASONING_EFFORT', 'APIFY_TIKTOK_TOKEN'):
            with self.subTest(name=name):
                context = 'secrets' if name in ('OPENAI_API_KEY', 'APIFY_TIKTOK_TOKEN') else 'vars'
                binding = f'{name}: ${{{{ {context}.{name} }}}}'
                self.assertIn(binding, validation)
                self.assertIn(binding, deployment)
                wrong_context = 'vars' if context == 'secrets' else 'secrets'
                self.assertNotIn(f'{name}: ${{{{ {wrong_context}.{name} }}}}', self.workflow)
                self.assertIn(name, preserve)
                self.assertIn(name, sudoers)
                self.assertIn(f"printf '{name}=%s\\n'", self.deploy_script)

    def test_image_smoke_checks_packaged_ideation_without_network_or_fixtures(self):
        smoke = IMAGE_SMOKE.read_text(encoding='utf-8')
        self.assertIn('--network none', smoke)
        self.assertIn('from openai import AsyncOpenAI', smoke)
        self.assertIn('from src.platform.reference_ideation.runtime import reference_ideation_response_schema', smoke)
        self.assertIn('assert reference_ideation_response_schema()', smoke)
        self.assertIn('from src.platform.temporal_worker import analyze_reference_ideation', smoke)
        self.assertNotIn('tests/fixtures', smoke)

    def test_image_smoke_restores_disposable_directory_owner_before_host_rmdir(self):
        smoke = IMAGE_SMOKE.read_text(encoding="utf-8")
        capture = smoke.index('video_probe_owner="$(python3')
        preparation = smoke.index("chown 10001:10001")
        self.assertLess(capture, preparation)
        cleanup = smoke.split("cleanup_video_probe() {", 1)[1].split("\n}", 1)[0]
        self.assertIn('--user 0:0', cleanup)
        self.assertIn('--env "VIDEO_PROBE_OWNER=${video_probe_owner}"', cleanup)
        self.assertLess(cleanup.index("rm -f /var/lib/bukae-video-tmp/slot-0.lock"), cleanup.index('chown "${VIDEO_PROBE_OWNER}"'))
        self.assertLess(cleanup.index('chown "${VIDEO_PROBE_OWNER}"'), cleanup.index('rmdir "${video_probe}"'))
        for index in range(10):
            self.assertEqual(cleanup.count(f"/var/lib/bukae-video-tmp/slot-{index}.lock"), 1)
        self.assertNotIn("slot-10.lock", cleanup)
        self.assertNotIn("slot-*", cleanup)
        self.assertNotIn("chown -R", cleanup)
        self.assertNotIn("chmod", cleanup)

    def test_kernel_memory_probe_enforces_ram_and_swap_allowance(self):
        probe = self.deploy_script.split("# Docker's total memory-swap limit", 1)[1].split("root = pathlib.Path(settings.video_transfer_tmp_dir)", 1)[0]
        probe = "# Docker's total memory-swap limit" + probe
        for ram, swap, valid in ((1073741824, 268435456, True), (536870912, 268435456, False), (1073741824, 536870912, False)):
            with self.subTest(ram=ram, swap=swap), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "memory.max").write_text(str(ram))
                (root / "memory.swap.max").write_text(str(swap))
                namespace = {"pathlib": SimpleNamespace(Path=lambda _: root)}
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    if valid:
                        exec(probe, namespace)
                    else:
                        with self.assertRaises(AssertionError):
                            exec(probe, namespace)
                if valid:
                    self.assertIn("MEMORY_MAX_BYTES=1073741824 SWAP_MAX_BYTES=268435456", output.getvalue())

    def test_ci_installs_schema_validation_dependency_without_adding_it_to_image(self):
        self.assertIn('pip install -r requirements.txt -r requirements-test.txt', self.workflow)
        self.assertIn('cache-dependency-path:', self.workflow)
        dockerfile = (REPO / 'Dockerfile').read_text(encoding='utf-8')
        self.assertNotIn('requirements-test.txt', dockerfile)

    def test_backend_asset_verify_sudoers_is_finite_and_read_only(self):
        sudoers = SUDOERS.read_text(encoding="utf-8")
        expected = {
            "/usr/bin/stat -c %u\\:%g\\:%a /usr/local/sbin/bukae-deploy-api",
            "/usr/bin/stat -c %u\\:%g\\:%a /usr/local/lib/bukae/monitoring/smoke-check.sh",
            "/usr/bin/sha256sum /usr/local/sbin/bukae-deploy-api",
            "/usr/bin/sha256sum /usr/local/lib/bukae/monitoring/smoke-check.sh",
        }
        verify_line = next(line for line in sudoers.splitlines() if line.startswith("Cmnd_Alias BUKAE_BACKEND_ASSET_VERIFY = "))
        actual = set(verify_line.split(" = ", 1)[1].split(", "))
        self.assertEqual(actual, expected)
        for rejected in ("*", "ALL", "/bin/sh", "/usr/bin/test", "bukae-deploy-ai", "/etc/bukae-temporal"):
            self.assertNotIn(rejected, actual)

    def test_postgres_client_bootstrap_sudoers_entries_are_removed_and_rejected(self):
        sudoers = SUDOERS.read_text(encoding="utf-8")
        removed = {
            "/usr/bin/apt-get update",
            "/usr/bin/apt-get install -y --no-install-recommends postgresql-client-16",
        }
        self.assertNotIn("BUKAE_POSTGRES_CLIENT_BOOTSTRAP", sudoers)
        for command in removed:
            self.assertNotIn(command, sudoers)

    def test_workflow_removes_postgres_client_bootstrap_step_before_cutover(self):
        self.assertNotIn("Install PostgreSQL client for stale gate", self.workflow)
        for command in (
            "sudo /usr/bin/apt-get update",
            "sudo /usr/bin/apt-get install -y --no-install-recommends postgresql-client-16",
            "/usr/bin/psql --version",
        ):
            self.assertNotIn(command, self.workflow)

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

if args and args[0] == "login":
    pass
elif args and args[0] == "ps":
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
        elif fmt == "{{.HostConfig.Memory}}":
            print("1073741824" if state["current_image"] == state["new_image"] else "536870912")
        elif fmt == "{{.HostConfig.MemorySwap}}":
            print("1342177280" if state["current_image"] == state["new_image"] else "805306368")
        elif ".HostConfig.ReadonlyRootfs" in fmt:
            print("true")
        elif ".Mounts" in fmt:
            source = "/var/lib/bukae-ai-worker/video-tmp" if state["current_image"] == state["new_image"] else state.get("old_video_source", "")
            if source:
                print("bind|" + source + "|true")
        elif ".Config.Env" in fmt:
            print("SAFE_RUNTIME=1")
        elif ".HostConfig.NetworkMode" in fmt:
            print("host" if state.get("old_host") else "bukae-temporal-net")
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
    if image == state["new_image"] and state.get("create_fails"):
        save(); raise SystemExit(1)
    state["current_image"] = image
    state["runtime_env_file"] = args[args.index("--env-file") + 1]
    state["container_networks"] = [args[args.index("--network") + 1]]
    state["ready"] = state["rollback_ready"] if image != state["new_image"] else state["new_ready"]
    save()
elif args and args[0] == "start":
    if state["current_image"] == state["new_image"] and state.get("start_fails"):
        save(); raise SystemExit(1)
    state["container_present"] = True
    save()
elif args and args[0] == "exec":
    if not state.get("ready"):
        raise SystemExit(1)
    if "settings.gemini_files_fallback_concurrency" in args[-1]:
        if state.get("settings_readback_fails") and state["current_image"] == state["new_image"]:
            save()
            raise SystemExit(1)
        value = "10"
        with open(state["runtime_env_file"], encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("GEMINI_FILES_FALLBACK_CONCURRENCY="):
                    value = line.strip().split("=", 1)[1]
        print(value)
    elif args[-1] == "-":
        program = sys.stdin.read()
        if state.get("memory_verify_fails") and "memory.max" in program:
            save(); raise SystemExit(1)
        print("VIDEO_STORAGE_RUNTIME=PASS CLEANUP=PASS SLOTS=10")
elif args and args[0] == "run" and "--rm" in args:
    program = sys.stdin.read()
    state.setdefault("probe_programs", []).append(program)
    if state.get("rollback_cleanup_fails") and "VIDEO_STORAGE_ROLLBACK_CLEANUP" in program:
        save(); raise SystemExit(1)
    if state.get("preflight_fails"):
        save(); raise SystemExit(1)
    print("VIDEO_STORAGE_PREFLIGHT=PASS")
elif args and args[0] == "run":
    image = args[-1]
    state["runtime_env_file"] = args[args.index("--env-file") + 1]
    state["container_present"] = True
    state["current_image"] = image
    state["ready"] = state["rollback_ready"] if image != state["new_image"] else state["new_ready"]
    save()
    print("fake-new-container")
elif args and args[0] == "logs":
    if state.get("ready"):
        print("Temporal client 연결 완료")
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
        ideation_env=None,
        runtime_variables=None,
        settings_readback_fails=False,
        preflight_fails=False,
        host_preflight_fails=False,
        create_fails=False,
        start_fails=False,
        old_video_source="",
        old_host=False,
        rollback_ready=True,
        rollback_cleanup_fails=False,
        memory_verify_fails=False,
    ):
        with tempfile.TemporaryDirectory(prefix="ai-deploy-fixture-") as temp_dir:
            root = Path(temp_dir)
            fake_bin = root / "bin"
            fake_bin.mkdir()
            state_path = root / "state.json"
            repository = "example/bukae-ai-worker"
            if old_video_source == "disk":
                old_video_source = str(root / "previous-video")
                Path(old_video_source).mkdir()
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
                "settings_readback_fails": settings_readback_fails,
                "preflight_fails": preflight_fails,
                "create_fails": create_fails,
                "start_fails": start_fails,
                "old_video_source": old_video_source,
                "old_host": old_host,
                "rollback_ready": rollback_ready,
                "rollback_cleanup_fails": rollback_cleanup_fails,
                "memory_verify_fails": memory_verify_fails,
            }
            state_path.write_text(json.dumps(state), encoding="utf-8")

            scripts = {
                "docker": FAKE_DOCKER,
                "python3": f'#!/bin/sh\nif [ "$1" = "-" ]; then cat >/dev/null; exit {1 if host_preflight_fails else 0}; fi\nexec "{os.sys.executable}" "$@"\n',
                "curl": FAKE_CURL,
                "stat": "#!/bin/sh\ncase \"$3\" in */rollback) printf '0:0:700\\n' ;; */secrets) printf '0:10001:750\\n' ;; */tiktok_cookies.txt) printf '0:10001:640\\n' ;; *) printf '0:600\\n' ;; esac\n",
                "flock": "#!/bin/sh\nexit 0\n",
                "sleep": "#!/bin/sh\nexit 0\n",
                "install": "#!/bin/sh\nlast=''\nfor arg in \"$@\"; do last=\"$arg\"; done\nmkdir -p \"$last\"\n",
                "chown": "#!/bin/sh\nexit 0\n",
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
                "TEMPORAL_NAMESPACE=default\n",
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
                    "SUPABASE_URL": "https://example.invalid",
                    "BUKAE_API_INTERNAL_BASE_URL": "http://api.invalid",
                    "SUPABASE_KEY": "fixture",
                    "GEMINI_API_KEY": "fixture",
                    "OPENAI_API_KEY": "fixture-openai-key",
                    "REFERENCE_IDEATION_MODEL": "gpt-5.6-sol",
                    "REFERENCE_IDEATION_REASONING_EFFORT": "low",
                    "YOUTUBE_DATA_API_KEY": "fixture",
                    "APIFY_TOKEN": "fixture",
                    "APIFY_TIKTOK_TOKEN": "fixture-tiktok-key",
                    "BUKAE_API_INTERNAL_TOKEN": "fixture",
                    "DOCKER_USERNAME": "fixture-user",
                    "DOCKERHUB_TOKEN": "fixture-token",
                }
            )
            if ideation_env is not None:
                env.update(ideation_env)
            if runtime_variables is not None:
                variables_file = root / "variables.env"
                variables_file.write_text(runtime_variables, encoding="utf-8")
                env["AI_RUNTIME_VARIABLES_FILE"] = str(variables_file)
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
            final_state['runtime_env'] = runtime_env.read_text(encoding='utf-8')
            diagnostics = {
                path.name: path.read_text(encoding="utf-8")
                for path in rollback_dir.glob("*.json")
            }
            return result, final_state, diagnostics

    def test_ideation_secrets_reach_runtime_without_logging(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in ('OPENAI_API_KEY=fixture-openai-key', 'REFERENCE_IDEATION_MODEL=gpt-5.6-sol', 'REFERENCE_IDEATION_REASONING_EFFORT=low'):
            self.assertIn(line + '\n', state['runtime_env'])
            self.assertNotIn(line, result.stdout + result.stderr)

    def test_tiktok_secret_reaches_runtime_without_logging(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('APIFY_TIKTOK_TOKEN=fixture-tiktok-key\n', state['runtime_env'])
        self.assertNotIn('fixture-tiktok-key', result.stdout + result.stderr)
        result, state, _ = self._run_helper(existing=True, new_ready=True, ideation_env={'APIFY_TIKTOK_TOKEN': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state['commands'], [])

    def test_instagram_uri_flag_reaches_runtime(self):
        for value in ("true", "false"):
            with self.subTest(value=value):
                line = f"SOCIAL_EXTERNAL_URI_INSTAGRAM_ENABLED={value}\n"
                result, state, _ = self._run_helper(
                    existing=False, new_ready=True, runtime_variables=line,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(line, state["runtime_env"])

    def test_platform_source_concurrency_reaches_runtime_and_is_exported(self):
        values = {"SOURCE_MATERIALIZATION_INSTAGRAM_CONCURRENCY": 10, "SOURCE_MATERIALIZATION_TIKTOK_CONCURRENCY": 4}
        lines = "".join(f"{name}={value}\n" for name, value in values.items())
        result, state, _ = self._run_helper(existing=False, new_ready=True, runtime_variables=lines)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, value in values.items():
            self.assertIn(f"{name}={value}\n", state["runtime_env"])
            self.assertIn(f"{name}: ${{{{ vars.{name} }}}}", WORKFLOW.read_text(encoding="utf-8"))
        for name in values:
            result, state, _ = self._run_helper(existing=True, new_ready=True, runtime_variables=lines + f"{name}_EXTRA=99\n")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(state["commands"], [])

    def test_files_upload_concurrency_reaches_runtime_with_strict_allowlist(self):
        line = 'GEMINI_FILES_FALLBACK_CONCURRENCY=10\n'
        result, state, _ = self._run_helper(existing=False, new_ready=True, runtime_variables=line)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(line, state['runtime_env'])
        self.assertNotIn(line.strip(), result.stdout + result.stderr)
        for forbidden in ('GEMINI_FILES_FALLBACK_CONCURRENCY_EXTRA=10', 'GEMINI_API_KEY=injected'):
            with self.subTest(forbidden=forbidden):
                result, state, _ = self._run_helper(existing=True, new_ready=True, runtime_variables=line + forbidden + '\n')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(state['commands'], [])
                self.assertNotIn(forbidden, state['runtime_env'])

    def test_live_files_upload_concurrency_readback_preserves_override(self):
        for value in (None, 3):
            with self.subTest(value=value):
                runtime_variables = None if value is None else f'GEMINI_FILES_FALLBACK_CONCURRENCY={value}\n'
                result, state, diagnostics = self._run_helper(existing=False, new_ready=True, runtime_variables=runtime_variables)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'GEMINI_FILES_FALLBACK_CONCURRENCY_EFFECTIVE={10 if value is None else value}\n', result.stdout)
                probes = [command for command in state['commands'] if command[0] == 'exec']
                self.assertIn('urllib.request', probes[0][-1])
                self.assertIn('settings.gemini_files_fallback_concurrency', probes[1][-1])
                self.assertIn('APPLIED', diagnostics['success-fixture-run.json'])

    def test_failed_files_concurrency_readback_cannot_claim_success(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                result, state, diagnostics = self._run_helper(existing=existing, new_ready=True, settings_readback_fails=True)
                self.assertNotEqual(result.returncode, 0)
                if not existing:
                    self.assertNotIn('GEMINI_FILES_FALLBACK_CONCURRENCY_EFFECTIVE=', result.stdout)
                self.assertNotIn('success-fixture-run.json', diagnostics)
                if existing:
                    self.assertEqual(state['current_image'], 'sha256:old-image')
                    self.assertIn('RESTORED_PREVIOUS_IMAGE', diagnostics['rollback-fixture-run.json'])
                else:
                    self.assertFalse(state['container_present'])
                    self.assertIn('FIRST_DEPLOY_NO_PREVIOUS_IMAGE', diagnostics['failed-fixture-run.json'])

    def test_missing_ideation_secret_fails_before_touching_worker(self):
        for name in ('OPENAI_API_KEY', 'REFERENCE_IDEATION_MODEL', 'REFERENCE_IDEATION_REASONING_EFFORT', 'APIFY_TIKTOK_TOKEN'):
            with self.subTest(name=name):
                result, state, _ = self._run_helper(existing=True, new_ready=True, ideation_env={name: ''})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(state['commands'], [])
                self.assertEqual(state['current_image'], 'sha256:old-image')
                self.assertIn('SAFE_RUNTIME=1', state['runtime_env'])

    def test_multiline_ideation_secret_cannot_inject_runtime_variables(self):
        for name in ('OPENAI_API_KEY', 'REFERENCE_IDEATION_MODEL', 'REFERENCE_IDEATION_REASONING_EFFORT', 'APIFY_TIKTOK_TOKEN'):
            for newline in ('\n', '\r'):
                with self.subTest(name=name, newline=repr(newline)):
                    value = 'fixture' + newline + 'INJECTED=1'
                    result, state, _ = self._run_helper(existing=True, new_ready=True, ideation_env={name: value})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(state['commands'], [])
                    self.assertNotIn('INJECTED', state['runtime_env'])
                    self.assertNotIn(value, result.stdout + result.stderr)

    def test_first_deploy_failure_needs_no_idle_gate_and_cleans_new_container(self):
        result, state, diagnostics = self._run_helper(existing=False, new_ready=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(state["container_present"])
        self.assertIn("FIRST_DEPLOY_NO_PREVIOUS_IMAGE", diagnostics["failed-fixture-run.json"])
        self.assertEqual(state["other_container_image"], "example/unrelated:keep")
        self.assertEqual(state["container_networks"], ["bukae-temporal-net", "bukae-ai-egress"])

    def test_host_safety_failure_stops_preflight_before_docker_probe(self):
        result, state, _ = self._run_helper(existing=True, new_ready=True, host_preflight_fails=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertFalse(any(command[0] in ("run", "stop", "create") for command in state["commands"]))
        self.assertIn("REMOTE_GATE=video_storage", result.stdout)

    def test_video_preflight_failure_preserves_previous_worker(self):
        result, state, _ = self._run_helper(existing=True, new_ready=True, preflight_fails=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertFalse(any(command[0] == "stop" for command in state["commands"]))
        self.assertIn("REMOTE_GATE=video_storage", result.stdout)

    def test_candidate_create_and_start_failure_restore_verified_previous_worker(self):
        for failure in ("create_fails", "start_fails"):
            for old_host in (False, True):
                with self.subTest(failure=failure, old_host=old_host):
                    result, state, diagnostics = self._run_helper(existing=True, new_ready=True, old_host=old_host, **{failure: True})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(state["current_image"], "sha256:old-image")
                    self.assertIn("RESTORED_PREVIOUS_IMAGE", diagnostics["rollback-fixture-run.json"])
                    restored = [command for command in state["commands"] if command[0] in ("run", "create") and command[-1] == "sha256:old-image"][-1]
                    self.assertNotIn("VIDEO_TRANSFER_CONCURRENCY=10", restored)
                    self.assertNotIn("--mount", restored)
                    self.assertIn("VIDEO_STORAGE_ROLLBACK=PASS", result.stdout)

    def test_previous_disk_mount_is_restored_for_both_network_modes(self):
        for old_host in (False, True):
            with self.subTest(old_host=old_host):
                result, state, diagnostics = self._run_helper(existing=True, new_ready=False, old_video_source="disk", old_host=old_host)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("RESTORED_PREVIOUS_IMAGE", diagnostics["rollback-fixture-run.json"])
                restored = [command for command in state["commands"] if command[0] in ("run", "create") and command[-1] == "sha256:old-image"][-1]
                self.assertIn("type=bind,src=" + state["old_video_source"] + ",dst=/var/lib/bukae-video-tmp", restored)
                self.assertNotIn("VIDEO_TRANSFER_CONCURRENCY=10", restored)

    def test_rollback_readiness_failure_is_reported(self):
        result, _, diagnostics = self._run_helper(existing=True, new_ready=False, rollback_ready=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RESTORE_FAILED", diagnostics["rollback-fixture-run.json"])
        self.assertNotIn("RESTORED_PREVIOUS_IMAGE", diagnostics["rollback-fixture-run.json"])

    def test_candidate_uses_dedicated_disk_and_pinned_settings(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        create = next(command for command in state["commands"] if command[0] == "create")
        self.assertIn("type=bind,src=/var/lib/bukae-ai-worker/video-tmp,dst=/var/lib/bukae-video-tmp", create)
        self.assertIn("VIDEO_TRANSFER_TMP_DIR=/var/lib/bukae-video-tmp", create)
        self.assertIn("VIDEO_TRANSFER_CONCURRENCY=10", create)
        self.assertIn("--read-only", create)
        self.assertIn("/tmp/bukae-ai:rw,nosuid,nodev,uid=10001,gid=10001,mode=0750,size=512m", create)
        self.assertIn("VIDEO_STORAGE_RUNTIME=PASS", result.stdout)

    def test_candidate_memory_and_legacy_rollback_limits_for_both_network_modes(self):
        for old_host in (False, True):
            with self.subTest(old_host=old_host):
                result, state, _ = self._run_helper(existing=True, new_ready=False, old_host=old_host)
                self.assertNotEqual(result.returncode, 0)
                launches = [c for c in state["commands"] if c[0] in ("create", "run") and "--name" in c]
                candidate, restored = launches
                self.assertEqual(candidate[candidate.index("--memory") + 1], "1g")
                self.assertEqual(candidate[candidate.index("--memory-swap") + 1], "1280m")
                self.assertEqual(restored[restored.index("--memory") + 1], "536870912")
                self.assertEqual(restored[restored.index("--memory-swap") + 1], "805306368")
                probes = state["probe_programs"]
                cleanup = next(p for p in probes if "VIDEO_STORAGE_ROLLBACK_CLEANUP" in p)
                self.assertIn('counts["errors"] == 0', cleanup)
                self.assertIn('counts["skipped"] == 0', cleanup)
                cleanup_index = next(i for i,c in enumerate(state["commands"]) if c[0] == "run" and "--rm" in c and i > next(j for j,d in enumerate(state["commands"]) if d[0] == "create"))
                restore_index = state["commands"].index(restored)
                self.assertLess(cleanup_index, restore_index)
                self.assertEqual(state["commands"][cleanup_index - 1][0], "rm")

    def test_rollback_cleanup_failure_does_not_restart_legacy_worker(self):
        result, state, diagnostics = self._run_helper(existing=True, new_ready=False, rollback_cleanup_fails=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(state["container_present"])
        self.assertFalse(any(c[-1:] == ["sha256:old-image"] and c[0] in ("create", "run") for c in state["commands"]))
        self.assertIn("RESTORE_FAILED", diagnostics["rollback-fixture-run.json"])

    def test_runtime_memory_verification_failure_rolls_back(self):
        result, state, diagnostics = self._run_helper(existing=True, new_ready=True, memory_verify_fails=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(state["current_image"], "sha256:old-image")
        self.assertIn("RESTORED_PREVIOUS_IMAGE", diagnostics["rollback-fixture-run.json"])

    def test_networked_create_overrides_host_runtime_target(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0)
        create = next(command for command in state["commands"] if command[:1] == ["create"])
        self.assertIn("--env-file", create)
        self.assertIn("TEMPORAL_TARGET_HOST=temporal:7233", create)
        self.assertIn("METRICS_ENABLED=true", create)
        self.assertIn("METRICS_HOST=127.0.0.1", create)
        self.assertIn("METRICS_PORT=9808", create)
        self.assertGreater(
            create.index("TEMPORAL_TARGET_HOST=temporal:7233"),
            create.index("--env-file"),
        )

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

    def test_ephemeral_docker_login_precedes_pull(self):
        result, state, _ = self._run_helper(existing=False, new_ready=True)
        self.assertEqual(result.returncode, 0)
        login_index = next(index for index, command in enumerate(state["commands"]) if command[:1] == ["login"])
        pull_index = next(index for index, command in enumerate(state["commands"]) if command[:1] == ["pull"])
        self.assertLess(login_index, pull_index)
        login = state["commands"][login_index]
        self.assertEqual(login, ["login", "--username", "fixture-user", "--password-stdin"])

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
