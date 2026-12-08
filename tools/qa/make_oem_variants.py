"""Write the OEM test-matrix variants from the real NASA ISS file (S5 phase 3).

    venv\\Scripts\\python.exe tools\\qa\\make_oem_variants.py [--src testpack\\real_local\\ISS.OEM_J2K_EPH.txt]

Reads the real ISS OEM (EME2000 / UTC / EARTH, 4-minute states over 15 days) and writes 16 variant groups into
testpack/real_local/derived/ (git-ignored: derived from a NASA file, not ours to publish). Every file's first
COMMENT says "DERIVED variant, not a real NASA file". Nothing is uploaded or screened here; the matrix runner
(tools/qa/run_oem_matrix.py) does that against a local API, and docs/TEST_GUIDE.md lists the expected results.

Frame conversions use the backend's own transforms: EME2000 -> TEME backend.plan.eme2000 (checked against the
astropy-based ISS tool), TEME -> ITRF backend.plan.frames (GMST82, no EOP).
"""
from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

DERIVED = "COMMENT DERIVED variant, not a real NASA file"
MU = 398600.4418

# variant group -> (file names, expected behaviour as stated in docs/real_oem_report.md)
EXPECTED: dict[str, str] = {
    "01_original.oem": "accept; screen (EME2000 converted)",
    "02_teme.oem": "accept; screen (no conversion)",
    "03_itrf.oem": "reject: REF_FRAME = ITRF; Ephemeris accepts only TEME ... or EME2000",
    "04_tai.oem": "reject: TIME_SYSTEM = TAI; Ephemeris accepts only UTC",
    "04_tdb.oem": "reject: TIME_SYSTEM = TDB; Ephemeris accepts only UTC",
    "04_ut1.oem": "reject: TIME_SYSTEM = UT1; Ephemeris accepts only UTC",
    "05_moon.oem": "reject: CENTER_NAME = MOON; Ephemeris accepts only EARTH",
    "06_two_segments_gap.oem": "reject: 2 segments found ... accepts exactly one segment",
    "06_two_segments_overlap.oem": "reject: 2 segments found ... accepts exactly one segment",
    "07_covariance.oem": "accept; note: Covariance block accepted and ignored",
    "08_vers_1_0.oem": "accept",
    "08_vers_3_0.oem": "accept",
    "09_acceleration.oem": "accept; note: Acceleration columns accepted and ignored",
    "10_crlf.oem": "accept",
    "10_bom.oem": "accept",
    "10_lowercase_keywords.oem": "accept; note: keyword(s) in lower case were read as upper case",
    "10_comments_between_data.oem": "accept; note: COMMENT line(s) ignored",
    "10_trailing_blanks.oem": "accept",
    "11_missing_keys.oem": "reject: Metadata is missing OBJECT_ID / TIME_SYSTEM",
    "11_duplicate_times.oem": "reject: duplicate epoch",
    "11_decreasing_times.oem": "reject: earlier than the previous state",
    "12_useable_narrower.oem": "accept; slice starts at USEABLE_START_TIME; states outside not used",
    "13_15day_4min.oem": "accept; default slice = first 2 h",
    "13_over_5mb.oem": "reject: the limit is 5,242,880 bytes",
    "14_xml.xml": "reject: KVN only",
    "15_metres.oem": "reject: the values look like metres",
    "16_past.oem": "accept; screen CANNOT_SCREEN (element sets after the screen time)",
    "16_far_future.oem": "accept; screen CANNOT_SCREEN (element sets older than 14 days)",
}


def read(src: Path) -> tuple[list[str], list[str], list[tuple[datetime, list[float]]]]:
    """(header lines before META_START, meta lines incl. META_START/STOP, [(t, 6 values)])."""
    head, meta, states = [], [], []
    where = "head"
    for line in src.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if s == "META_START":
            where = "meta"
        if where == "head":
            if s:
                head.append(s)
        elif where == "meta":
            meta.append(s)
            if s == "META_STOP":
                where = "data"
        else:
            parts = s.split()
            if len(parts) == 7 and parts[0][:2] == "20":
                states.append((datetime.fromisoformat(parts[0][:23]).replace(tzinfo=timezone.utc),
                               [float(x) for x in parts[1:]]))
    return head, meta, states


def fmt_t(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}"


