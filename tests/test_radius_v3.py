"""radius-v3 (owner decision D5 = option A): R = max(75 km, 2 x q99 + 8 km) by class, regime and age bin,
from the versioned table backend/plan/data/radius_v3.json. Station-keeping constellations / crewed stations
and perigee < 400 km are unresolved; radii over 300 km are unresolved. Offline: no DB, no network."""
import asyncio
import json
import math
import random
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sgp4.api import WGS72, Satrec, jday
from sgp4.exporter import export_tle

from backend.plan import radius_model as rm
from backend.plan.models import ProvidedTrajectory
from backend.plan.provided_screen import screen_provided_trajectory
from tools.plan_v2 import build_radius_table as brt
from tools.plan_v2.tle_consistency import STATION_KEEPING

ROOT = Path(__file__).resolve().parent.parent
EPOCH = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
OK = {"state": "OK", "label": "Ingestion current", "reasons": [], "last_success_at": "2026-11-24T06:36:55Z"}
V3 = rm.radius_v3()
FORBIDDEN = re.compile(r"\b(safe|safely|cleared|go/no-go|no-go|window open|probability)\b", re.IGNORECASE)


def make_sat(norad, epoch=EPOCH, alt_km=500.0, raan=0.5, name=None, otype="debris"):
    jd, fr = jday(epoch.year, epoch.month, epoch.day, epoch.hour, epoch.minute, epoch.second)
    a = 6378.135 + alt_km
    n_rad_min = math.sqrt(398600.8 / a ** 3) * 60.0
    sat = Satrec()
    sat.sgp4init(WGS72, "i", norad, jd + fr - 2433281.5, 0.0, 0.0, 0.0, 0.0001, 0.0, 0.9006, 0.0, n_rad_min, raan)
    l1, l2 = export_tle(sat)
    return sat, {"entity_id": norad, "norad_id": norad, "name": name or f"SYNTH-{norad}", "object_type": otype,
                 "decay_date": None, "line1": l1, "line2": l2, "element_format": "TLE", "omm": None}


def trajectory_near(sat, offset_km, seconds=60, step=10):
    pts = []
    for t in range(0, seconds + 1, step):
        when = EPOCH + timedelta(seconds=t)
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second)
        _, r, v = sat.sgp4(jd, fr)
        scale = 1.0 + offset_km / math.sqrt(sum(c * c for c in r))          # radial (outward) offset
        pts.append({"t_sec": t, "pos_eci_km": [c * scale for c in r], "vel_eci_kms": list(v)})
    return ProvidedTrajectory.model_validate({
        "reference_frame": "TEME", "reference_epoch_utc": EPOCH.isoformat().replace("+00:00", "Z"),
        "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s",
        "points": pts})


def screen(traj, catalog, model=None, max_age=14.0):
    return asyncio.run(screen_provided_trajectory(traj, catalog, OK, name="t", radius_model=model, max_age_days=max_age))


# ─── Data file and model rules ───────────────────────────────────────────────

class DataFile(unittest.TestCase):
    def test_header(self):
        d = V3.data
        self.assertEqual(d["version"], "radius-v3")
        self.assertEqual(d["created_utc"], "2026-11-26")
        self.assertIn("consistency", d["method"].lower())
        self.assertIn("Consistency, not truth", d["method"])
        self.assertEqual(d["source"]["file"], "logs/planv2_b8_consistency.json")
        self.assertEqual(d["source"]["view"], "tle_history_shared")
        self.assertIn("read_only=on", d["source"]["transaction"])
        self.assertEqual(d["formula"]["floor_km"], 75.0)
        self.assertEqual(d["formula"]["k"], 2.0)
        self.assertEqual(d["formula"]["added_km"], 8.0)
        self.assertEqual(d["formula"]["cap_km"], 300.0)

    def test_pattern_shared_with_the_measurement(self):
        self.assertEqual(V3.data["unbounded"]["station_keeping_name_pattern"], STATION_KEEPING.pattern)

    def test_table_monotone_in_age(self):
        for cls, regs in V3.data["q99_km"].items():
            for reg, row in regs.items():
                q = [c["q99_km"] for c in row]
                self.assertEqual(q, sorted(q), (cls, reg))

    @unittest.skipUnless((ROOT / "logs" / "planv2_b8_consistency.json").exists(), "B8 run log not present (git-ignored)")
    def test_file_equals_build_from_the_b8_log(self):
        src = json.loads((ROOT / "logs" / "planv2_b8_consistency.json").read_text(encoding="utf-8"))
        self.assertEqual(brt.build(src), V3.data)

    def test_known_cells(self):
        def r(c, reg, age):
            return V3.radius_km(rm.ObjectInfo(c, reg, None), age)
        self.assertEqual(r(0, 1, 0.5), 75.0)                     # debris 400-800, 6 h-1 d: 2 x 3.648 + 8 < 75
        self.assertAlmostEqual(r(0, 1, 5.0), 2 * 88.741 + 8, places=6)   # debris 400-800, 3-7 d: 185.5 km
        self.assertEqual(r(1, 1, 2.0), 75.0)                     # payload 400-800, 1-3 d: 352 km > 300 -> listing floor
        self.assertTrue(V3.capped_vec(1, 1, np.array([2.0]))[0])
        self.assertFalse(V3.capped_vec(0, 1, np.array([5.0]))[0])


