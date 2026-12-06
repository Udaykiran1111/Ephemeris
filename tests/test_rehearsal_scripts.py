"""Item 10 scripts (static): the rehearsal has memory caps, the smoke test covers every required check, and the
scheduler probe has no internet route."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMOKE = (ROOT / "deploy/smoke_test.py").read_text(encoding="utf-8")
REHEARSE = (ROOT / "deploy/rehearse.sh").read_text(encoding="utf-8")


class Rehearsal(unittest.TestCase):
    def test_every_service_has_a_memory_cap(self):
        override = (ROOT / "deploy/docker-compose.rehearsal.yml").read_text(encoding="utf-8")
        prod = (ROOT / "deploy/docker-compose.prod.yml").read_text(encoding="utf-8")
        services = re.findall(r"(?m)^  ([a-z]+):(?: &\w+)?\s*$", prod.split("\nservices:\n")[1].split("\nnetworks:")[0])
        for svc in services:
            self.assertRegex(override, rf"(?m)^  {svc}:\s*\{{mem_limit: \d+[mg]\}}", svc)
        self.assertIn("docker-compose.rehearsal.yml", REHEARSE)
        self.assertIn("docker-compose.rehearsal.yml", SMOKE)
        self.assertEqual(SMOKE.count('"--memory"'), 2)

    def test_required_checks_present(self):
        for phrase in ("health OK", "401 without token", "no alice", "no rows added at startup", "lockout",
                       "per-user limit", "per-IP limit", "CORS", "security headers", "docs disabled",
                       "deploy.check", "sweep finished", "8 h window refused", "backup", "restore drill",
                       "scheduler (env off): no request", "monitors (env off): nothing run"):
            self.assertIn(phrase, SMOKE, phrase)

    def test_scheduler_probe_has_no_internet_route(self):
        self.assertIn('net = f"{PROJECT}_dbnet"', SMOKE)
        self.assertNotIn("egress", SMOKE)
        self.assertIn("internal: true", (ROOT / "deploy/docker-compose.prod.yml").read_text(encoding="utf-8"))

    def test_rehearsal_never_overwrites_a_real_env_file(self):
        self.assertIn('grep -q "# REHEARSAL"', REHEARSE)
        self.assertIn("-p ephemeris-rehearsal", REHEARSE)


if __name__ == "__main__":
    unittest.main()
