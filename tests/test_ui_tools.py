"""tools/ui: the screenshot API can only ever write to a scratch database, never the live one."""
import unittest

from tools.ui.serve_readonly_api import SCRATCH_DB, scratch_url


LIVE = "postgresql://ephemeris:x@localhost:5435/ephemeris"


class ScratchGuard(unittest.TestCase):
    def test_only_scratch_names(self):
        for ok in ("ephemeris_scratch_mig", "ephemeris_scratch_qa", "ephemeris_seed_verify"):
            self.assertTrue(SCRATCH_DB.match(ok), ok)
            self.assertTrue(scratch_url(LIVE, ok).endswith("/" + ok))
        for bad in ("ephemeris", "", None, "postgres", "ephemeris_scratch", "ephemeris_scratch_x;drop", "EPHEMERIS_SCRATCH_A"):
            with self.assertRaises(SystemExit):
                scratch_url(LIVE, bad)

    def test_screenshot_tool_blocks_external_hosts(self):
        from tools.ui import screenshots_s2  # noqa: F401  (imports, and reuses the intercepting CDP client)
        from tools.ui import screenshots as base
        src = open(base.__file__, encoding="utf-8").read()
        self.assertIn('u.hostname in ("127.0.0.1", "localhost")', src)
        self.assertIn("Fetch.failRequest", src)


if __name__ == "__main__":
    unittest.main()
