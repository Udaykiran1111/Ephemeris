"""S5 brand: the owner's logo (devloper/logo.png, exported to public/brand) is the only logo in the UI."""
import re
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "frontend"
BRAND = FE / "public/brand"


class Brand(unittest.TestCase):
    def test_top_bars_use_brandmark_only(self):
        for page in ("Home", "Dashboard", "Login", "StubPage", "Developer"):
            src = (FE / f"src/pages/{page}.tsx").read_text(encoding="utf-8")
            self.assertIn("<BrandMark", src, page)
            self.assertNotRegex(src, r"logo[12]|name[123]\.png|withWordmark", page)

    def test_brandmark_is_the_logo_image_alone(self):
        src = (FE / "src/components/BrandMark.tsx").read_text(encoding="utf-8")
        self.assertIn('alt="Ephemeris"', src)
        self.assertIn("ephemeris-logo@2x.png 2x", src)
        self.assertNotIn("<svg", src)
        self.assertNotRegex(re.sub(r"/\*.*?\*/", "", src, flags=re.S), r">\s*Ephemeris\s*<")   # no separate text

    def test_assets_are_small_transparent_and_sized(self):
        for name, h in (("ephemeris-logo.png", 32), ("ephemeris-logo@2x.png", 64)):
            with Image.open(BRAND / name) as im:
                self.assertEqual(im.height, h)
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getpixel((0, 0))[3], 0)            # transparent background
            self.assertLess((BRAND / name).stat().st_size, 30_000)
        self.assertEqual(sorted(p.name for p in BRAND.iterdir()),
                         ["ephemeris-logo.png", "ephemeris-logo@2x.png", "favicon-192.png", "favicon-32.png"])

    def test_favicon_from_the_logo(self):
        html = (FE / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/brand/favicon-32.png"', html)
        self.assertIn('rel="apple-touch-icon" href="/brand/favicon-192.png"', html)
        self.assertNotRegex(html, r"logo1\.jpg|favicon\.svg")

    def test_no_font_bundled(self):
        fonts = [p for p in (FE / "public").rglob("*") if re.search(r"\.(woff2?|ttf|otf)$", p.name, re.I)]
        self.assertEqual(fonts, [])


if __name__ == "__main__":
    unittest.main()
