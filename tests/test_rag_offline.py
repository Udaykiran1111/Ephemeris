"""HF_HUB_OFFLINE is set only when the embedding model is fully cached. Offline (temp dirs)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import backend.rag as rag


def _make_snapshot(root: Path, *, weights=True, config=True):
    snap = root / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    if weights:
        (snap / "model.safetensors").write_bytes(b"x")
    if config:
        (snap / "config.json").write_text("{}")


class OfflineWhenCached(unittest.TestCase):
    def _env(self, home, **extra):
        env = {"HF_HOME": str(home), "SENTENCE_TRANSFORMERS_HOME": str(Path(home) / "st")}
        env.update(extra)
        return mock.patch.dict(os.environ, env, clear=False)

    def test_cached_model_sets_offline(self):
        with tempfile.TemporaryDirectory() as d:
            _make_snapshot(Path(d))
            with self._env(d):
                os.environ.pop("HF_HUB_OFFLINE", None)
                self.assertTrue(rag.apply_offline_mode_if_cached())
                self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")

    def test_missing_or_partial_model_stays_online(self):
        for kwargs in ({"weights": False}, {"config": False}, None):
            with tempfile.TemporaryDirectory() as d:
                if kwargs is not None:
                    _make_snapshot(Path(d), **kwargs)
                with self._env(d):
                    os.environ.pop("HF_HUB_OFFLINE", None)
                    self.assertFalse(rag.apply_offline_mode_if_cached(), kwargs)
                    self.assertNotIn("HF_HUB_OFFLINE", os.environ)

    def test_explicit_setting_wins(self):
        with tempfile.TemporaryDirectory() as d:
            _make_snapshot(Path(d))
            with self._env(d, HF_HUB_OFFLINE="0"):
                self.assertFalse(rag.apply_offline_mode_if_cached())
                self.assertEqual(os.environ["HF_HUB_OFFLINE"], "0")


if __name__ == "__main__":
    unittest.main()
