"""Plan honesty (TEST_GUIDE H5/H7): the 18 SDS warning on every V1/OEM result, saved screen and export, from one
wording source; the optional synthetic flag (V1 JSON field, OEM COMMENT line) and its banner. Offline."""
import asyncio
import json
import re
import unittest
from pathlib import Path

from pydantic import ValidationError

from backend.plan import screen_store, screen_v2, wording
from backend.plan.models import ProvidedTrajectory
from backend.plan.oem import is_synthetic_comment, parse_oem
from backend.plan.provided_screen import screen_provided_trajectory
from backend.plan.wording import CONJUNCTION_ASSESSMENT_WARNING, SYNTHETIC_BANNER

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "testpack"
FRONT = ROOT / "frontend" / "src"


def v1_doc(**over) -> dict:
    doc = json.loads((PACK / "v1" / "v1_valid_550km.json").read_text(encoding="utf-8"))
    doc.pop("synthetic", None)
    doc.update(over)
    return doc


def screen(traj: ProvidedTrajectory, state: str) -> dict:
    ingestion = {"state": state, "reasons": [], "last_success_at": "2026-12-06T05:05:45Z"}
    return asyncio.run(screen_provided_trajectory(traj, [], ingestion, feeds={"groups": ["active"], "since": None},
                                                  no_elements=3))


class OneWordingSource(unittest.TestCase):
    def test_v2_uses_the_same_objects(self):
        self.assertIs(screen_v2.CONJUNCTION_ASSESSMENT_WARNING, wording.CONJUNCTION_ASSESSMENT_WARNING)
        self.assertIs(screen_v2.SYNTHETIC_BANNER, wording.SYNTHETIC_BANNER)

    def test_warning_text(self):
        for part in ("Not for conjunction assessment.", "18th Space Defense Squadron (18 SDS)",
                     "Not for safety-of-life use."):
            self.assertIn(part, CONJUNCTION_ASSESSMENT_WARNING)
        self.assertEqual(SYNTHETIC_BANNER, "SYNTHETIC TRAJECTORY — not a real vehicle")

    def test_no_copy_of_the_wording_in_backend_or_frontend(self):
        needle = "18th Space Defense Squadron"
        hits = [str(p.relative_to(ROOT)) for base in (ROOT / "backend", FRONT)
                for p in base.rglob("*") if p.suffix in (".py", ".ts", ".tsx") and p.is_file()
                and needle in p.read_text(encoding="utf-8", errors="ignore")]
        self.assertEqual(hits, [str(Path("backend/plan/wording.py"))])


class V1Results(unittest.TestCase):
    def test_unflagged_result_has_warning_and_no_banner(self):
        for state in ("STALE", "OK"):                        # freshness-gate path and full screen path
            r = screen(ProvidedTrajectory.model_validate(v1_doc()), state)
            self.assertEqual(r["warning"], CONJUNCTION_ASSESSMENT_WARNING, state)
            self.assertIs(r["synthetic"], False)
            self.assertIsNone(r["synthetic_banner"])

    def test_flagged_result_has_warning_and_banner(self):
        for state in ("STALE", "OK"):
            r = screen(ProvidedTrajectory.model_validate(v1_doc(synthetic=True)), state)
            self.assertEqual(r["warning"], CONJUNCTION_ASSESSMENT_WARNING)
            self.assertIs(r["synthetic"], True)
            self.assertEqual(r["synthetic_banner"], SYNTHETIC_BANNER)

    def test_flag_is_optional_and_strictly_boolean(self):
        self.assertFalse(ProvidedTrajectory.model_validate(v1_doc()).synthetic)
        for bad in ("yes", 1, "true", None):
            with self.assertRaises(ValidationError, msg=repr(bad)):
                ProvidedTrajectory.model_validate(v1_doc(synthetic=bad))

    def test_validate_raw_reports_the_flag(self):
        out = screen_store.validate_raw(json.dumps(v1_doc(synthetic=True)).encode(), "json")
        self.assertTrue(out["ok"])
        self.assertIs(out["summary"]["synthetic"], True)
        self.assertIs(out["trajectory"]["synthetic"], True)        # stored in plan_trajectories.normalized


