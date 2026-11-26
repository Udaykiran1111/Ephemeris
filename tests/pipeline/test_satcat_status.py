"""Step 14: SATCAT status columns (raw file, staging load, gap classification). Offline."""
import asyncio
import hashlib
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pipeline.celestrak_satcat import keep_raw, parse_status_columns
from pipeline.satcat_gap_report import classify, report
from pipeline.satcat_status_load import UPDATE_SQL, load

HEADER = ("OBJECT_NAME,OBJECT_ID,NORAD_CAT_ID,OBJECT_TYPE,OPS_STATUS_CODE,OWNER,LAUNCH_DATE,LAUNCH_SITE,DECAY_DATE,"
          "PERIOD,INCLINATION,APOGEE,PERIGEE,RCS,DATA_STATUS_CODE,ORBIT_CENTER,ORBIT_TYPE")
CSV = "﻿" + "\n".join([
    HEADER,
    "VANGUARD 1,1958-002B,5,PAY,,US,1958-03-17,AFETR,,132.7,34.2,3826,654,0.1,,EA,ORB",
    "PIONEER 5,1960-001A,27,PAY,,US,1960-03-11,AFETR,,,,,,,NEA,SU,ORB",
    "LOST DEB,1970-001C,4000,DEB,,US,1970-01-01,AFETR,,,,,,,NCE,EA,ORB",
    "OLD R/B,1980-001B,12000,R/B,D,CIS,1980-01-01,TTMTR,2026-11-20,,,,,,,EA,IMP",
    "MODULE,1990-001A,20000,PAY,,CIS,1990-01-01,TTMTR,,,,,,,,EA,DOC",
    "SECRET,2000-001A,26000,PAY,,US,2000-01-01,AFWTR,,,,,,,NEA,EA,ORB",
]) + "\n"


class Classify(unittest.TestCase):
    def test_buckets(self):
        rows = {int(r.split(",")[2]): dict(zip(HEADER.split(","), r.split(","))) for r in CSV.lstrip("﻿").splitlines()[1:]}
        self.assertEqual(classify(rows[5]), "public_elements")
        self.assertEqual(classify(rows[27]), "not_earth_orbit")
        self.assertEqual(classify(rows[4000]), "lost")
        self.assertEqual(classify(rows[12000]), "decayed_per_satcat")
        self.assertEqual(classify(rows[20000]), "docked")
        self.assertEqual(classify(rows[26000]), "no_elements_available")
        self.assertEqual(classify(None), "not_in_satcat")
        res = report([5, 27, 99999], rows)
        self.assertEqual(res["counts"]["public_elements"], 1)
        self.assertEqual(res["counts"]["not_in_satcat"], 1)


class RawAndStaging(unittest.TestCase):
    def test_raw_file_is_unchanged_and_hashed(self):
        with tempfile.TemporaryDirectory() as d:
            info = keep_raw(CSV, datetime(2026, 11, 25, 19, 5, tzinfo=timezone.utc), Path(d))
            data = Path(info["path"]).read_bytes()
        self.assertTrue(info["path"].endswith("satcat_20261125T190500Z.csv"))
        self.assertEqual(data, CSV.encode("utf-8"))
        self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())

    def test_status_columns_parse_with_bom(self):
        cols = parse_status_columns(CSV)
        self.assertEqual(cols[27], {"DATA_STATUS_CODE": "NEA", "ORBIT_CENTER": "SU", "ORBIT_TYPE": "ORB"})
        self.assertEqual(cols[5]["DATA_STATUS_CODE"], "")

    def test_loader_updates_only_the_status_columns(self):
        class Tx:
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False

        class Conn:
            def __init__(self): self.executed = []
            async def fetch(self, sql, ids): return [{"norad_id": i} for i in ids if i != 26000]
            def transaction(self): return Tx()
            async def execute(self, sql, *args):
                self.executed.append((sql, args))
                return f"UPDATE {len(args[0]) - 1}"
        conn = Conn()
        out = asyncio.run(load(conn, CSV))
        self.assertEqual(out, {"rows_in_file": 6, "rows_updated": 5, "not_in_staging": 1})
        sql = conn.executed[0][0]
        self.assertIs(sql, UPDATE_SQL)
        self.assertNotIn("INSERT", sql.upper())
        self.assertNotIn("DELETE", sql.upper())
        self.assertIn("UPDATE satcat_staging", sql)


if __name__ == "__main__":
    unittest.main()


class RawRetention(unittest.TestCase):
    """Step 16: the scheduler keeps the raw SATCAT file; only the newest 3 are kept."""

    def test_keeps_newest_three_and_ignores_other_files(self):
        from datetime import timedelta
        from pipeline.celestrak_satcat import RAW_KEEP
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d)
            (raw / "notes.txt").write_text("keep me")
            (raw / "satcat_manual_copy.csv").write_text("keep me too")
            t0 = datetime(2026, 11, 20, 6, 25, tzinfo=timezone.utc)
            infos = [keep_raw(CSV, t0 + timedelta(days=i), raw) for i in range(5)]
            names = sorted(p.name for p in raw.glob("satcat_2*.csv"))
            self.assertEqual(RAW_KEEP, 3)
            self.assertEqual(names, [Path(i["path"]).name for i in infos[-3:]])
            self.assertEqual(infos[3]["pruned"], ["satcat_20261120T062500Z.csv"])
            self.assertTrue((raw / "notes.txt").exists() and (raw / "satcat_manual_copy.csv").exists())

    def test_scheduler_passes_raw_dir(self):
        src = (Path(__file__).resolve().parents[2] / "pipeline" / "scheduler.py").read_text(encoding="utf-8")
        self.assertIn("run_satcat(conn, http_client, now=now, raw_dir=celestrak_satcat.RAW_DIR)", src)
