"""Landing page (Step 12): image credits, texture and bundle budgets, gentle polling, gzip, APOD licensing.
Offline; bundle sizes are checked only when frontend/dist exists (after `npm run build`)."""
import asyncio
import gzip
import os
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi import Response

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
PUBLIC = FRONT / "public"
SRC = FRONT / "src"
CREDITS = (ROOT / "docs" / "image_credits.md").read_text(encoding="utf-8")
KB = 1024


def src(rel):
    return (SRC / rel).read_text(encoding="utf-8")


class ImageCredits(unittest.TestCase):
    def test_every_public_file_is_credited(self):
        files = [p for p in PUBLIC.rglob("*") if p.is_file()]
        self.assertTrue(files)
        missing = [p.name for p in files if p.name not in CREDITS]
        self.assertEqual(missing, [], f"add these to docs/image_credits.md: {missing}")

    def test_no_hotlinked_photo_services(self):
        for path in SRC.rglob("*"):
            if path.suffix in (".ts", ".tsx", ".css"):
                text = path.read_text(encoding="utf-8")
                for banned in ("unsplash.com", "pexels.com", "shutterstock", "gettyimages", "spacex.com"):
                    self.assertNotIn(banned, text, f"{path.name} references {banned}")

    def test_landing_uses_only_nasa_textures_and_licensed_apod(self):
        home = src("pages/Home.tsx")
        self.assertNotRegex(home, r'src="https?://')             # no hard-coded remote images
        self.assertIn("apod.public_domain", home)                 # APOD image only when public domain
        self.assertNotIn("image_url", home)                       # news thumbnails are not shown

    def test_unused_widget_with_unknown_image_stays_unused(self):
        users = [p.name for p in SRC.rglob("*.tsx")
                 if p.name != "IssOrbitWidget.tsx" and "IssOrbitWidget" in p.read_text(encoding="utf-8")]
        self.assertEqual(users, [])