def data_lines(states, scale: float = 1.0, accel: bool = False) -> list[str]:
    out = []
    for t, x in states:
        vals = [v * scale for v in x]
        line = fmt_t(t) + " " + " ".join(f"{v:.9f}" for v in vals)
        if accel:
            r = math.sqrt(sum(c * c for c in x[:3]))
            line += " " + " ".join(f"{-MU * c / r ** 3:.12e}" for c in x[:3])
        out.append(line)
    return out


def set_meta(meta: list[str], **kv) -> list[str]:
    out = []
    for s in meta:
        key = s.split("=", 1)[0].strip() if "=" in s else None
        if key in kv:
            if kv[key] is not None:
                out.append(f"{key} = {kv[key]}")
        else:
            out.append(s)
    return out


def document(head, meta, body, version: str | None = None) -> str:
    h = list(head)
    if version:
        h = [f"CCSDS_OEM_VERS = {version}" if s.startswith("CCSDS_OEM_VERS") else s for s in h]
    h.insert(1, DERIVED)
    return "\n".join(h + [""] + meta + [""] + body) + "\n"


def convert(states, to: str):
    from backend.plan import eme2000, frames
    t0 = states[0][0]
    out = []
    r = np.array([x[:3] for _, x in states])
    v = np.array([x[3:] for _, x in states])
    rt, vt = np.empty_like(r), np.empty_like(v)
    for i, (t, _) in enumerate(states):                       # per-state rotation (exact for each epoch)
        rot = eme2000.teme_from_eme2000_matrix(t)
        rt[i], vt[i] = rot @ r[i], rot @ v[i]
    if to == "ITRF":
        secs = np.array([(t - t0).total_seconds() for t, _ in states])
        rt, vt = frames.itrf_from_teme(t0, secs, rt, vt)
    for i, (t, _) in enumerate(states):
        out.append((t, list(rt[i]) + list(vt[i])))
    return out


def shift(states, meta, days: float):
    d = timedelta(days=days)
    new_states = [(t + d, x) for t, x in states]
    new_meta = []
    for s in meta:
        if "=" in s and s.split("=")[0].strip().endswith("_TIME"):
            k, v = (x.strip() for x in s.split("=", 1))
            new_meta.append(f"{k} = {fmt_t(datetime.fromisoformat(v[:23]).replace(tzinfo=timezone.utc) + d)}")
        else:
            new_meta.append(s)
    return new_states, new_meta


