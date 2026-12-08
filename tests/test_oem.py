"""CCSDS OEM (KVN) parser/validator, Step 7. Offline."""
import math
import unittest
from datetime import datetime, timedelta, timezone

from backend.plan import oem

T0 = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def states(n=5, step=10.0, r=6928.137, start=T0, drop=None):
    v = math.sqrt(398600.4418 / r)
    w = v / r
    out = []
    for i in range(n):
        t = i * step
        when = start + timedelta(seconds=t)
        x, y = r * math.cos(w * t), r * math.sin(w * t)
        vx, vy = -v * math.sin(w * t), v * math.cos(w * t)
        out.append(f"{when.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3]} {x:.6f} {y:.6f} 0.0 {vx:.9f} {vy:.9f} 0.0")
    return out


def oem_text(meta=None, data=None, header=None, extra_segments=0, nl="\n"):
    m = {"OBJECT_NAME": "TESTSAT", "OBJECT_ID": "2026-999A", "CENTER_NAME": "EARTH", "REF_FRAME": "TEME",
         "TIME_SYSTEM": "UTC", "START_TIME": "2026-11-24T12:00:00.000", "STOP_TIME": "2026-11-24T12:00:40.000"}
    m.update(meta or {})
    lines = header if header is not None else ["CCSDS_OEM_VERS = 2.0", "CREATION_DATE = 2026-11-24T11:00:00",
                                               "ORIGINATOR = TEST"]
    segment = ["META_START", *[f"{k} = {v}" for k, v in m.items() if v is not None], "META_STOP",
               *(data if data is not None else states())]
    lines = [*lines, *segment]
    for _ in range(extra_segments):
        lines += segment
    return nl.join(lines).encode()


def errors(raw):
    return " | ".join(oem.parse_oem(raw).errors)


class Valid(unittest.TestCase):
    def test_valid_file_becomes_provided_trajectory(self):
        res = oem.parse_oem(oem_text())
        self.assertTrue(res.ok, res.errors)
        self.assertEqual(res.trajectory.reference_frame, "TEME")
        self.assertEqual(res.trajectory.reference_epoch_utc, T0)
        self.assertEqual([p.t_sec for p in res.trajectory.points], [0, 10, 20, 30, 40])
        self.assertEqual(res.summary["states"], 5)
        self.assertEqual(res.summary["max_gap_s"], 10)
        self.assertEqual(len(res.sha256), 64)

    def test_crlf_comments_covariance_and_accelerations_are_handled(self):
        data = [f"{s} 0.0 0.0 0.0" for s in states()]
        data = ["COMMENT generated for a test", *data, "COVARIANCE_START", "EPOCH = 2026-11-24T12:00:00",
                "1.0e-3", "COVARIANCE_STOP"]
        res = oem.parse_oem(oem_text(data=data, nl="\r\n"))
        self.assertTrue(res.ok, res.errors)
        notes = " ".join(res.notes)
        self.assertIn("1 COMMENT line(s) ignored", notes)
        self.assertIn("Covariance block accepted and ignored", notes)
        self.assertIn("Acceleration columns accepted and ignored on 5 state line(s)", notes)

    def test_day_of_year_times(self):
        data = [s.replace("2026-11-24", "2026-328") for s in states()]
        res = oem.parse_oem(oem_text(data=data, meta={"START_TIME": "2026-328T12:00:00", "STOP_TIME": "2026-328T12:00:40"}))
        self.assertTrue(res.ok, res.errors)


