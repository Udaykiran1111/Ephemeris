"""Plan V2 window strip UI (B7): source-level checks of the new frontend files. Offline; reads files only.

The logic itself is checked by `npm run check` (frontend/src/components/plan/sweepStripModel.check.ts),
which `npm run build` runs first. These checks guard the wording and palette rules in the React source."""
import re
import unittest
from pathlib import Path

PLAN = Path(__file__).resolve().parent.parent / "frontend" / "src" / "components" / "plan"
FILES = ["SweepStrip.tsx", "SweepResults.tsx", "SweepPanel.tsx", "sweepStripModel.ts"]
FORBIDDEN = re.compile(r"\b(safe|safely|cleared|go/no-go|no-go|window open|probability)\b", re.IGNORECASE)
GREEN = re.compile(r"\b(?:bg|text|border|fill|stroke|ring)-(?:green|emerald|lime|teal)-\d+|#(?:0[0-9a-f]ff|22c55e|10b981|16a34a|4ade80)\b",
                   re.IGNORECASE)


def code_without_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return "\n".join(line for line in text.splitlines() if not line.strip().startswith("//"))


class SweepUiSource(unittest.TestCase):
    def setUp(self):
        self.src = {f: code_without_comments((PLAN / f).read_text(encoding="utf-8")) for f in FILES}

    def test_no_forbidden_words(self):
        for f, s in self.src.items():
            self.assertEqual(FORBIDDEN.findall(s), [], f)

    def test_no_green(self):
        for f, s in self.src.items():
            self.assertEqual(GREEN.findall(s), [], f)

    def test_pure_black_backgrounds(self):
        for f in ("SweepResults.tsx", "SweepPanel.tsx"):
            classes = re.findall(r"\bbg-[a-z]+(?:-[0-9]+)?(?:/\[?[0-9.]+\]?)?", self.src[f])
            unexpected = [c for c in classes if not c.startswith(("bg-black", "bg-white/", "bg-gray-300", "bg-[#"))]
            self.assertEqual(unexpected, [], f)
        self.assertIn('ctx.fillStyle = "#000000"', self.src["SweepStrip.tsx"])

    def test_required_text_and_fields(self):
        model = self.src["sweepStripModel.ts"]
        self.assertIn("No time can be marked CLEAR in this orbit band with public data.", model)
        results = self.src["SweepResults.tsx"]
        self.assertIn("noClearLine(summary.unresolved_total)", results)
        self.assertIn("summary.radius_model_name", results)
        # The 18 SDS warning is the server's text (backend/plan/wording.py), never a frontend copy.
        self.assertIn("<WarningBox text={summary.warning} />", results)
        self.assertNotIn("18th Space Defense Squadron", results)
        self.assertIn("formatIst(iv.start_utc)", results)
        self.assertIn("formatUtc(iv.start_utc)", results)
        self.assertIn("low_confidence_closest_per_second", results)
        # The plain line is rendered above the banner.
        self.assertLess(results.index("{line &&"), results.index("summary.unresolved_banner &&"))

    def test_tiers_carry_text_and_pattern(self):
        model = self.src["sweepStripModel.ts"]
        for text in ("inside radius: under 10 km", "inside radius: 10–25 km", "inside radius: 25 km to radius",
                     "cannot be CLEAR: unresolved objects", "no qualifying encounter at this sampling resolution"):
            self.assertIn(text, model)
        strip = self.src["SweepStrip.tsx"]
        self.assertIn('A: "cross", B: "diag4", C: "diag8"', strip)

    def test_build_runs_the_checks(self):
        pkg = (PLAN.parent.parent.parent / "package.json").read_text(encoding="utf-8")
        self.assertIn('"build": "npm run check && tsc -b && vite build"', pkg)

    def test_fixtures_never_under_public(self):
        public = PLAN.parent.parent.parent / "public"
        self.assertEqual([p.name for p in public.rglob("sweep_*.json")], [])   # public/ is copied into builds
        preview = (PLAN.parent.parent / "dev" / "SweepPreview.tsx").read_text(encoding="utf-8")
        self.assertIn('import.meta.glob("../../dev-fixtures/*.json")', preview)

    def test_dev_preview_not_in_production(self):
        app = (PLAN.parent.parent / "App.tsx").read_text(encoding="utf-8")
        self.assertIn("import.meta.env.DEV ? lazy(() => import(\"./dev/SweepPreview\")) : null", app)


if __name__ == "__main__":
    unittest.main()
