import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
PRODUCTION = REPO / "ops" / "production"
COMPOSE = PRODUCTION / "compose.yaml"
LOCALHOST_PORT_OVERLAY = PRODUCTION / "compose.localhost-7233.yaml"
ALTERNATE_PORT_OVERLAY = PRODUCTION / "compose.localhost-17233.yaml"
STATIC_CONFIG = PRODUCTION / "temporal-static-config.yaml"
ROLE_SQL = PRODUCTION / "role-grant-contract.sql"
INSTALL_LAYOUT = PRODUCTION / "scripts" / "install-layout.sh"
DEPLOY = REPO / "scripts" / "ai-worker-deploy.sh"
WORKFLOW = REPO / ".github" / "workflows" / "deploy-ai-worker.yml"


class ProductionArtifactContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = COMPOSE.read_text(encoding="utf-8")
        cls.localhost_port_overlay = LOCALHOST_PORT_OVERLAY.read_text(encoding="utf-8")
        cls.alternate_port_overlay = ALTERNATE_PORT_OVERLAY.read_text(encoding="utf-8")
        cls.static_config = STATIC_CONFIG.read_text(encoding="utf-8")
        cls.role_sql = ROLE_SQL.read_text(encoding="utf-8")
        cls.install_layout = INSTALL_LAYOUT.read_text(encoding="utf-8")
        cls.deploy = DEPLOY.read_text(encoding="utf-8")
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_pinned_private_stack_and_network_boundary(self):
        for digest in (
            "postgres:16.14@sha256:670391653713782e51974845b217c56fed4dd8729142299c43c919a8d3e15e00",
            "server:1.31.2@sha256:6b02e5176631c8d28f010735a3a73c69423a9adbcfad7e5dfe23836c904b7e26",
            "admin-tools:1.31.2@sha256:7e5820112475b3490f011b28d86ca9fd8348f1640b8dd04c62adb906e6b28cb2",
        ):
            self.assertIn(digest, self.compose)
        self.assertIn("AI_IMAGE_REFERENCE:?AI_IMAGE_REFERENCE must be an immutable repo@digest", self.compose)
        self.assertIn("name: bukae-temporal-net", self.compose)
        self.assertIn("name: bukae-ai-egress", self.compose)
        self.assertIn('TEMPORAL_TARGET_HOST: temporal:7233', self.compose)
        self.assertIn('host_ip: 127.0.0.1', self.compose)
        self.assertIn('published: "7233"', self.compose)
        self.assertIn('target: 7233', self.compose)
        self.assertIn('protocol: tcp', self.compose)
        self.assertIn('ports: !override', self.localhost_port_overlay)
        self.assertIn('host_ip: 127.0.0.1', self.localhost_port_overlay)
        self.assertIn('published: "7233"', self.localhost_port_overlay)
        self.assertIn('target: 7233', self.localhost_port_overlay)
        self.assertNotIn('5432:5432', self.compose)
        self.assertNotIn('7243:7243', self.compose)
        self.assertNotIn("start-dev", self.compose)
        self.assertNotIn("elasticsearch", self.compose.lower())

    @unittest.skipUnless(shutil.which("docker"), "Docker Compose CLI is unavailable")
    def test_localhost_port_overlay_renders_exact_runtime_contract(self):
        """Exercise the real Compose renderer, not only the YAML source text."""
        environment = os.environ | {
            "AI_IMAGE_REFERENCE": (
                "ssamso/bukae-ai-worker@sha256:"
                "c1a5638dfa246327b41a4f533a448323e7d1eafbab80221c64f39ca844cd6d92"
            )
        }
        rendered = subprocess.run(
            [
                "docker", "compose", "--project-name", "bukae-temporal-contract",
                "--file", str(COMPOSE), "--file", str(LOCALHOST_PORT_OVERLAY), "config",
            ],
            cwd=REPO,
            env=environment,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        match = re.search(
            r"^  temporal:\n(?P<section>.*?)(?=^  [A-Za-z0-9_.-]+:\n|\Z)",
            rendered,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(match)
        temporal = match.group("section")
        self.assertIn("host_ip: 127.0.0.1", temporal)
        self.assertIn('published: "7233"', temporal)
        self.assertIn("target: 7233", temporal)

    @unittest.skipUnless(shutil.which("docker"), "Docker Compose CLI is unavailable")
    def test_alternate_port_overlay_renders_exact_runtime_contract(self):
        environment = os.environ | {
            "AI_IMAGE_REFERENCE": (
                "ssamso/bukae-ai-worker@sha256:"
                "c1a5638dfa246327b41a4f533a448323e7d1eafbab80221c64f39ca844cd6d92"
            )
        }
        rendered = subprocess.run(
            [
                "docker", "compose", "--project-name", "bukae-temporal-contract",
                "--file", str(COMPOSE), "--file", str(ALTERNATE_PORT_OVERLAY), "config",
            ],
            cwd=REPO,
            env=environment,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        match = re.search(
            r"^  temporal:\n(?P<section>.*?)(?=^  [A-Za-z0-9_.-]+:\n|\Z)",
            rendered,
            flags=re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(match)
        temporal = match.group("section")
        self.assertIn("host_ip: 127.0.0.1", temporal)
        self.assertIn('published: "17233"', temporal)
        self.assertIn("target: 7233", temporal)

    def test_video_storage_bind_preserves_existing_tmpfs_and_readonly_root(self):
        section = self.compose.split("  ai-worker:", 1)[1].split("\nnetworks:", 1)[0]
        for expected in ("VIDEO_TRANSFER_TMP_DIR: /var/lib/bukae-video-tmp", 'VIDEO_TRANSFER_CONCURRENCY: "10"', "source: /var/lib/bukae-ai-worker/video-tmp", "target: /var/lib/bukae-video-tmp", "create_host_path: false", "read_only: true", "tmpfs: [/tmp/bukae-ai:rw,nosuid,nodev,size=512m]"):
            self.assertIn(expected, section)
        self.assertIn("mem_limit: 1g", section)
        self.assertIn("memswap_limit: 1280m", section)
        self.assertNotIn("TEMP_DIR:", section)
        self.assertNotIn("TMPDIR:", section)

    def test_temporal_static_services_and_secret_config(self):
        for service, port in (("frontend", "7233"), ("history", "7234"), ("matching", "7235"), ("worker", "7239")):
            self.assertIn(f"  {service}:", self.static_config)
            self.assertIn(f"grpcPort: {port}", self.static_config)
        self.assertIn("bindOnIP: 0.0.0.0", self.static_config)
        self.assertIn("broadcastAddress: 127.0.0.1", self.static_config)
        self.assertIn("numHistoryShards: 1", self.static_config)
        self.assertIn("passwordCommand:", self.static_config)
        self.assertIn("/run/secrets/temporal_runtime_db_password", self.static_config)
        self.assertNotIn("TEMPORAL_RUNTIME_DB_PASSWORD=", self.compose)

    def test_schema_and_role_artifacts_are_staged(self):
        schema = (PRODUCTION / "scripts" / "schema-bootstrap.sh").read_text()
        self.assertIn("to_regclass('public.schema_version')", schema)
        self.assertIn("setup-schema -v 0.0", schema)
        self.assertIn("update-schema -d", schema)
        self.assertNotIn("validate-schema", schema)
        self.assertIn("-c '", schema)
        self.assertIn("db_query \"$db\" \"$sql\"", schema)
        self.assertIn("--plugin=postgres12_pgx", schema)
        self.assertNotIn("-s db_query", schema)
        self.assertNotIn("-s admin_shell", schema)
        self.assertNotIn("CREATE ROLE", self.role_sql)
        self.assertNotIn("CREATE DATABASE", self.role_sql)
        self.assertIn("GRANT USAGE ON SCHEMA public", self.role_sql)
        self.assertIn("temporal_runtime owns objects", self.role_sql)

    def test_readiness_and_deploy_use_network_path(self):
        readiness = (PRODUCTION / "scripts" / "readiness.sh").read_text(encoding="utf-8")
        namespace = (PRODUCTION / "scripts" / "namespace-ready.sh").read_text(encoding="utf-8")
        self.assertIn("operator cluster health --address temporal:7233", readiness)
        self.assertIn("ReferenceIntelligenceAiWorker 등록 완료", readiness)
        self.assertNotIn("ProjectWorkflow", readiness)
        self.assertIn("operator namespace", namespace)
        self.assertIn("--retention", namespace)
        self.assertIn("create --name", self.deploy)
        self.assertIn('docker network connect "${network}"', self.deploy)
        self.assertIn('temporal_target="${AI_TEMPORAL_TARGET_HOST:-temporal:7233}"', self.deploy)
        self.assertIn('--env "TEMPORAL_TARGET_HOST=${temporal_target}"', self.deploy)
        self.assertIn("docker exec", self.deploy)
        self.assertNotIn("curl --fail", self.deploy)
        self.assertIn("FIRST_DEPLOY_NO_PREVIOUS_IMAGE", self.deploy)
        self.assertIn("RESTORED_PREVIOUS_IMAGE", self.deploy)

    def test_install_layout_preserves_postgres_data_ownership_boundary(self):
        layout = self.install_layout
        self.assertIn('state_root=/var/lib/bukae-temporal', layout)
        self.assertIn('pgdata="$state_root/postgres"', layout)
        self.assertIn('install -d -o root -g root -m 700 /etc/bukae-temporal /etc/bukae-temporal/config /etc/bukae-temporal/scripts /etc/bukae-temporal/secrets "$state_root"', layout)
        self.assertIn('if [[ ! -e "$pgdata" ]]; then', layout)
        self.assertIn('install -d -m 700 "$pgdata"', layout)
        self.assertNotIn('install -d -o root -g root -m 700 /var/lib/bukae-temporal/postgres', layout)
        self.assertNotIn('chown -R', layout)
        for line in layout.splitlines():
            if 'pgdata' in line or '/var/lib/bukae-temporal/postgres' in line:
                self.assertNotRegex(line, r'\b(chown|chmod)\b.*\bpgdata\b')

    def test_workflow_keeps_provenance_and_false_default_gate(self):
        self.assertIn("if: github.event_name == 'push' && github.ref == 'refs/heads/main' && vars.AI_CD_ENABLED == 'true'", self.workflow)
        self.assertIn("ref: ${{ github.sha }}", self.workflow)
        self.assertIn("needs.publish.outputs.digest", self.workflow)
        self.assertIn("runs-on: [self-hosted, Linux, X64, bukae-production-deploy]", self.workflow)
        self.assertIn("/usr/local/sbin/bukae-deploy-ai", self.workflow)
        self.assertNotIn("AWS-RunShellScript", self.workflow)
        self.assertNotIn("AI_CD_ENABLED: true", self.workflow)


if __name__ == "__main__":
    unittest.main()