class TextureBudget(unittest.TestCase):
    BUDGET = {1024: 150 * KB, 4096: 1600 * KB, 8192: 4800 * KB}     # per day+night pair

    def test_pairs_exist_with_dimensions_and_sizes(self):
        from PIL import Image
        for size, budget in self.BUDGET.items():
            pair = [PUBLIC / "textures" / f"earth_{k}_{size}.jpg" for k in ("day", "night")]
            total = 0
            for p in pair:
                self.assertTrue(p.exists(), p)
                with Image.open(p) as im:
                    self.assertEqual(im.size, (size, size // 2), p.name)
                total += p.stat().st_size
            self.assertLessEqual(total, budget, f"{size} pair is {total} bytes")


class PollingAndMotion(unittest.TestCase):
    def test_hero_polls_every_30_s_only_while_visible(self):
        hero = src("components/HeroGlobe.tsx")
        self.assertRegex(hero, r"export const POLL_MS = 30_000;")
        self.assertIn("IntersectionObserver", hero)
        self.assertIn("document.hidden", hero)
        self.assertIn("if (inFlight", hero)                       # never two requests at once
        self.assertIn('fetchCompactPositions("active", limit)', hero)   # compact, warmed server cache key
        self.assertNotIn("fetchBulkPositions", hero)

    def test_reduced_motion_and_texture_tiers(self):
        hero = src("components/HeroGlobe.tsx")
        self.assertIn("(prefers-reduced-motion: reduce)", hero)
        self.assertRegex(hero, r"if \(!reduced\) \{ theta \+=")   # rotation only without reduced motion
        self.assertIn("loadPair(1024).then(() => loadPair(pickTextureTier()))", hero)   # progressive
        self.assertIn("saveData", hero)
        self.assertIn("prefers-reduced-motion: reduce", (SRC / "pages" / "landing.css").read_text(encoding="utf-8"))

    def test_stats_refresh_is_gentle(self):
        home = src("pages/Home.tsx")
        m = re.search(r"STATS_REFRESH_MS = (\d+) \* 60_000", home)
        self.assertTrue(m and int(m.group(1)) >= 5)

    def test_hero_cache_keys_are_warmed(self):
        from backend.routers.entities import WARM_KEYS
        self.assertIn(("active", 20000), WARM_KEYS)
        self.assertIn(("active", 5000), WARM_KEYS)


class BundleBudget(unittest.TestCase):
    def setUp(self):
        self.dist = FRONT / "dist"
        if not (self.dist / "index.html").exists():
            self.skipTest("frontend/dist not built")

    def test_entry_chunk_and_css_within_budget(self):
        html = (self.dist / "index.html").read_text(encoding="utf-8")
        entry = re.search(r'src="/assets/([^"]+\.js)"', html).group(1)
        js = (self.dist / "assets" / entry).read_bytes()
        self.assertLessEqual(len(gzip.compress(js, 9)), 200 * KB, "landing entry JS over 200 KB gzip")
        for css in (self.dist / "assets").glob("*.css"):
            self.assertLessEqual(len(gzip.compress(css.read_bytes(), 9)), 16 * KB, css.name)

    def test_workspace_is_a_separate_chunk(self):
        self.assertTrue(list((self.dist / "assets").glob("Dashboard-*.js")))


class Gzip(unittest.TestCase):
    def test_positions_json_is_compressed_on_the_wire(self):
        os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)
        from fastapi.testclient import TestClient
        import backend.routers.entities as ent
        from backend.main import app
        body = (b'{"entity_id": 1, "eci_x_km": 1234.5678, "name": "OBJECT"},' * 4000)
        fake = mock.AsyncMock(return_value=Response(content=b"[" + body[:-1] + b"]", media_type="application/json"))
        with mock.patch.object(ent, "_bulk_positions_impl", fake), mock.patch("backend.audit.log_action", mock.AsyncMock()):
            r = TestClient(app).get("/entities/positions/bulk?filter=active&limit=20000",
                                    headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("content-encoding"), "gzip")


class CompactPositions(unittest.TestCase):
    def rows(self, n):
        import json
        return json.dumps([{"entity_id": i, "norad_id": 40000 + i, "name": f"OBJECT {i}", "object_type": t,
                            "latitude": 1.234567, "longitude": 2.345678, "altitude_km": 550.123456,
                            "eci_x_km": 6928.123456 + i, "eci_y_km": -1234.987654, "eci_z_km": 345.5,
                            "computed_at": "2026-11-25T00:00:00+00:00", "description": None}
                           for i, t in zip(range(n), ["payload", "rocket_body", "debris", "unknown"] * n)]).encode()

    def test_shape_and_rounding(self):
        import json
        from backend.routers.entities import compact_positions
        out = json.loads(compact_positions(self.rows(4)))
        self.assertEqual(out["count"], 4)
        self.assertEqual(out["types"], "prdu")
        self.assertEqual(out["xyz"][:3], [6928, -1235, 346])
        self.assertEqual(len(out["xyz"]), 12)

    def test_budget_for_a_full_catalogue_view(self):
        from backend.routers.entities import compact_positions
        full = self.rows(17000)
        compact = compact_positions(full)
        self.assertLessEqual(len(gzip.compress(compact, 6)), 250 * KB)
        self.assertLess(len(compact) * 6, len(full))                # several times smaller than the bulk JSON

    def test_compact_reuses_the_shared_bulk_computation(self):
        import backend.routers.entities as ent
        calls = []

        async def fake_get(**kw):
            calls.append(kw)
            return Response(content=self.rows(3), media_type="application/json")
        ent._COMPACT_CACHE.clear()
        with mock.patch.object(ent, "get_bulk_positions", side_effect=fake_get):
            r = asyncio.run(ent.get_compact_positions(filter="active", limit=20000))
        self.assertEqual((calls[0]["filter"], calls[0]["limit"], calls[0]["at"]), ("active", 20000, None))
        self.assertIn(b'"types":"prd"', r.body)


class ApodLicensing(unittest.TestCase):
    def test_public_domain_flag_follows_copyright_field(self):
        import backend.routers.public as public
        from backend import upstream_cache
        upstream_cache.clear()
        u = "https://apod.nasa.gov/apod/image/2611/galaxy.jpg"
        cases = ({"title": "A", "url": u, "media_type": "image", "date": "2026-11-25", "explanation": "e"},
                 {"title": "B", "url": u, "media_type": "image", "date": "2026-11-25", "explanation": "e",
                  "copyright": "\nJane Doe\n"})
        out = []
        for payload in cases:
            upstream_cache.clear()                                 # 15-min server cache (S-06)
            with mock.patch.object(public, "_get_json", mock.AsyncMock(return_value=payload)):
                out.append(asyncio.run(public.astronomy_picture_of_the_day(Response())))
        self.assertEqual((out[0]["public_domain"], out[0]["copyright"]), (True, None))
        self.assertEqual((out[1]["public_domain"], out[1]["copyright"]), (False, "Jane Doe"))

    def test_non_apod_image_such_as_the_nasa_logo_is_rejected(self):
        import backend.routers.public as public
        from backend import upstream_cache
        upstream_cache.clear()
        logo = {"title": "NASA Science", "media_type": "image", "date": "2026-11-24", "explanation": "e",
                "url": "https://science.nasa.gov/wp-content/themes/nasa-child/assets/images/nasa-logo@2x.png"}
        with mock.patch.object(public, "_get_json", mock.AsyncMock(return_value=logo)):
            out = asyncio.run(public.astronomy_picture_of_the_day(Response()))
        self.assertFalse(out["available"])
        self.assertIsNone(upstream_cache._entries["apod"]["fetched_at"])   # never remembered as a good picture


if __name__ == "__main__":
    unittest.main()