def xml(meta, states) -> str:
    kv = dict((x.strip() for x in s.split("=", 1)) for s in meta if "=" in s)
    rows = "\n".join(f"        <stateVector><EPOCH>{fmt_t(t)}</EPOCH><X>{x[0]}</X><Y>{x[1]}</Y><Z>{x[2]}</Z>"
                     f"<X_DOT>{x[3]}</X_DOT><Y_DOT>{x[4]}</Y_DOT><Z_DOT>{x[5]}</Z_DOT></stateVector>"
                     for t, x in states[:50])
    meta_xml = "\n".join(f"          <{k}>{v}</{k}>" for k, v in kv.items())
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<!-- {DERIVED[8:]} -->\n<oem id="CCSDS_OEM_VERS" version="2.0">\n'
            f"  <header><CREATION_DATE>2026-12-08T00:00:00</CREATION_DATE><ORIGINATOR>DERIVED</ORIGINATOR></header>\n"
            f"  <body><segment>\n    <metadata>\n{meta_xml}\n    </metadata>\n    <data>\n{rows}\n    </data>\n"
            f"  </segment></body>\n</oem>\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", default=str(ROOT / "testpack/real_local/ISS.OEM_J2K_EPH.txt"))
    ap.add_argument("--out", default=str(ROOT / "testpack/real_local/derived"))
    a = ap.parse_args(argv)
    src, out = Path(a.src), Path(a.out)
    if not src.exists():
        print(f"[variants] {src} not found; nothing written.")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    head, meta, st = read(src)
    body = data_lines(st)
    files: dict[str, str | bytes] = {}

    files["01_original.oem"] = document(head, meta, body)
    files["02_teme.oem"] = document(head, set_meta(meta, REF_FRAME="TEME"), data_lines(convert(st, "TEME")))
    files["03_itrf.oem"] = document(head, set_meta(meta, REF_FRAME="ITRF"), data_lines(convert(st, "ITRF")))
    for ts in ("TAI", "TDB", "UT1"):
        files[f"04_{ts.lower()}.oem"] = document(head, set_meta(meta, TIME_SYSTEM=ts), body)
    files["05_moon.oem"] = document(head, set_meta(meta, CENTER_NAME="MOON"), body)

    half = len(st) // 2
    seg1 = set_meta(meta, STOP_TIME=fmt_t(st[half - 1][0]), USEABLE_STOP_TIME=fmt_t(st[half - 1][0]))
    gap = set_meta(meta, START_TIME=fmt_t(st[half + 10][0]), USEABLE_START_TIME=fmt_t(st[half + 10][0]))
    over = set_meta(meta, START_TIME=fmt_t(st[half - 10][0]), USEABLE_START_TIME=fmt_t(st[half - 10][0]))
    files["06_two_segments_gap.oem"] = document(head, seg1, data_lines(st[:half]) + [""] + gap + [""]
                                                + data_lines(st[half + 10:]))
    files["06_two_segments_overlap.oem"] = document(head, seg1, data_lines(st[:half]) + [""] + over + [""]
                                                    + data_lines(st[half - 10:]))
    cov = ["", "COVARIANCE_START", f"EPOCH = {fmt_t(st[0][0])}", "COV_REF_FRAME = EME2000",
           "1.0e-3", "1.0e-5 1.0e-3", "1.0e-5 1.0e-5 1.0e-3", "1.0e-7 1.0e-7 1.0e-7 1.0e-6",
           "1.0e-7 1.0e-7 1.0e-7 1.0e-8 1.0e-6", "1.0e-7 1.0e-7 1.0e-7 1.0e-8 1.0e-8 1.0e-6", "COVARIANCE_STOP"]
    files["07_covariance.oem"] = document(head, meta, body + cov)
    files["08_vers_1_0.oem"] = document(head, meta, body, version="1.0")
    files["08_vers_3_0.oem"] = document(head + ["MESSAGE_ID = DERIVED-0001"], meta, body, version="3.0")
    files["09_acceleration.oem"] = document(head, meta, data_lines(st, accel=True))

    plain = document(head, meta, body)
    files["10_crlf.oem"] = plain.replace("\n", "\r\n").encode("utf-8")
    files["10_bom.oem"] = b"\xef\xbb\xbf" + plain.encode("utf-8")
    low = [s if not ("=" in s or s in ("META_START", "META_STOP")) else
           (s.split("=", 1)[0].lower() + "=" + s.split("=", 1)[1] if "=" in s else s.lower()) for s in meta]
    files["10_lowercase_keywords.oem"] = document(head, low, body)
    interleaved = []
    for i, line in enumerate(body):
        interleaved.append(line)
        if i % 100 == 50:
            interleaved.append("COMMENT a comment between data lines")
    files["10_comments_between_data.oem"] = document(head, meta, interleaved)
    files["10_trailing_blanks.oem"] = "\n".join(s + "   " for s in plain.splitlines()) + "\n\n\n   \n"

    files["11_missing_keys.oem"] = document(head, set_meta(meta, OBJECT_ID=None, TIME_SYSTEM=None), body)
    dup = list(body)
    dup.insert(11, body[10])
    files["11_duplicate_times.oem"] = document(head, meta, dup)
    dec = list(body)
    dec[20], dec[21] = dec[21], dec[20]
    files["11_decreasing_times.oem"] = document(head, meta, dec)

    u0, u1 = st[0][0] + timedelta(days=1), st[0][0] + timedelta(days=3)
    files["12_useable_narrower.oem"] = document(head, set_meta(meta, USEABLE_START_TIME=fmt_t(u0),
                                                               USEABLE_STOP_TIME=fmt_t(u1)), body)
    four = [(t, x) for t, x in st if (t - st[0][0]).total_seconds() % 240 == 0]
    files["13_15day_4min.oem"] = document(head, set_meta(meta, STOP_TIME=fmt_t(four[-1][0]),
                                                         USEABLE_STOP_TIME=fmt_t(four[-1][0])), data_lines(four))
    pad = ["COMMENT " + "x" * 200] * 27000                     # ~5.6 MB of comments
    files["13_over_5mb.oem"] = document(head, meta, body + pad)
    files["14_xml.xml"] = xml(meta, st)
    files["15_metres.oem"] = document(head, meta, data_lines(st, scale=1000.0))
    st_p, meta_p = shift(st, meta, -365)
    files["16_past.oem"] = document(head, meta_p, data_lines(st_p))
    st_f, meta_f = shift(st, meta, 3650)
    files["16_far_future.oem"] = document(head, meta_f, data_lines(st_f))

    assert set(files) == set(EXPECTED), set(files) ^ set(EXPECTED)
    for name, content in files.items():
        path = out / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    print(f"[variants] {len(files)} files in {out} (16 groups)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
