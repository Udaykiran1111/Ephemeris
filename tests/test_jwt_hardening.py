"""Security audit S-02: token decoding never 500s, never echoes library internals, and requires exp/sub/role."""
import base64
import os
import time
import unittest
from unittest import mock

import jwt
from fastapi.testclient import TestClient

SECRET = "3f9a0c71be52d846" * 4


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class JwtHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict(os.environ, {"JWT_SECRET": SECRET, "ENABLE_BACKGROUND_JOBS": "false"})
        cls.env.start()
        from backend.main import app
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def get(self, token):
        return self.client.get("/cases", headers={"Authorization": "Bearer " + token})

    def test_crafted_headers_are_401_not_500(self):
        for header in (b"[" * 50000 + b"]" * 50000, b"[1,2]", b"\xff\xfe{", b'{"alg":"none"}'):
            r = self.get(b64(header) + "." + b64(b"{}") + ".c2ln")
            self.assertEqual(r.status_code, 401, header[:10])
            self.assertEqual(r.json()["detail"], "Invalid or expired token.")
        self.assertEqual(self.get("a" * 10000).status_code, 401)

    def test_claims_required(self):
        now = int(time.time())
        for claims in ({"sub": "x", "role": "admin"},                         # no exp: would never expire
                       {"role": "admin", "exp": now + 60},                    # no sub
                       {"sub": "x", "exp": now + 60}):                        # no role
            self.assertEqual(self.get(jwt.encode(claims, SECRET, algorithm="HS256")).status_code, 401, claims)

    def test_valid_token_still_works(self):
        tok = jwt.encode({"sub": "x", "role": "analyst", "exp": int(time.time()) + 60}, SECRET, algorithm="HS256")
        self.assertNotEqual(self.get(tok).status_code, 401)

    def test_pinned_pyjwt_is_patched(self):
        self.assertGreaterEqual(tuple(int(p) for p in jwt.__version__.split(".")[:2]), (2, 15))


if __name__ == "__main__":
    unittest.main()
