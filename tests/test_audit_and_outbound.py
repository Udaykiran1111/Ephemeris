"""Audit policy (rows for writes and sign-ins, none for plain reads) and no outbound feed calls from the API.

Part A of the 2026-11-27 fixes:
* plain reads (positions bulk/compact, entity list/detail/history, orbit details, alert/case lists) write no
  audit_log row; sign-ins, alert acknowledge/close, Plan screens/sweeps/uploads and exports still do;
* no backend module (everything outside pipeline/) calls celestrak.org or sets a browser User-Agent;
  /orbit_details serves SATCAT metadata from our own database only.
"""
import ast
import asyncio
import os
import socket
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

os.environ.setdefault("ENABLE_BACKGROUND_JOBS", "false")
os.environ.setdefault("SEED_DEMO_DATA", "false")

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def run(c):
    return asyncio.run(c)


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _func(tree: ast.Module, name: str):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function {name} not found")


def _audit_actions(node) -> list[str]:
    """Literal action names passed to log_action(...) inside `node` (second positional argument)."""
    out = []
    for call in ast.walk(node):
        if isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", None)) == "log_action":
            arg = call.args[1] if len(call.args) > 1 else None
            if isinstance(arg, ast.Constant):
                out.append(arg.value)
            elif isinstance(arg, ast.IfExp):
                out += [a.value for a in (arg.body, arg.orelse) if isinstance(a, ast.Constant)]
            else:
                out.append("<dynamic>")
    return out


# ─── 1. Plain reads write no audit rows ────────────────────────────────────────────

class ReadsWriteNoAuditRows(unittest.TestCase):
    READS = {
        "backend/routers/entities.py": ["list_entities", "get_bulk_positions", "get_compact_positions",
                                        "_bulk_positions_impl", "get_entity", "get_orbit_details",
                                        "get_orbit_details_by_norad"],
        "backend/routers/alerts.py": ["list_alerts"],
        "backend/routers/cases.py": ["list_cases", "get_case_tracking"],
    }

    def test_no_view_action_anywhere_in_the_backend(self):
        for path in BACKEND.rglob("*.py"):
            acts = _audit_actions(_tree(path))
            self.assertNotIn("view", acts, f"{path.relative_to(ROOT)} still audits a plain read")

    def test_read_endpoints_contain_no_audit_call(self):
        for rel, names in self.READS.items():
            tree = _tree(ROOT / rel)
            defined = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            for name in names:
                if name not in defined:
                    continue                                   # some names differ by router; skip absent ones
                self.assertEqual(_audit_actions(_func(tree, name)), [], f"{rel}:{name} writes an audit row")

    def test_entities_router_no_longer_imports_the_audit_writer(self):
        import backend.routers.entities as ent
        self.assertFalse(hasattr(ent, "log_action"))

    def test_alert_list_runtime_writes_nothing(self):
        import backend.routers.alerts as alerts_router
        from tests.alerting.test_alert_writers_and_api import ApiConn, Pool, alert_row
        audit = mock.AsyncMock()
        with mock.patch.object(alerts_router, "get_pool", return_value=Pool(ApiConn(rows=[alert_row()]))), \
             mock.patch.object(alerts_router, "log_action", audit), mock.patch("backend.audit.log_action", audit):
            out = run(alerts_router.list_alerts(status=None, rule=None, min_severity="high", include_suppressed=False,
                                                hours=24, limit=500, actor="t"))
        self.assertEqual(len(out), 1)
        audit.assert_not_awaited()

    def test_entity_list_runtime_writes_nothing(self):
        import backend.routers.entities as ent
        from tests.alerting.test_alert_writers_and_api import Pool

        class Conn:
            async def fetch(self, sql, *a):
                self.sql = sql
                return []
        audit = mock.AsyncMock()
        conn = Conn()
        with mock.patch.object(ent, "get_pool", return_value=Pool(conn)), mock.patch("backend.audit.log_action", audit):
            self.assertEqual(run(ent.list_entities(object_type=None, filter="all", limit=10, actor="t")), [])
        audit.assert_not_awaited()
        self.assertNotIn("audit_log", conn.sql)


# ─── 2. Writes, sign-ins and exports still write audit rows ────────────────────────

