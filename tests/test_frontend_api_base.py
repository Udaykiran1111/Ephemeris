"""Frontend API base (Part A, 2026-11-27): relative /api by default, VITE_API_URL only as a local-dev override."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"


class ApiBase(unittest.TestCase):
    def test_one_module_reads_the_override_and_defaults_to_relative_api(self):
        readers = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.ts*") if "VITE_API_URL" in p.read_text(encoding="utf-8")]
        self.assertEqual(readers, ["lib/apiBase.ts"])
        src = (SRC / "lib" / "apiBase.ts").read_text(encoding="utf-8")
        self.assertIn('(override || "/api")', src)

    def test_no_hard_coded_api_host_in_src(self):
        for p in SRC.rglob("*.ts*"):
            text = p.read_text(encoding="utf-8")
            if p.name == "apiBase.ts":
                continue
            self.assertIsNone(re.search(r"https?://(localhost|127\.0\.0\.1):8000", text), p.name)

    def test_dev_proxy_forwards_api_to_the_local_api(self):
        cfg = (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
        self.assertIn('"/api"', cfg)
        # default 8000; scripts/start-local.cjs may pass another port (S5 A2)
        self.assertIn('target: `http://127.0.0.1:${process.env.EPHEMERIS_API_PORT || "8000"}`', cfg)
        self.assertIn("path.replace(/^\/api/, \"\")", cfg)

    def test_no_committed_env_sets_a_production_api_url(self):
        env = ROOT / "frontend" / ".env"
        if env.exists():
            self.assertNotIn("VITE_API_URL", env.read_text(encoding="utf-8"))

    def test_built_bundle_uses_relative_api(self):
        dist = ROOT / "frontend" / "dist" / "assets"
        if not dist.exists():
            self.skipTest("no build")
        for p in dist.glob("*.js"):
            self.assertNotIn("localhost:8000", p.read_text(encoding="utf-8", errors="ignore"), p.name)


if __name__ == "__main__":
    unittest.main()