class OemFlag(unittest.TestCase):
    RAW = (PACK / "oem" / "oem_valid_teme_utc.oem").read_text(encoding="utf-8")

    def test_comment_marks_synthetic(self):
        res = parse_oem(self.RAW.encode())
        self.assertTrue(res.ok, res.errors)
        self.assertTrue(res.trajectory.synthetic)
        self.assertTrue(res.summary["synthetic"])
        self.assertTrue(any(n.startswith("Marked SYNTHETIC by the COMMENT on line") for n in res.notes))

    def test_without_the_comment_not_synthetic(self):
        raw = "\n".join(l for l in self.RAW.splitlines() if not l.startswith("COMMENT")).encode()
        res = parse_oem(raw)
        self.assertTrue(res.ok, res.errors)
        self.assertFalse(res.trajectory.synthetic)
        self.assertFalse(any("SYNTHETIC" in n for n in res.notes))

    def test_only_a_first_word_SYNTHETIC_counts(self):
        self.assertTrue(is_synthetic_comment("COMMENT SYNTHETIC"))
        self.assertTrue(is_synthetic_comment("COMMENT SYNTHETIC — not a real vehicle"))
        self.assertTrue(is_synthetic_comment("COMMENT SYNTHETIC: test arc"))
        for no in ("COMMENT not SYNTHETIC", "COMMENT synthetic arc", "COMMENT SYNTHETICALLY", "COMMENT",
                   "OBJECT_NAME = SYNTHETIC"):
            self.assertFalse(is_synthetic_comment(no), no)

    def test_flagged_oem_screen_carries_banner(self):
        r = screen(parse_oem(self.RAW.encode()).trajectory, "STALE")
        self.assertEqual(r["synthetic_banner"], SYNTHETIC_BANNER)
        self.assertEqual(r["warning"], CONJUNCTION_ASSESSMENT_WARNING)


class SavedScreensAndExports(unittest.TestCase):
    def test_old_saved_row_gets_warning_but_no_synthetic_claim(self):
        row = screen_store._screen_row({"screen_id": 1, "result": json.dumps({"outcome": "CLEAR"})})
        self.assertEqual(row["result"]["warning"], CONJUNCTION_ASSESSMENT_WARNING)
        self.assertNotIn("synthetic", row["result"])               # unknown, never claimed false

    def test_new_saved_row_keeps_its_flag(self):
        stored = {"outcome": "CANNOT_SCREEN", **wording.honesty_fields(True)}
        row = screen_store._screen_row({"screen_id": 2, "result": json.dumps(stored)})
        self.assertEqual(row["result"]["synthetic_banner"], SYNTHETIC_BANNER)

    def test_list_reads_the_flag_from_the_stored_result(self):
        import inspect
        self.assertIn("(s.result->>'synthetic')::boolean AS synthetic", inspect.getsource(screen_store.list_screens))

    def test_export_routes_carry_warning_banner_scope_guard_and_audit(self):
        src = (ROOT / "backend" / "routers" / "plan.py").read_text(encoding="utf-8")
        for route in ('"/screens/{screen_id}/export"', '"/v2/saved-sweeps/{sweep_id}/export"'):
            start = src.index(route)
            body = src[start:src.index("\n@router", start + 1)]
            for part in ("CONJUNCTION_ASSESSMENT_WARNING", "SYNTHETIC_BANNER", "ensure_exportable", "log_action"):
                self.assertIn(part, body, (route, part))
        self.assertIn('"/wording"', src)


class FrontendWiring(unittest.TestCase):
    def test_plan_tab_renders_server_warning_and_banner(self):
        src = (FRONT / "components" / "plan" / "PlanTab.tsx").read_text(encoding="utf-8")
        self.assertIn("<WarningBox text={result.warning} />", src)
        self.assertIn("result.synthetic_banner", src)
        self.assertIn("exportScreen(", src)
        self.assertIn("h.synthetic &&", src)

    def test_examples_are_flagged(self):
        src = (FRONT / "components" / "plan" / "providedValidation.ts").read_text(encoding="utf-8")
        body = src[src.index("export function exampleTrajectory"):]
        self.assertRegex(body, r"synthetic:\s*true")

    def test_empty_state_uses_server_wording(self):
        src = (FRONT / "components" / "plan" / "SweepPanel.tsx").read_text(encoding="utf-8")
        self.assertIn("<WarningBox text={wording?.warning} />", src)
        self.assertNotRegex((FRONT / "components" / "plan" / "SweepResults.tsx").read_text(encoding="utf-8"),
                            re.compile(r"WarningBox\(\{\s*text\s*=", re.S))


class TestPackFlagged(unittest.TestCase):
    def test_every_v1_and_oem_file_is_flagged(self):
        for p in sorted((PACK / "v1").glob("*.json")):
            self.assertIs(json.loads(p.read_text(encoding="utf-8")).get("synthetic"), True, p.name)
        for p in sorted((PACK / "oem").glob("*.oem")):
            lines = p.read_text(encoding="utf-8").splitlines()
            self.assertTrue(any(is_synthetic_comment(l.strip()) for l in lines), p.name)


if __name__ == "__main__":
    unittest.main()
