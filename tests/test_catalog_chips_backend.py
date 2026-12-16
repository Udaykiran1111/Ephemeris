"""Backend behind the Global-tab chips (2026-12-06): the constellations tier in /catalog/counts, the element-set
epoch per position (bulk) and per-object freshness letters (compact) within the perf budget, and the inspector's
real element-set source. Offline."""
import gzip
import inspect
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend import catalog_stats as cs
from backend.routers import entities as ent

ROOT = Path(__file__).resolve().parent.parent
FRONT = ROOT / "frontend" / "src"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
KB = 1024


def row(otype, in_orbit, active, constellation, freshness, n):
    return {"object_type": otype, "in_orbit": in_orbit, "active": active, "constellation": constellation,
            "freshness": freshness, "n": n, "as_of": NOW}


class Constellations(unittest.TestCase):
    ROWS = [row("payload", True, True, "STARLINK", "current", 90), row("payload", True, False, "STARLINK", "stale", 4),
            row("payload", True, True, "IRIDIUM", "current", 6), row("payload", True, True, None, "current", 50),
            row("debris", True, False, None, "stale", 30), row("payload", False, False, None, "none", 10)]

    def test_tier_counts_and_breakdown(self):
        t = cs.aggregate(self.ROWS)
        c = t["constellations"]
        self.assertEqual(c["total"], 100)
        self.assertEqual(c["with_current_elements"], 96)
        self.assertEqual(c["with_stale_elements"], 4)
        self.assertEqual(c["by_type"]["payload"], 100)
        self.assertEqual(c["by_constellation"]["STARLINK"], 94)
        self.assertEqual(c["by_constellation"]["IRIDIUM"], 6)
        self.assertEqual(sum(c["by_constellation"].values()), c["total"])
        self.assertLessEqual(c["total"], t["in_orbit"]["total"])

    def test_sql_restricts_to_in_orbit_payloads(self):
        self.assertIn("WHEN e.object_type = 'payload' AND e.decay_date IS NULL", cs.COUNTS_SQL)
        self.assertIn("substring(upper(e.name) from $3) END AS constellation", cs.COUNTS_SQL)

    def test_prefixes_cover_radius_v3_station_keeping_constellations(self):
        pattern = json.loads((ROOT / "backend/plan/data/radius_v3.json").read_text(encoding="utf-8"))[
            "unbounded"]["station_keeping_name_pattern"]
        names = re.match(r"\^\((.*)\)$", pattern).group(1).split("|")
        constellations = [n for n in names if not n.endswith("\\(")]            # drop crewed stations ISS (, CSS (
        self.assertEqual(set(constellations) - set(cs.CONSTELLATION_PREFIXES), set())
        self.assertIn("IRIDIUM", cs.CONSTELLATION_PREFIXES)

    def test_pattern_matches_names_at_the_start(self):
        rx = re.compile(cs.CONSTELLATION_PATTERN)
        for yes in ("STARLINK-1007", "ONEWEB-0012", "KUIPER-00502", "QIANFAN-12", "HULIANWANG DIGUI-01", "IRIDIUM 180"):
            self.assertTrue(rx.match(yes), yes)
        for no in ("ISS (ZARYA)", "COSMOS 2251", "XSTARLINK"):
            self.assertFalse(rx.match(no), no)

    def test_definition_is_published(self):
        d = cs.DEFINITIONS["constellations"]
        for p in cs.CONSTELLATION_PREFIXES:
            self.assertIn(p, d)
        self.assertIn("Name-based", d)
        self.assertIn('"constellation_prefixes": list(CONSTELLATION_PREFIXES)', inspect.getsource(cs.get_catalog_counts))

    def test_bulk_group_filter_uses_the_same_definition(self):
        src = inspect.getsource(ent._bulk_positions_impl)
        self.assertIn('if group == "constellations"', src)
        self.assertIn("upper(e.name) ~ '{CONSTELLATION_PATTERN}'", src)
        self.assertIn("e.object_type = 'payload'", src)
        self.assertIn("cache_key = (scope, filter, object_type, group, limit, q_clean)", src)
        self.assertIn('pattern="^constellations$"', inspect.getsource(ent.get_bulk_positions))


