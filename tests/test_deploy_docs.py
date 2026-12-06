"""Item 9: the deploy docs cover every required step and every file they name exists."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = {n: (ROOT / "docs" / n).read_text(encoding="utf-8")
        for n in ("DEPLOY_ORACLE.md", "RUNBOOK.md", "LAUNCH_CHECKLIST.md", "MONITORING.md")}
RUNTIME = ("deploy/.env.production", "deploy/seed", "deploy/backups", "deploy/rclone")   # made on the VM, not in git
PENDING = {"deploy/smoke_test.sh", "deploy/rehearsal.md"}            # added by item 10


class DeployDocs(unittest.TestCase):
    def test_every_named_deploy_file_exists(self):
        for name, text in DOCS.items():
            for path in set(re.findall(r"deploy/[A-Za-z0-9_./-]*[A-Za-z0-9_]", text)):
                if path.startswith(RUNTIME) or path in PENDING or path == "deploy/systemd/ephemeris":
                    continue
                self.assertTrue((ROOT / path).exists(), f"{name}: {path}")

    def test_deploy_guide_steps(self):
        d = DOCS["DEPLOY_ORACLE.md"]
        for phrase in ("VM.Standard.A1.Flex", "OCPUs = 2", "Memory = 12 GB", "Security List", "/32", "TCP | `22`",
                       "`0.0.0.0/0` | TCP | `80`", "`0.0.0.0/0` | TCP | `443`", "ssh-keygen", "A record",
                       "docker-ce", "git archive", "backend.accounts create", "pg_restore", "verify_seed",
                       "EPHEMERIS_SCHEDULER_ENABLED=true", "monitor_control SET enabled = true", "netfilter-persistent"):
            self.assertIn(phrase, d, phrase)

    def test_runbook_sections(self):
        r = DOCS["RUNBOOK.md"]
        for h in ("Backups", "Restore", "Rebuild from nothing", "Update to a new release", "Roll back",
                  "Clear a scheduler halt", "Rotate secrets", "VM reclaimed"):
            self.assertRegex(r, rf"(?m)^## \d+\. {h}")


if __name__ == "__main__":
    unittest.main()