class WritesKeepAuditRows(unittest.TestCase):
    EXPECTED = {
        ("backend/routers/auth.py", "login"): {"login"},
        ("backend/routers/alerts.py", "_transition"): {"<dynamic>"},     # acknowledge_alert / close_alert
        ("backend/routers/cases.py", "create_case"): {"create_case"},
        ("backend/routers/plan.py", "_start_v2_job"): {"start_sweep", "start_screen_v2", "save_sweep"},
        ("backend/routers/plan.py", "cancel_sweep_v2"): {"cancel_sweep"},
        ("backend/routers/plan.py", "create_screen"): {"save_screen"},
        ("backend/routers/plan.py", "screen_provided"): {"screen_provided"},
        ("backend/routers/plan.py", "upload_trajectory"): {"upload_trajectory"},
        ("backend/routers/plan.py", "export_saved_sweep_v2"): {"export_json"},
        ("backend/routers/plan.py", "export_machine_pdf"): {"export_pdf"},
        ("backend/routers/plan.py", "export_plan_pdf"): {"export_pdf"},
        ("backend/routers/reports.py", "situation_report"): {"generate_report"},
        ("backend/routers/reports.py", "alerts_report"): {"generate_report"},
    }

    def test_each_write_endpoint_audits(self):
        for (rel, name), want in self.EXPECTED.items():
            got = set(_audit_actions(_func(_tree(ROOT / rel), name)))
            self.assertTrue(want <= got, f"{rel}:{name} audits {sorted(got)}, expected {sorted(want)}")

    def test_acknowledge_and_close_runtime_write_one_row_each(self):
        import backend.routers.alerts as alerts_router
        from tests.alerting.test_alert_writers_and_api import ApiConn, Pool
        user = {"username": "ana", "role": "analyst"}
        for fn, kw, action in ((alerts_router.acknowledge_alert, {}, "acknowledge_alert"),
                               (alerts_router.close_alert, {"body": alerts_router.CloseRequest(reason="checked")},
                                "close_alert")):
            audit = mock.AsyncMock()
            with mock.patch.object(alerts_router, "get_pool", return_value=Pool(ApiConn())), \
                 mock.patch.object(alerts_router, "log_action", audit):
                run(fn(7, user=user, **kw))
            audit.assert_awaited_once()
            self.assertEqual(audit.await_args.args[:4], ("ana", action, "alert", 7))

    def test_saved_sweep_export_runtime_writes_a_row(self):
        import backend.routers.plan as plan
        audit = mock.AsyncMock()
        row = {"id": 5, "data_scope": "shared"}
        with mock.patch.object(plan, "_saved_or_404", mock.AsyncMock(return_value=row)), \
             mock.patch.object(plan, "log_action", audit), mock.patch.object(plan, "_actor", return_value="ana"):
            resp = run(plan.export_saved_sweep_v2(5, authorization="Bearer x"))
        self.assertEqual(resp.status_code, 200)
        audit.assert_awaited_once()
        self.assertEqual(audit.await_args.args[:4], ("ana", "export_json", "plan_sweep", 5))

    def test_refused_export_writes_no_row(self):
        import backend.routers.plan as plan
        from fastapi import HTTPException
        audit = mock.AsyncMock()
        row = {"id": 6, "data_scope": "owner"}
        with mock.patch.object(plan, "_saved_or_404", mock.AsyncMock(return_value=row)), \
             mock.patch.object(plan, "log_action", audit):
            with self.assertRaises(HTTPException) as cm:
                run(plan.export_saved_sweep_v2(6, authorization=None))
        self.assertEqual(cm.exception.status_code, 403)
        audit.assert_not_awaited()

    def test_cancel_runtime_writes_a_row(self):
        import backend.routers.plan as plan
        audit = mock.AsyncMock()
        job = mock.Mock()
        fake_tracker = mock.Mock()
        fake_tracker.cancel.return_value.public.return_value = {"status": "CANCELLED"}
        with mock.patch.object(plan, "_job_or_404", return_value=job), mock.patch.object(plan, "log_action", audit), \
             mock.patch.object(plan, "_actor", return_value="ana"), \
             mock.patch("backend.plan.sweep_jobs.tracker", fake_tracker):
            self.assertEqual(run(plan.cancel_sweep_v2("j1", authorization="Bearer x")), {"status": "CANCELLED"})
        self.assertEqual(audit.await_args.args[:3], ("ana", "cancel_sweep", "plan_sweep"))


# ─── 3. No outbound feed request, no browser User-Agent, outside pipeline/ ──────────

BROWSER_UA_TOKENS = ("Mozilla/", "AppleWebKit", "Chrome/", "Safari/", "Gecko/", "Edg/")
LEGACY_FETCHERS = ("ingestion.celestrak_client", "ingestion.main", "ingestion.satcat_bulk", "ingestion.launch_main")