class EpochPerPosition(unittest.TestCase):
    def test_both_bulk_queries_select_the_epoch(self):
        src = inspect.getsource(ent._bulk_positions_impl)
        self.assertEqual(src.count("t.epoch AS element_epoch"), 2)

    def test_propagation_emits_element_epoch(self):
        from backend.propagation import _epoch_text
        self.assertEqual(_epoch_text(datetime(2026, 12, 5, 17, 30, 4, 999, tzinfo=timezone.utc)), "2026-12-05T17:30:04Z")
        self.assertIsNone(_epoch_text(None))

    def test_freshness_letter_uses_counts_threshold(self):
        f = ent.freshness_letter
        self.assertEqual(f((NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), NOW), "f")
        self.assertEqual(f((NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), NOW), "f")     # <= 3 d
        self.assertEqual(f((NOW - timedelta(days=3, seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), NOW), "s")
        self.assertEqual(f(None, NOW), "s")
        self.assertEqual(f("garbage", NOW), "s")

    def rows(self, n):
        types = ["payload", "rocket_body", "debris", "unknown"]
        return json.dumps([{"entity_id": i, "norad_id": 40000 + i, "name": f"OBJECT {i}", "object_type": types[i % 4],
                            "latitude": 1.234567, "longitude": 2.345678, "altitude_km": 550.123456,
                            "eci_x_km": 6928.123456 + i, "eci_y_km": -1234.987654, "eci_z_km": 345.5,
                            "computed_at": "2026-12-06T12:00:00+00:00", "description": None,
                            "element_epoch": (NOW - timedelta(hours=7 * (i % 20))).strftime("%Y-%m-%dT%H:%M:%SZ")}
                           for i in range(n)]).encode()

    def test_compact_carries_one_letter_per_object_within_budget(self):
        out = json.loads(ent.compact_positions(self.rows(20000), NOW))
        self.assertEqual(len(out["fresh"]), out["count"])
        self.assertEqual(set(out["fresh"]), {"f", "s"})
        self.assertIn("3 d", out["fresh_rule"])
        size = len(gzip.compress(ent.compact_positions(self.rows(20000), NOW), 6))
        self.assertLessEqual(size, 250 * KB, f"compact gzip {size} bytes")       # docs/internal/perf_budget.md


class ElementSourceLabel(unittest.TestCase):
    FETCHED = datetime(2026, 12, 5, 7, 37, 47, tzinfo=timezone.utc)

    def test_pipeline_row_names_feed_and_ledger_run(self):
        s = ent.element_source({"id": 1438292, "source": "celestrak", "element_format": "OMM", "fetched_at": self.FETCHED},
                               {"id": 492, "feed_group": "active"})
        self.assertEqual(s["label"], "CelesTrak OMM, group active, fetched 2026-12-05 07:37 UTC (ingestion ledger row 492)")
        self.assertEqual(s["tle_history_id"], 1438292)
        s = ent.element_source({"id": 1, "source": "celestrak", "element_format": "OMM", "fetched_at": self.FETCHED},
                               {"id": 535, "feed_group": "intdes:1999-025"})
        self.assertIn("launch 1999-025 feed", s["label"])
        s = ent.element_source({"id": 2, "source": "spacetrack", "element_format": "OMM", "fetched_at": self.FETCHED},
                               {"id": 85, "feed_group": "spacetrack:25544"})
        self.assertTrue(s["label"].startswith("Space-Track OMM"))

    def test_legacy_row_says_so(self):
        s = ent.element_source({"id": 7, "source": "celestrak", "element_format": None, "fetched_at": self.FETCHED}, None)
        self.assertEqual(s["label"], "CelesTrak TLE, fetched 2026-12-05 07:37 UTC by the legacy loader (before the ingestion ledger)")
        self.assertIsNone(s["ingestion_run_row_id"])

    def test_orbit_details_reads_the_stored_row(self):
        src = inspect.getsource(ent.get_orbit_details)
        self.assertIn("source, fetched_at", src)
        self.assertIn("LEDGER_RUN_SQL", src)
        self.assertIn('"provenance_data_source": used_source["label"]', src)
        self.assertNotIn("CelesTrak (element sets and SATCAT, from the Ephemeris database)", src)


class FrontendWiring(unittest.TestCase):
    def read(self, rel):
        return (FRONT / rel).read_text(encoding="utf-8")

    def test_freshness_chips_filter_the_globe(self):
        g = self.read("lib/globalFilters.ts")
        self.assertIn("export function applyFreshness", g)
        self.assertIn("p.element_epoch", g)
        d = self.read("pages/Dashboard.tsx")
        self.assertIn("applyFreshness(applyChip(", d)
        self.assertIn("catalogCounts?.current_element_max_age_days", d)
        p = self.read("components/shell/ObjectsPanel.tsx")
        self.assertEqual(p.count("aria-pressed={freshness ==="), 2)
        self.assertNotIn("Counts only, not a", p)

    def test_constellations_chip_requests_the_group(self):
        self.assertIn('if (group) params.set("group", group)', self.read("api.ts"))
        self.assertIn("chipGroup", self.read("pages/Dashboard.tsx"))

    def test_inspector_shows_the_real_source(self):
        self.assertIn("details.element_source?.label", self.read("components/shell/SidePanel.tsx"))


if __name__ == "__main__":
    unittest.main()
