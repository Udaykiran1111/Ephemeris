"""Honesty lint (permanent): user-facing text never says a launch time or object is safe, cleared, go/no-go or
"window open", and never claims a collision-probability value.

Scanned: string literals of the backend modules that produce API and PDF text (Plan, alerts, assistant, reports,
status), real API responses (TestClient, offline), the frontend source and the built bundle (static pages
included), and generated PDFs. Comments and docstrings are not user-facing and are not scanned.

The only allowed uses are the defined phrases in ALLOWED ("Cannot be CLEAR" is a verdict explanation, "no
probability of collision is computed" a disclaimer). "safety-of-life" is not a forbidden word.
"""
from __future__ import annotations

import ast
import asyncio
import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile("|".join([
    r"\bsafe(?:ly)?\b",
    r"\bcleared\b",
    r"\bgo\s*/\s*no[- ]?go\b",
    r"\bno-go\b",
    r"\bwindow\s+(?:is\s+)?open\b",
    # probability as a claimed value: "probability of collision is 1e-4", "collision probability: 0.2", "3% chance"
    r"\bprobability(?:\s+of\s+(?:a\s+)?collision)?\s*(?:is|of|=|:|≈|~|<|>)\s*~?\s*\d",
    r"\bcollision\s+probability\s*(?:is|of|=|:|≈|~|<|>)\s*~?\s*\d",
    r"\d+(?:\.\d+)?\s*%\s*(?:chance|probability)",
    r"\b1\s*(?:in|:)\s*[\d,]+\s*(?:chance|probability)",
    r"(?-i:\bPc\s*(?:=|≈|<|>)\s*\d)",
]), re.IGNORECASE)
ALLOWED = ("Cannot be CLEAR", "no probability of collision is computed")
_ALLOWED_RE = re.compile("|".join(re.escape(a) for a in ALLOWED), re.IGNORECASE)

# Backend modules whose strings reach users (API JSON, footer/status lines, assistant replies, PDFs).
BACKEND_TEXT = [*sorted((ROOT / "backend/plan").glob("*.py")),
                *[ROOT / "backend/routers" / f"{m}.py" for m in ("plan", "alerts", "assistant", "mission", "launches",
                                                                   "public", "ingestion", "catalog", "entities",
                                                                   "lookangle", "cases", "reports", "auth")],
                *[ROOT / "backend" / f for f in ("assistant.py", "alert_report.py", "case_report.py", "reports.py",
                                                 "health.py", "monitors.py", "conjunction.py", "anomaly.py",
                                                 "alert_severity.py")]]


def violations(text: str) -> list[str]:
    clean = _ALLOWED_RE.sub(" ", text or "")
    return [clean[max(0, m.start() - 50):m.end() + 30].replace("\n", " ") for m in FORBIDDEN.finditer(clean)]


def python_strings(path: Path) -> list[str]:
    """String constants of a module, docstrings excluded (f-strings contribute their literal parts)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            out.append("".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            out.append(node.value)
    return out


_TS_COMMENTS = re.compile(r"/\*[\s\S]*?\*/|(?<![:\"'`\w])//[^\n]*")


def ts_text(path: Path) -> str:
    return _TS_COMMENTS.sub(" ", path.read_text(encoding="utf-8"))


class LintRules(unittest.TestCase):
    def test_rules(self):
        bad = ["This window is safe.", "launch safely", "object cleared", "GO/NO-GO", "go / no-go call", "no-go",
               "window open", "the window is open", "probability of collision is 1e-4", "collision probability: 0.02",
               "3% chance", "Pc = 1e-5", "1 in 10,000 chance"]
        good = ["Cannot be CLEAR: 3 objects", "no probability of collision is computed", "Not for safety-of-life use",
                "CLEAR", "unsafe_inline", "probability", "the window opens at", "pc: 96/6"]
        for t in bad:
            self.assertTrue(violations(t), t)
        for t in good:
            self.assertFalse(violations(t), t)


class BackendText(unittest.TestCase):
    def test_backend_literals(self):
        found = []
        for path in BACKEND_TEXT:
            if path.exists():
                for s in python_strings(path):
                    found += [f"{path.relative_to(ROOT)}: {v}" for v in violations(s)]
        self.assertEqual(found, [])

    def test_api_responses(self):
        env = {"JWT_SECRET": "3f9a0c71be52d846" * 4, "ENABLE_BACKGROUND_JOBS": "false", "SEED_DEMO_DATA": "false"}
        with mock.patch.dict(os.environ, env):
            from fastapi.testclient import TestClient

            from backend.main import app
            from backend.routers.alerts import monitor_status
            from backend.auth import create_token
            auth = {"Authorization": "Bearer " + create_token("lint", "analyst", 1)}
            texts = [TestClient(app).get("/plan/wording", headers=auth).text]
            now = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
            texts.append(str(monitor_status(None, False, now)))
            texts.append(str(monitor_status(now - timedelta(days=40), False, now,
                                            {"finished_at": now - timedelta(hours=1), "alerts_written": 0})))
        self.assertIn("18 SDS", texts[0])
        self.assertEqual([v for t in texts for v in violations(t)], [])


class FrontendText(unittest.TestCase):
    def test_frontend_source(self):
        found = []
        for path in sorted((ROOT / "frontend/src").rglob("*.ts*")):
            if path.name.endswith((".check.ts", ".test.ts", ".test.tsx", ".d.ts")) or "dev" in path.parts:
                continue
            found += [f"{path.relative_to(ROOT)}: {v}" for v in violations(ts_text(path))]
        self.assertEqual(found, [])

    def test_built_frontend(self):
        dist = ROOT / "frontend/dist"
        files = sorted(dist.glob("assets/*.js")) + sorted(dist.glob("*.html"))
        if not files:
            self.skipTest("frontend/dist not built")
        found = [f"{p.name}: {v}" for p in files for v in violations(p.read_text(encoding="utf-8", errors="replace"))]
        self.assertEqual(found, [])


class PdfText(unittest.TestCase):
    @staticmethod
    def text(pdf: bytes) -> str:
        import pymupdf
        return "\n".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))

    def test_alert_report(self):
        from backend.alert_report import render
        from tests.test_alert_report_pdf import NOW, alert, data
        rows = [alert(i, severity=s, rule=r) for i, (s, r) in enumerate(
            [("critical", "conjunction_risk"), ("high", "maneuver_detected"), ("medium", "orbit_decay_anomaly")])]
        for state in ("OK", "STALE"):
            t = self.text(render(data(rows, state=state, reasons=["feed late"]), 336, NOW))
            self.assertEqual(violations(t), [], state)

    def test_case_report(self):
        from tests.test_pdf_text import case_pdf
        self.assertEqual(violations(self.text(case_pdf("Analyst notes."))), [])

    def test_situation_report(self):
        from backend.reports import build_situation_report

        class Conn:
            async def fetch(self, *a, **k):
                return []

            async def fetchval(self, *a, **k):
                return 0

            async def fetchrow(self, *a, **k):
                return None

        t = self.text(asyncio.run(build_situation_report(Conn(), 24)))
        self.assertEqual(violations(t), [])


if __name__ == "__main__":
    unittest.main()
