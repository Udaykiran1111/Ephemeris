"""API refuses to start / sign tokens with an unset or placeholder JWT_SECRET. Offline."""
import asyncio
import os
import unittest
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

from backend.config import DEV_JWT_FLAG, DEV_JWT_SECRET, JwtSecretError, resolve_jwt_secret  # noqa: E402

STRONG = "x" * 48


def env(**kv):
    """Patch env with exact JWT_SECRET / dev-flag state (None = removed)."""
    patcher = mock.patch.dict(os.environ, {}, clear=False)

    class _Ctx:
        def __enter__(self):
            patcher.start()
            for k in ("JWT_SECRET", DEV_JWT_FLAG):
                os.environ.pop(k, None)
            for k, v in kv.items():
                if v is not None:
                    os.environ[k] = v
            return self

        def __exit__(self, *a):
            patcher.stop()
    return _Ctx()


class ResolveSecret(unittest.TestCase):
    def test_unset_empty_and_placeholders_refused(self):
        for value in (None, "", "   ", DEV_JWT_SECRET, "changeme", "SECRET"):
            with self.subTest(value=value), env(JWT_SECRET=value):
                with self.assertRaises(JwtSecretError):
                    resolve_jwt_secret()

    def test_strong_secret_accepted(self):
        with env(JWT_SECRET=STRONG):
            self.assertEqual(resolve_jwt_secret(), STRONG)

    def test_dev_flag_allows_dev_secret_explicitly(self):
        with env(**{DEV_JWT_FLAG: "1"}):
            self.assertEqual(resolve_jwt_secret(), DEV_JWT_SECRET)
        with env(**{DEV_JWT_FLAG: "0"}):
            with self.assertRaises(JwtSecretError):
                resolve_jwt_secret()

    def test_settings_never_carry_the_shared_default(self):
        from backend.config import load_settings
        with env():
            self.assertEqual(load_settings().jwt_secret, "")


class AuthAndStartup(unittest.TestCase):
    def test_token_signing_refused_without_secret(self):
        from backend.auth import create_token, decode_token
        with env():
            with self.assertRaises(JwtSecretError):
                create_token("ana", "analyst")
        with env(JWT_SECRET=STRONG):
            tok = create_token("ana", "analyst")
            self.assertEqual(decode_token(tok)["sub"], "ana")

    def test_lifespan_refuses_to_start(self):
        import backend.main as main
        from fastapi import FastAPI
        init = mock.AsyncMock()

        async def start():
            async with main.lifespan(FastAPI()):
                pass

        with env(), mock.patch.object(main, "init_pool", init):
            with self.assertRaises(JwtSecretError):
                asyncio.run(start())
        init.assert_not_called()  # refused before touching the database


if __name__ == "__main__":
    unittest.main()