class ModelRules(unittest.TestCase):
    def test_never_below_75_and_vector_equals_scalar(self):
        rng = random.Random(3)
        for _ in range(3000):
            info = rm.ObjectInfo(rng.randint(0, 2), rng.randint(0, 3), rng.choice([None, None, "x"]))
            age = rng.uniform(-1.0, 20.0)
            s = V3.radius_km(info, age)
            v = V3.radius_vec(np.array([info.cls]), np.array([info.regime]), np.array([info.unbounded is not None]),
                              np.array([age]))[0]
            self.assertEqual(s, v)
            self.assertGreaterEqual(s, 75.0)
            self.assertLessEqual(s, 300.0)

    def test_classes(self):
        self.assertEqual(V3.info(make_sat(1, name="STARLINK-1234", otype="payload")[1]).unbounded,
                         "station-keeping constellation or crewed station")
        self.assertEqual(V3.info(make_sat(2, name="ISS (ZARYA)", otype="payload")[1]).cls, 2)
        self.assertIsNone(V3.info(make_sat(3, name="STARLINK DEB", otype="debris")[1]).unbounded)   # debris: no thrusters
        self.assertEqual(V3.info(make_sat(4, alt_km=300.0)[1]).unbounded, "perigee below 400 km")
        self.assertEqual(V3.info(make_sat(5, alt_km=900.0)[1]).regime, 2)
        self.assertEqual(V3.info(make_sat(6, otype="unknown")[1]).cls, 1)

    def test_v2_unchanged(self):
        for age in (0.0, 2.0, 8.6, 10.0, 14.0, 20.0):
            from backend.plan.conjunction import effective_screening_radius
            self.assertEqual(rm.RADIUS_V2.radius_km(rm.ObjectInfo(1, 1, None), age),
                             effective_screening_radius(age, 50.0, "provided")[0])


# ─── V1 screens under radius-v3 ───────────────────────────────────────────────

