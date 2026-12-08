"""/developer (S5 phase 2): exact content, own-origin photo under 150 KB, e-mail never one plain string,
no tracking or third-party scripts, linked from the landing page and its footer."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
CONTENT = (FE / "src/content/developer.ts").read_text(encoding="utf-8")
PAGE = (FE / "src/pages/Developer.tsx").read_text(encoding="utf-8")
EMAIL = "vattikutiudaykiran11" + "@" + "gmail.com"
BIO = ("I'm a student developer and the builder of Ephemeris, a planning pre-check that screens launch trajectories "
       "against the public satellite catalogue and says plainly what it cannot see. I care about honest tools: clear "
       "limits, labelled data, and no invented certainty.")


class Content(unittest.TestCase):
    def test_exact_text_and_links(self):
        flat = re.sub(r'"\s*\+\s*"', "", CONTENT)
        self.assertIn(f'"{BIO}"', flat)
        for s in ('name: "Uday Kiran"', 'tagline: "Builder of Ephemeris"', "https://uday-kiran-tau.vercel.app/",
                  "https://github.com/Udaykiran1111", "https://www.linkedin.com/in/uday-kiran-vattikuti/",
                  "Independent project, not affiliated with any space agency or operator. Not for safety-of-life use."):
            self.assertIn(s, flat)

    def test_email_is_assembled_in_the_browser_only(self):
        for src in (CONTENT, PAGE, (FE / "index.html").read_text(encoding="utf-8")):
            self.assertNotIn("vattikutiudaykiran11", src)
            self.assertNotIn(EMAIL, src)
        dist = FE / "dist"
        if dist.exists():
            for f in dist.rglob("*"):
                if f.suffix in (".js", ".html", ".css"):
                    self.assertNotIn("vattikutiudaykiran11", f.read_text(encoding="utf-8", errors="ignore"), f.name)
        self.assertIn("useEffect", PAGE)
        self.assertIn("mailto:", PAGE)
        self.assertIn("navigator.clipboard.writeText", PAGE)

    def test_photo_on_own_origin_and_small(self):
        photo = FE / "public/developer/uday-kiran.webp"
        self.assertTrue(photo.exists())
        self.assertLess(photo.stat().st_size, 150 * 1024)
        self.assertIn('src: "/developer/uday-kiran.webp"', CONTENT)
        self.assertRegex(CONTENT, r'alt: "Uday Kiran, [^"]{20,}"')

    def test_no_tracking_forms_or_third_party_scripts(self):
        for bad in ("<form", "<script", "<iframe", "gtag", "analytics", "fetch(", "XMLHttpRequest"):
            self.assertNotIn(bad, PAGE)
        self.assertEqual(PAGE.count('rel="noopener noreferrer"'), 1)          # the one link-button template

    def test_linked_from_landing_and_footer(self):
        home = (FE / "src/pages/Home.tsx").read_text(encoding="utf-8")
        self.assertGreaterEqual(home.count('to="/developer"'), 3)            # footer links, footer line, access block
        self.assertIn('path="/developer"', (FE / "src/App.tsx").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
