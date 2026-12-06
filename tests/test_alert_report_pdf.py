"""Alerts PDF (Step 8a): content order, caps, banner, appendix, footer. Offline, fixture data."""
import unittest
from datetime import datetime, timedelta, timezone

import pymupdf

from backend.alert_report import TABLE_CAP, nice_step, per_day, render, value_text

NOW = datetime(2026, 11, 24, 8, 0, tzinfo=timezone.utc)


def alert(i, rule="orbit_decay_anomaly", severity="high", days_ago=1, **kw):
    a = {"id": 1000 + i, "rule": rule, "trigger_value": 12.5, "detail": {"curr_perigee_km": 180.0},
         "status": "open", "created_at": NOW - timedelta(days=days_ago), "severity": severity,
         "severity_reason": "perigee 180.0 km < 200 km", "acknowledged_by": None, "closed_by": None,
         "close_reason": None, "entity_name": f"OBJ-{i}", "norad_id": 40000 + i,
         "related_name": None, "related_norad_id": None}
    a.update(kw)
    return a


def data(alerts, experimental=(), state="OK", reasons=()):
    return {
        "alerts": list(alerts),
        "experimental": list(experimental),
        "suppressed": {"same_assembly:registry:ISS": 103, "synthetic_test_data": 6,
                       "superseded_by_ingestion_status": 500},
        "ingestion": {"state": state, "reasons": list(reasons),
                      "last_success_at": NOW - timedelta(hours=2) if state != "STALE" else None},
        "catalog": {"as_of": NOW, "tiers": {"in_orbit": {"total": 35591, "with_current_elements": 18969}}},
    }


def text_of(pdf: bytes) -> list[str]:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    return [p.get_text() for p in doc]


class Helpers(unittest.TestCase):
    def test_bucketing_and_steps(self):
        labels, crit, high, bucket = per_day([alert(1, days_ago=0), alert(2, severity="critical", days_ago=0)], 336, NOW)
        self.assertEqual((len(labels), bucket, crit[-1], high[-1]), (14, 1, 1, 1))
        labels, _, _, bucket = per_day([], 2160, NOW)
        self.assertEqual(bucket, 7)
        self.assertLessEqual(len(labels), 14)
        self.assertEqual(nice_step(6), 1)
        self.assertEqual(nice_step(40), 10)

    def test_value_units(self):
        self.assertEqual(value_text(alert(1, rule="conjunction_risk", trigger_value=0.924)), "0.924 km miss")
        self.assertIn("km/day; perigee 180 km", value_text(alert(1)))
        self.assertEqual(value_text(alert(1, rule="maneuver_detected", trigger_value=0.2)), "0.200 deg/day")


class Layout(unittest.TestCase):
    def test_summary_and_charts_first_then_capped_tables(self):
        rows = [alert(i, days_ago=i % 10) for i in range(TABLE_CAP + 7)]
        rows.append(alert(99, rule="conjunction_risk", severity="critical", trigger_value=0.5,
                          detail={"max_element_age_days": 0.7}, related_name="OTHER", related_norad_id=55555))
        pages = text_of(render(data(rows), 336, NOW))
        p1 = pages[0]
        for s in ("Ingestion current (OK)", "Critical alerts", "High alerts",
                  "Critical and High alerts per day (UTC)", "Alerts in view by rule"):
            self.assertIn(s, p1)
        # Summary and charts come first; tables follow on the same page (no forced break leaving it half empty).
        self.assertLess(p1.index("Alerts in view by rule"), p1.index("alert(s)"))
        body = "\n".join(pages)
        self.assertIn(f"showing {TABLE_CAP}", body)
        self.assertIn("+7 more orbit decay alerts not listed", body)
        self.assertIn("TLE-based screening, not operational", body)
        self.assertIn("0.7 d", body)                                 # data age for conjunctions

    def test_legend_lists_only_present_series(self):
        p1 = text_of(render(data([alert(i) for i in range(5)]), 336, NOW))[0]   # High only
        self.assertIn("Critical: none in this window", p1)
        rows = [alert(1), alert(2, rule="conjunction_risk", severity="critical", trigger_value=0.5)]
        p1 = text_of(render(data(rows), 336, NOW))[0]
        self.assertNotIn("none in this window", p1)

    def test_column_totals_sit_below_the_legend_row(self):
        page = pymupdf.open(stream=render(data([alert(i, days_ago=0) for i in range(6)]), 336, NOW), filetype="pdf")[0]
        title = page.search_for("alerts per day (UTC)")[0]
        legend = [r for r in page.search_for("High") if title.y1 < r.y0 < title.y1 + 30]
        self.assertTrue(legend, "legend row missing")
        totals = [r for r in page.search_for("6") if r.y0 > title.y1 and abs(r.height - legend[0].height) < 1]
        self.assertTrue(totals, "column total label missing")
        self.assertGreater(min(r.y0 for r in totals), max(r.y1 for r in legend))   # not clipped into the title area

    def test_banner_shows_stale_with_reasons(self):
        p1 = text_of(render(data([alert(1)], state="STALE",
                                 reasons=["No successful ingestion recorded for required group 'active'."]), 336, NOW))[0]
        self.assertIn("Ingestion stale (STALE)", p1)
        self.assertIn("no successful ingestion recorded", p1)
        self.assertIn("required group 'active'", p1)

    def test_empty_window_has_no_empty_charts(self):
        p1 = text_of(render(data([]), 336, NOW))[0]
        self.assertIn("No Critical or High alerts in this window", p1)
        self.assertNotIn("alerts per day", p1)

    def test_experimental_appendix_and_footer_on_every_page(self):
        exp = [alert(i, rule="maneuver_detected", severity="medium", trigger_value=0.15) for i in range(20)]
        pages = text_of(render(data([alert(1)], experimental=exp), 336, NOW))
        joined = "\n".join(pages)
        self.assertIn("Appendix — Experimental maneuver alerts (20 in window)", joined)
        self.assertIn("not a confirmed maneuver", " ".join(joined.split()))           # wording, any line wrap
        self.assertIn("TLE-based screening, not operational. Experimental:", " ".join(joined.split()))
        self.assertIn("+5 more not listed (GET /alerts?rule=maneuver_detected&min_severity=medium)", joined)
        for page in pages:
            self.assertIn("Methods & limitations: severity model severity-v3", page)
            self.assertIn("synthetic test data 6", page)
            self.assertIn("no probability of collision", page)

    def test_no_safety_language(self):
        joined = "\n".join(text_of(render(data([alert(1)]), 336, NOW))).lower()
        for word in ("safe", "cleared", "notional", "demonstration"):
            self.assertNotIn(word, joined)


if __name__ == "__main__":
    unittest.main()
