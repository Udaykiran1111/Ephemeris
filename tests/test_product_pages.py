"""Item 8: scope, terms and privacy pages exist, say what they must, and are linked from the landing page and
the app footer. Static."""
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "frontend" / "src"


def read(rel):
    return (SRC / rel).read_text(encoding="utf-8")


class Pages(unittest.TestCase):
    def test_routes(self):
        app = read("App.tsx")
        for path, comp in (("/scope", "Scope"), ("/terms", "Terms"), ("/privacy", "Privacy")):
            self.assertIn(f'<Route path="{path}" element={{<{comp} />}} />', app)

    def test_scope_says_what_it_must(self):
        s = read("pages/Scope.tsx")
        for phrase in ("planning pre-check", "TLE-based", "Not operational", "No collision probability",
                       "Not for safety-of-life use", "CANNOT_SCREEN", "stale", "14 days", "18 SDS", "space-track.org"):
            self.assertIn(phrase, s, phrase)

    def test_terms_and_privacy(self):
        t = read("pages/Terms.tsx")
        self.assertIn("without warranty of any kind", t)
        self.assertIn("no public sign-up", t.replace("There is no", "no"))
        p = read("pages/Privacy.tsx")
        for phrase in ("audit log", "full question text", "does not hold passwords or IP addresses", "Gemini",
                       "7 daily and 4 weekly", "bcrypt"):
            self.assertIn(phrase, p, phrase)

    def test_linked_from_landing_and_footer(self):
        home, footer = read("pages/Home.tsx"), read("components/StatusFooter.tsx")
        for path in ("/scope", "/terms", "/privacy"):
            self.assertIn(f'to="{path}"', home)
            self.assertIn(f'to="{path}"', footer)


if __name__ == "__main__":
    unittest.main()
