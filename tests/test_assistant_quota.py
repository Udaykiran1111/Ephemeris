"""Item 4: daily Gemini caps (site and per user), graceful offline fallback, cap state in the response. Offline."""
import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from backend import assistant, assistant_quota as q

ROOT = Path(__file__).resolve().parent.parent
DAY = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


class Counters(unittest.TestCase):
    def setUp(self):
        q.reset_for_tests()

    def test_site_and_user_caps(self):
        env = {"ASSISTANT_DAILY_CAP": "3", "ASSISTANT_USER_DAILY_CAP": "2"}
        q.reserve("ana", DAY, env)
        q.reserve("ana", DAY, env)
        with self.assertRaises(q.QuotaExhausted) as ctx:
            q.reserve("ana", DAY, env)
        self.assertEqual(ctx.exception.reason, "user_daily_cap")
        q.reserve("ben", DAY, env)
        with self.assertRaises(q.QuotaExhausted) as ctx:
            q.reserve("cy", DAY, env)
        self.assertEqual(ctx.exception.reason, "site_daily_cap")
        s = q.snapshot("ana", DAY, env)
        self.assertEqual((s["site_used"], s["site_cap"], s["user_used"], s["user_cap"]), (3, 3, 2, 2))
        q.reserve("cy", datetime(2026, 12, 7, 0, 1, tzinfo=timezone.utc), env)    # new UTC day: reset

    def test_state_survives_a_restart_and_never_holds_the_key(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"EPHEMERIS_STATE_DIR": d,
                                                                             "GEMINI_API_KEY": "AIza-secret-value"}):
            q.reserve("ana", DAY, {"ASSISTANT_DAILY_CAP": "5", "ASSISTANT_USER_DAILY_CAP": "5"})
            q.reset_for_tests()                                              # "restart": memory gone
            self.assertEqual(q.snapshot("ana", DAY)["user_used"], 1)
            text = (Path(d) / q.STATE_FILE).read_text(encoding="utf-8")
            self.assertNotIn("AIza", text)
            self.assertEqual(json.loads(text)["day"], "2026-12-06")


class Fallback(unittest.TestCase):
    def setUp(self):
        q.reset_for_tests()

    def ask(self, env, gemini=None):
        mock_answer = {"answer": "Not found in Ephemeris records.", "queries_run": [], "incidents_retrieved": [],
                       "grounded": False, "sources": []}
        settings = mock.Mock(gemini_api_key=env.get("GEMINI_API_KEY", ""), groq_api_key="", anthropic_api_key="",
                             llm_provider="gemini")
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(assistant, "load_settings", return_value=settings), \
             mock.patch.object(assistant, "_ask_mock", mock.AsyncMock(return_value=dict(mock_answer))), \
             mock.patch.object(assistant, "_ask_gemini", gemini or mock.AsyncMock()):
            return asyncio.run(assistant.ask_assistant(None, "where is the ISS?", user="ana"))

    def test_no_key_answers_offline(self):
        r = self.ask({})
        self.assertEqual((r["assistant_quota"]["mode"], r["assistant_quota"]["reason"]), ("offline", "no_llm_key"))

    def test_cap_reached_mid_question_falls_back_and_says_so(self):
        async def gemini(conn, question, key, user=None):
            q.reserve(user)                                      # as the real loop does before each request
            q.reserve(user)
            return {"answer": "x", "queries_run": [], "incidents_retrieved": []}
        env = {"GEMINI_API_KEY": "k", "ASSISTANT_DAILY_CAP": "100", "ASSISTANT_USER_DAILY_CAP": "1"}
        r = self.ask(env, gemini)
        self.assertEqual(r["assistant_quota"]["mode"], "offline")
        self.assertEqual(r["assistant_quota"]["reason"], "user_daily_cap")
        self.assertEqual(r["answer"], "Not found in Ephemeris records.")

    def test_under_cap_reports_gemini_and_counters(self):
        async def gemini(conn, question, key, user=None):
            q.reserve(user)
            return {"answer": "ok", "queries_run": [], "incidents_retrieved": []}
        r = self.ask({"GEMINI_API_KEY": "k", "ASSISTANT_DAILY_CAP": "10", "ASSISTANT_USER_DAILY_CAP": "5"}, gemini)
        self.assertEqual(r["assistant_quota"]["mode"], "gemini")
        self.assertEqual(r["assistant_quota"]["user_used"], 1)
        self.assertEqual(set(r["assistant_quota"]), {"mode", "reason", "day_utc", "site_used", "site_cap",
                                                     "user_used", "user_cap"})           # counters only, no key

    def test_every_gemini_request_is_reserved(self):
        src = (ROOT / "backend/assistant.py").read_text(encoding="utf-8")
        i = src.index("quota.reserve(user)     # every Gemini request")
        self.assertLess(i, src.index("client.models.generate_content("))
        self.assertIn("assistant_quota: dict | None = None", (ROOT / "backend/routers/assistant.py").read_text(encoding="utf-8"))
        self.assertIn("assistantQuotaNote", (ROOT / "frontend/src/components/AssistantPanel.tsx").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