class NoOutboundCelesTrakFromTheBackend(unittest.TestCase):
    def _strings_and_imports(self, path: Path):
        tree = _tree(path)
        strings, imports = [], []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                strings.append(node.value)
            elif isinstance(node, ast.JoinedStr):
                strings.append("".join(v.value for v in node.values if isinstance(v, ast.Constant)))
            elif isinstance(node, ast.Import):
                imports += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
        return strings, imports

    def test_backend_never_names_celestrak_hosts_or_browser_agents(self):
        checked = 0
        for path in BACKEND.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            checked += 1
            strings, imports = self._strings_and_imports(path)
            rel = path.relative_to(ROOT)
            for s in strings:
                low = s.lower()
                self.assertNotIn("celestrak.org", low, f"{rel} names a CelesTrak URL: {s[:80]!r}")
                for tok in BROWSER_UA_TOKENS:
                    self.assertNotIn(tok, s, f"{rel} carries a browser User-Agent token {tok!r}")
            for mod in imports:
                self.assertFalse(any(mod == m or mod.startswith(m + ".") for m in LEGACY_FETCHERS),
                                 f"{rel} imports the legacy feed fetcher {mod}")
        self.assertGreater(checked, 40)

    def test_entities_router_has_no_http_client(self):
        strings, imports = self._strings_and_imports(BACKEND / "routers" / "entities.py")
        for mod in ("httpx", "requests", "urllib.request", "aiohttp"):
            self.assertNotIn(mod, imports)
        self.assertFalse(any("records.php" in s for s in strings))

    def test_the_scan_catches_a_planted_violation(self):
        planted = 'import httpx\nUA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0"}\n' \
                  'URL = f"https://celestrak.org/satcat/records.php?CATNR={1}"\nfrom ingestion.celestrak_client import X\n'
        tmp = ROOT / "logs" / "_planted_outbound_check.py"
        tmp.parent.mkdir(exist_ok=True)
        tmp.write_text(planted, encoding="utf-8")
        try:
            strings, imports = self._strings_and_imports(tmp)
        finally:
            tmp.unlink()
        self.assertTrue(any("celestrak.org" in s for s in strings))
        self.assertTrue(any("Mozilla/" in s for s in strings))
        self.assertIn("ingestion.celestrak_client", imports)


class OrbitDetailsSatcatIsLocal(unittest.TestCase):
    class Conn:
        def __init__(self, row):
            self.row, self.sql = row, []

        async def fetchrow(self, sql, *a):
            self.sql.append(sql)
            return self.row

    ENTITY = {"country": None, "launch_date": None}

    def _no_network(self):
        real = socket.socket.connect

        def refuse(sock, address, *a, **k):
            host = address[0] if isinstance(address, tuple) else str(address)
            if host in ("127.0.0.1", "::1", "localhost"):          # the event loop's own self-pipe on Windows
                return real(sock, address, *a, **k)
            raise AssertionError(f"outbound connection attempted to {host}")
        return mock.patch.object(socket.socket, "connect", refuse)

    def test_missing_satcat_row_is_reported_not_available(self):
        import backend.routers.entities as ent
        conn = self.Conn(None)
        with self._no_network():
            satcat = ent.satcat_fields(run(ent.local_satcat_metadata(25544, conn)), self.ENTITY)
        self.assertIn("satcat_staging", conn.sql[0])
        for key in ("country", "launch_date", "launch_site", "decay_date", "rcs_size_class"):
            self.assertEqual(satcat[key], "not available", key)
        self.assertIsNone(satcat["satcat_source"])

    def test_present_row_is_served_from_our_copy(self):
        import backend.routers.entities as ent
        row = {"owner": "ISS", "launch_date": date(1998, 11, 20), "launch_site": "TYMSC", "decay_date": None,
               "raw_object_type": "PAY", "fetched_at": datetime(2026, 11, 24, 6, 0, tzinfo=timezone.utc)}
        with self._no_network():
            satcat = ent.satcat_fields(run(ent.local_satcat_metadata(25544, self.Conn(row))), self.ENTITY)
        self.assertEqual((satcat["country"], satcat["launch_date"], satcat["launch_site"]), ("ISS", "1998-11-20", "TYMSC"))
        self.assertEqual(satcat["decay_date"], "none recorded")
        self.assertEqual(satcat["rcs_size_class"], "not available")       # our SATCAT copy has no RCS
        self.assertEqual(satcat["satcat_source"]["table"], "satcat_staging")

    def test_satcat_lookup_never_writes(self):
        import inspect

        import backend.routers.entities as ent
        src = inspect.getsource(ent.local_satcat_metadata) + inspect.getsource(ent.satcat_fields)
        for verb in ("UPDATE", "INSERT", "DELETE", "execute("):
            self.assertNotIn(verb, src)
        self.assertFalse(hasattr(ent, "get_or_fetch_satcat_metadata"))


class LegacyLoopsRemoved(unittest.TestCase):
    def test_api_has_no_in_process_feed_loops(self):
        import backend.main as main
        self.assertFalse(hasattr(main, "run_ingestion_background_loop"))
        self.assertFalse(hasattr(main, "run_satcat_background_loop"))
        self.assertFalse(main.INGESTION_POLLING_ENABLED)


if __name__ == "__main__":
    unittest.main()