class Rejections(unittest.TestCase):
    def test_other_frames_rejected_without_conversion(self):
        for frame in ("ICRF", "GCRF", "ITRF2014", "ITRF", "TOD", "J2000"):
            self.assertIn(f"REF_FRAME = {frame}; Ephemeris accepts only TEME (the SGP4 catalogue frame) or EME2000 "
                          "(J2000, converted to TEME). ICRF, GCRF, ITRF and other frames are rejected.",
                          errors(oem_text(meta={"REF_FRAME": frame})))

    def test_other_center_and_time_system(self):
        self.assertIn("CENTER_NAME = MOON; Ephemeris accepts only EARTH", errors(oem_text(meta={"CENTER_NAME": "MOON"})))
        for ts in ("TAI", "GPS", "TDB", "UT1"):
            self.assertIn(f"TIME_SYSTEM = {ts}; Ephemeris accepts only UTC", errors(oem_text(meta={"TIME_SYSTEM": ts})))

    def test_multiple_segments(self):
        self.assertIn("2 segments found", errors(oem_text(extra_segments=1)))

    def test_missing_metadata_and_header(self):
        self.assertIn("Metadata is missing REF_FRAME", errors(oem_text(meta={"REF_FRAME": None})))
        self.assertIn("Missing CCSDS_OEM_VERS", errors(oem_text(header=["ORIGINATOR = X"])))
        self.assertIn("CCSDS_OEM_VERS = 9.9 is not supported", errors(oem_text(header=["CCSDS_OEM_VERS = 9.9"])))

    def test_gap_over_15_s_is_interpolated_and_stated(self):
        res = oem.parse_oem(oem_text(data=states(step=20.0), meta={"STOP_TIME": "2026-11-24T12:01:20"}))
        self.assertTrue(res.ok, res.errors)
        sl = res.summary["slice"]
        self.assertEqual((sl["states"], sl["interpolated_states"], sl["max_file_gap_s"]), (9, 4, 20.0))
        self.assertIn("interpolated (cubic Hermite)", res.notes[0])

    def test_non_monotonic_and_duplicate_epochs(self):
        s = states()
        self.assertIn("is earlier than the previous state", errors(oem_text(data=[s[0], s[2], s[1], s[3]])))
        self.assertIn("duplicate epoch", errors(oem_text(data=[s[0], s[1], s[1], s[2]])))

    def test_non_finite_and_malformed_numbers(self):
        s = states()
        bad = s[1].split()
        bad[1] = "NaN"
        self.assertIn("must be finite", errors(oem_text(data=[s[0], " ".join(bad), s[2]])))
        bad[1] = "abc"
        self.assertIn("must be numbers", errors(oem_text(data=[s[0], " ".join(bad), s[2]])))
        self.assertIn("expected 7 values", errors(oem_text(data=[s[0], "2026-11-24T12:00:10 1 2 3", s[2]])))

    def test_insane_altitude_and_speed(self):
        self.assertIn("position magnitude 5,000.0 km is outside", errors(oem_text(data=states(r=5000.0))))
        fast = [" ".join(p.split()[:4] + ["30.0", "0", "0"]) for p in states()]
        self.assertIn("speed 30.00 km/s exceeds 20 km/s", errors(oem_text(data=fast)))

    def test_states_outside_start_stop(self):
        self.assertIn("after STOP_TIME", errors(oem_text(meta={"STOP_TIME": "2026-11-24T12:00:20"})))

    def test_all_problems_reported_together(self):
        msg = errors(oem_text(meta={"REF_FRAME": "ITRF", "TIME_SYSTEM": "TAI", "STOP_TIME": "2026-11-24T12:00:20"}))
        for part in ("REF_FRAME = ITRF", "TIME_SYSTEM = TAI", "epoch is after STOP_TIME"):
            self.assertIn(part, msg)

    def test_size_and_state_count_limits(self):
        self.assertIn("the limit is", errors(b"x" * (oem.MAX_FILE_BYTES + 1)))
        many = states(n=oem.MAX_STATES + 1, step=1.0)
        self.assertIn(f"the limit is {oem.MAX_STATES:,}", errors(oem_text(data=many, meta={"STOP_TIME": "2026-11-25T00:00:00"})))

    def test_binary_and_empty(self):
        self.assertIn("not UTF-8", errors(b"\xff\xfe\x00binary"))
        self.assertIn("No META_START", errors(b"CCSDS_OEM_VERS = 2.0\n"))


if __name__ == "__main__":
    unittest.main()
