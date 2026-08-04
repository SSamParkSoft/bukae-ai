import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "deploy-ai-worker.yml"
DEPLOY_SCRIPT = REPO / "scripts" / "ai-worker-deploy.sh"
OPERATIONS_DOC = REPO / "docs" / "operations" / "ai-worker-ci-cd.md"


class AiDeploymentContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.deploy_script = DEPLOY_SCRIPT.read_text(encoding="utf-8")
        cls.operations_doc = OPERATIONS_DOC.read_text(encoding="utf-8")

    def test_main_push_ci_publish_and_protected_deploy_gate(self):
        self.assertIn("pull_request:", self.workflow)
        self.assertIn("branches:\n      - main", self.workflow)
        self.assertIn("needs: publish", self.workflow)
        self.assertIn("vars.AI_CD_ENABLED == 'true'", self.workflow)
        self.assertIn("push: true", self.workflow)
        self.assertIn("platforms: linux/amd64", self.workflow)
        self.assertNotIn("AI_CD_ENABLED: true", self.workflow)
        self.assertNotIn("workflow_dispatch:", self.workflow)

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

    def test_idle_gate_and_bounded_rollback(self):
        self.assertIn("/etc/bukae-ai-worker/idle-approved-until", self.deploy_script)
        self.assertIn("stat -c '%u:%a'", self.deploy_script)
        self.assertIn("approved_until", self.deploy_script)
        self.assertIn("approval_id", self.deploy_script)
        self.assertIn("mv \"${gate_path}\"", self.deploy_script)
        self.assertIn("docker stop --time 60", self.deploy_script)
        self.assertIn("old_image_id", self.deploy_script)
        self.assertIn("RESTORED_PREVIOUS_IMAGE", self.deploy_script)
        self.assertNotIn("running_activities", self.deploy_script)
        self.assertNotIn("worker_running_activities", self.deploy_script)

    def test_runtime_limits_labels_and_protected_diagnostics(self):
        for expected in (
            "--network host",
            "--read-only",
            "--tmpfs /tmp/bukae-ai",
            "--restart on-failure:3",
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

    def test_documentation_preserves_false_default_and_monitoring_boundary(self):
        self.assertIn("AI_CD_ENABLED", self.operations_doc)
        self.assertIn("absent or not exactly `true`", self.operations_doc)
        self.assertIn("Duplicate-free interruption is not claimed", self.operations_doc)
        self.assertIn("Loki/Grafana continuity is not claimed", self.operations_doc)
        self.assertIn("Never commit `.env`", self.operations_doc)


if __name__ == "__main__":
    unittest.main()
