"""S5.5 brand: one SVG mark + Inter wordmark everywhere; SVG favicon; no unlicensed font bundled."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "frontend"


class Brand(unittest.TestCase):
    def test_top_bars_use_brandmark(self):
        for page in ("Home", "Dashboard", "Login", "StubPage", "Developer"):
            src = (FE / f"src/pages/{page}.tsx").read_text(encoding="utf-8")
            self.assertIn("<BrandMark", src, page)
            self.assertNotRegex(src, r"logo2-mark\.png|name[123]\.png", page)

    def test_mark_is_inline_svg_with_inter(self):
        src = (FE / "src/components/BrandMark.tsx").read_text(encoding="utf-8")
        self.assertIn("<svg", src)
        self.assertNotIn("<img", src)
        self.assertIn("Inter", src)

    def test_favicon_and_assets(self):
        html = (FE / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'rel="icon" type="image/svg\+xml" href="/brand/favicon\.svg"')
        for f in ("ephemeris-mark.svg", "ephemeris-logo.svg", "favicon.svg"):
            svg = (FE / "public/brand" / f).read_text(encoding="utf-8")
            self.assertTrue(svg.lstrip().startswith("<svg"), f)
            self.assertNotRegex(svg, r"<script|href=\"http|xlink:href=\"http", f)

    def test_no_owner_font_bundled(self):
        fonts = [p for p in (FE / "public").rglob("*") if re.search(r"\.(woff2?|ttf|otf)$", p.name, re.I)]
        self.assertEqual(fonts, [])


if __name__ == "__main__":
    unittest.main()
