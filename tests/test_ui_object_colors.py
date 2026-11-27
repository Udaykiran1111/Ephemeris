"""UI Batch 1 (PLAN_AND_STATE § 7): one source for object colours, self-hosted Inter, pure black, glass panels.
Offline, static checks on frontend/src (and on frontend/dist when a build exists)."""
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
SRC = FRONT / "src"
SOURCE = SRC / "lib" / "objectColors.ts"
EXPECTED = {"payload": "#ffffff", "debris": "#ff8fab", "rocket_body": "#6cb4ff"}
SEVERITY = {"critical": "#e66767", "high": "#ec835a"}          # SidePanel.tsx; must stay unchanged
CONSUMERS = ("components/Globe.tsx", "components/HeroGlobe.tsx", "components/shell/ObjectsPanel.tsx", "pages/Home.tsx")
STACK = '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter Variable", Inter, "Segoe UI", sans-serif'


def read(rel):
    return (SRC / rel).read_text(encoding="utf-8")


def object_colors() -> dict:
    block = re.search(r"export const OBJECT_COLORS = \{(.*?)\} as const;", SOURCE.read_text(encoding="utf-8"), re.S)
    assert block, "OBJECT_COLORS not found in lib/objectColors.ts"
    return {k: v.lower() for k, v in re.findall(r'(\w+):\s*"(#[0-9a-fA-F]{6})"', block.group(1))}


def lab(hex_):
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    x = (0.4124 * lin[0] + 0.3576 * lin[1] + 0.1805 * lin[2]) / 0.95047
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    z = (0.0193 * lin[0] + 0.1192 * lin[1] + 0.9505 * lin[2]) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116  # noqa: E731
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def delta_e(a, b):
    return math.dist(lab(a), lab(b))


class ObjectColours(unittest.TestCase):
    def test_owner_values(self):
        c = object_colors()
        for k, v in EXPECTED.items():
            self.assertEqual(c.get(k), v, k)

    def test_every_consumer_uses_the_one_source(self):
        for rel in CONSUMERS:
            text = read(rel)
            self.assertRegex(text, r'from "(\.\./)+lib/objectColors"', rel)

    def test_no_second_definition_anywhere(self):
        """Any other palette for object types (in src or tailwind) would let the globe, legend and panel diverge."""
        pattern = re.compile(r'\b(payload|debris|rocket_?body)\s*:\s*["\']#[0-9a-fA-F]{3,8}["\']')
        offenders = []
        for path in SRC.rglob("*"):
            if path.suffix in (".ts", ".tsx", ".js", ".css") and path != SOURCE:
                text = path.read_text(encoding="utf-8")
                if pattern.search(text) or re.search(r"\bOBJECT_COLORS\s*=", text):
                    offenders.append(str(path.relative_to(FRONT)))
        tw = (FRONT / "tailwind.config.js").read_text(encoding="utf-8")
        if pattern.search(tw) or re.search(r'\b(rocketbody|unknownobj)\s*:', tw):
            offenders.append("tailwind.config.js")
        self.assertEqual(offenders, [])

    def test_severity_palette_separate_and_unchanged(self):
        side = read("components/shell/SidePanel.tsx").lower()
        for v in SEVERITY.values():
            self.assertIn(v, side)
        for name, obj in object_colors().items():
            for sev_name, sev in SEVERITY.items():
                self.assertNotEqual(obj, sev, f"{name} uses the {sev_name} severity colour")
        self.assertGreaterEqual(delta_e(EXPECTED["debris"], SEVERITY["critical"]), 20)   # measured 24
        self.assertGreaterEqual(delta_e(EXPECTED["debris"], SEVERITY["high"]), 20)       # measured 37

    def test_white_dots_get_an_outline_and_colour_is_not_the_only_cue(self):
        src = SOURCE.read_text(encoding="utf-8")
        self.assertIn("WHITE_DOT_OUTLINE", src)
        self.assertIn("WHITE_DOT_OUTLINE", read("components/Globe.tsx"))
        self.assertIn("WHITE_DOT_OUTLINE", read("components/HeroGlobe.tsx"))
        panel = read("components/shell/ObjectsPanel.tsx")
        for label in ('"Payloads"', '"Rocket bodies"', '"Debris"'):
            self.assertIn(label, panel)                                        # legend rows carry words
        self.assertIn("Dot colour on the globe = object type", panel)
        self.assertIn("white dot = active payload", read("pages/Home.tsx"))


