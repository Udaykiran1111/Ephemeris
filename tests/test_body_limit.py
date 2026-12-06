"""Security audit S-01: request bodies are capped before anything parses them (unauthenticated memory DoS)."""
import os
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


class BodyLimit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": "3f9a0c71be52d846" * 4, "ENABLE_BACKGROUND_JOBS": "false",
                                               "MAX_REQUEST_BYTES": str(1024 * 1024)})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def test_declared_oversize_is_413_before_auth(self):
        big = b'{"username":"' + b"a" * (2 * 1024 * 1024) + b'","password":"x"}'
        for path in ("/auth/login", "/plan/v2/sweeps", "/assistant/ask"):
            r = self.client.post(path, content=big, headers={"Content-Type": "application/json"})
            self.assertEqual(r.status_code, 413, path)
            self.assertIn("too large", r.json()["detail"])

    def test_chunked_oversize_is_cut_off(self):
        def gen():
            for _ in range(40):
                yield b"a" * 65536                              # 2.5 MiB, no Content-Length
        r = self.client.post("/auth/login", content=gen(), headers={"Content-Type": "application/json"})
        self.assertIn(r.status_code, (400, 413))               # FastAPI wraps body-read errors as 400

    def test_normal_body_passes(self):
        r = self.client.post("/auth/login", json={"username": "nobody", "password": "x" * 20})
        self.assertNotIn(r.status_code, (400, 413))

    def test_caddy_has_the_same_limit(self):
        self.assertIn("max_size 6MB", (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