class V1Screens(unittest.TestCase):
    def test_station_keeping_object_is_unresolved_not_close_approach(self):
        sat, rec = make_sat(80001, name="STARLINK-80001", otype="payload")
        res = screen(trajectory_near(sat, 2.0), [rec])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        u = res["unresolved"][0]
        self.assertEqual(u["categories"], ["cannot_bound_position"])
        self.assertIn(rm.UNBOUNDED_LABEL, u["reason"].lower())
        self.assertIn("station-keeping constellation", u["reason"])
        self.assertNotIn("publishes nothing newer", u["reason"])
        self.assertIn(rm.UNBOUNDED_LABEL, res["unresolved_banner"])
        self.assertEqual(res["low_confidence_total"], 1)              # listed at the floor, never blocking
        self.assertEqual(res["radius_model_name"], "radius-v3")

    def test_close_approach_still_takes_precedence(self):
        sat, debris = make_sat(80002)
        _, starlink = make_sat(80003, name="STARLINK-80003", otype="payload", raan=2.0)
        res = screen(trajectory_near(sat, 2.0), [debris, starlink])
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        self.assertEqual(res["encounters"][0]["norad_id"], 80002)
        self.assertEqual(res["unresolved_total"], 1)

    def test_low_perigee_is_unresolved_with_the_cause(self):
        sat, rec = make_sat(80004, alt_km=350.0)
        res = screen(trajectory_near(sat, 2000.0), [rec])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertIn("perigee below 400 km", res["unresolved"][0]["reason"])

    def test_radius_over_300_km_is_unresolved(self):
        sat, rec = make_sat(80005, epoch=EPOCH - timedelta(days=2), otype="payload")   # 1-3 d payload: 352 km
        res = screen(trajectory_near(sat, 2000.0), [rec])
        self.assertEqual(res["outcome"], "CANNOT_SCREEN")
        self.assertEqual(res["unresolved"][0]["categories"], ["radius_over_300_km"])
        self.assertIn(rm.CAP_LABEL, res["unresolved"][0]["reason"].lower())
        self.assertIn(rm.CAP_LABEL, res["unresolved_banner"])

    def test_wider_radius_for_older_debris(self):
        sat, rec = make_sat(80006, epoch=EPOCH - timedelta(days=5))                    # 3-7 d debris: 185.5 km
        res = screen(trajectory_near(sat, 150.0), [rec])
        self.assertEqual(res["outcome"], "CLOSE_APPROACH")
        self.assertAlmostEqual(res["encounters"][0]["screening_radius_km"], 185.5, delta=0.1)
        old = screen(trajectory_near(sat, 150.0), [rec], model=rm.RADIUS_V2)           # v2: 87 km -> outside
        self.assertEqual(old["outcome"], "CLEAR")
        self.assertEqual(old["radius_model_name"], "radius-v2")

    def test_fresh_debris_keeps_75_km(self):
        sat, rec = make_sat(80007)
        self.assertEqual(screen(trajectory_near(sat, 74.0), [rec])["outcome"], "CLOSE_APPROACH")
        self.assertEqual(screen(trajectory_near(sat, 76.0), [rec])["outcome"], "CLEAR")

    def test_age_limit_parameter(self):
        sat, rec = make_sat(80008, epoch=EPOCH - timedelta(days=4))
        res = screen(trajectory_near(sat, 2000.0), [rec], max_age=3.0)
        self.assertEqual(res["unresolved"][0]["categories"], ["stale_over_14d"])
        self.assertIn("older than 3 days", res["unresolved_banner"])
        self.assertEqual(screen(trajectory_near(sat, 2000.0), [rec])["outcome"], "CLEAR")

    def test_wording(self):
        sat, a = make_sat(80009, name="STARLINK-80009", otype="payload")
        _, b = make_sat(80010, epoch=EPOCH - timedelta(days=2), otype="payload", raan=2.0)
        res = screen(trajectory_near(sat, 2.0), [a, b])
        texts = [res["statement"], res["unresolved_banner"], *(u["reason"] for u in res["unresolved"])]
        self.assertEqual([t for t in texts if FORBIDDEN.search(t)], [])


# ─── Engine under radius-v3: still equal to the V1 path ───────────────────────────────

class EngineV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests import test_plan_v2_screen as T
        from tests import test_plan_v2_sweep as S
        cls.T, cls.S = T, S
        near = T.near_object()
        starlink = dict(near, norad_id=93001, entity_id=93001, name="STARLINK-93001", object_type="payload")
        payload_old = dict(T.far_object(), norad_id=93002, entity_id=93002, object_type="payload")
        r, v = T.converted_state(800.0)
        payload_old.update({k: val for k, val in T.sat_record(93002, r, v, T.L - timedelta(days=2), 60.0).items()
                            if k in ("line1", "line2")})
        payload_old["object_type"] = "payload"
        cls.catalog = [near, T.far_object(), starlink, payload_old]

    def test_detail_equals_v1_path(self):
        S = self.S
        eng = S.engine(self.catalog)
        eng.run(0)
        for k in (0, 50, 99, 100, 110, 300, 600):
            with self.subTest(k=k):
                self.assertEqual(S.comparable(eng.detail(k)), S.comparable(S.reference(self.catalog, S.W0 + timedelta(seconds=k))))
        s = eng.summary()
        cats = {c for u in s["unresolved"] for c in u["categories"]}
        self.assertTrue({"cannot_bound_position", "radius_over_300_km"} <= cats)
        self.assertEqual(s["radius_model_name"], "radius-v3")
        self.assertIn(rm.UNBOUNDED_LABEL, s["unresolved_banner"])
        texts = list(S.strings(s))
        self.assertEqual([t for t in texts if FORBIDDEN.search(t)], [])

    def test_v2_model_still_available(self):
        eng = self.S.engine(self.catalog)
        eng2 = self.S.sw.SweepEngine(self.T.v2(), self.S.W0, self.S.W1, self.catalog, self.T.OK, radius_model=rm.RADIUS_V2)
        eng2.run(0)
        s2 = eng2.summary()
        self.assertEqual(s2["radius_model_name"], "radius-v2")
        self.assertFalse({c for u in s2["unresolved"] for c in u["categories"]} & {"cannot_bound_position", "radius_over_300_km"})


if __name__ == "__main__":
    unittest.main()