class Fonts(unittest.TestCase):
    def test_inter_is_self_hosted_and_no_external_font_host(self):
        for path in list(SRC.rglob("*")) + [FRONT / "index.html"]:
            if path.is_file() and path.suffix in (".ts", ".tsx", ".css", ".html"):
                text = path.read_text(encoding="utf-8")
                for host in ("fonts.googleapis.com", "fonts.gstatic.com", "use.typekit", "fonts.bunny", "rsms.me"):
                    self.assertNotIn(host, text, f"{path.name} references {host}")
        css = read("fonts.css")
        self.assertIn('@import "@fontsource-variable/inter/wght.css";', css)
        self.assertTrue(read("index.css").startswith('@import "./fonts.css";'))
        self.assertIn('"@fontsource-variable/inter"', (FRONT / "package.json").read_text(encoding="utf-8"))

    def test_stack_and_no_san_francisco_files(self):
        self.assertIn(f"--font-ui: {STACK};", read("fonts.css"))
        self.assertIn("--font-sf: var(--font-ui);", read("index.css"))
        for path in list((FRONT / "public").rglob("*")) + list(SRC.rglob("*")):
            if path.suffix.lower() in (".woff", ".woff2", ".otf", ".ttf"):
                self.assertNotRegex(path.name.lower(), r"sf|san.?francisco", path.name)

    def test_tabular_numbers(self):
        self.assertIn("font-variant-numeric: tabular-nums", read("fonts.css"))
        self.assertGreaterEqual(read("components/shell/TimeScrubber.tsx").count("tabular-nums"), 3)
        self.assertIn("tabular-nums", read("components/StatusFooter.tsx"))

    def test_built_bundle_carries_inter_from_our_origin(self):
        dist = FRONT / "dist"
        if not dist.exists():
            self.skipTest("no frontend/dist (run npm run build)")
        assets = list((dist / "assets").glob("*"))
        self.assertTrue([p for p in assets if p.name.startswith("inter-latin-wght-normal") and p.suffix == ".woff2"])
        for p in assets:
            if p.suffix in (".css", ".js"):
                text = p.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn("fonts.googleapis.com", text, p.name)
                self.assertNotIn("fonts.gstatic.com", text, p.name)


class BlackAndGlass(unittest.TestCase):
    def test_pure_black_backgrounds(self):
        self.assertIn('VOID_COLOR = "#000000"', read("lib/constants.ts"))
        self.assertIn("--bg-void: #000000;", read("tokens.css"))
        self.assertRegex(read("pages/landing.css"), r"\.lp-root \{[^}]*background: #000000;")
        self.assertIn('style={{ background: "#000000" }}', read("pages/Dashboard.tsx"))
        self.assertIn('ctx.fillStyle = "#000000";', read("components/plan/SweepStrip.tsx"))

    def test_glass_panels_hairline_and_light_blur(self):
        self.assertIn('"glass-surface ', read("components/shell/glass.ts"))
        css = read("index.css")
        block = re.search(r"\.glass-surface \{(.*?)\}", css, re.S).group(1)
        self.assertIn("rgba(0, 0, 0,", block)
        self.assertIn("blur(10px)", block)
        self.assertIn("1px solid rgba(255, 255, 255, 0.10)", block)
        self.assertIn("border-width: 0.5px", css)


if __name__ == "__main__":
    unittest.main()
