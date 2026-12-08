# Ephemeris test pack

Ready-to-use Plan inputs for the manual test in [`docs/TEST_GUIDE.md`](../docs/TEST_GUIDE.md).
**Every trajectory here is SYNTHETIC** (a kinematic ascent or a two-body arc), not a real vehicle, and every file
says so in the format's own way:

- V2: `"source": {"synthetic": true}` (required field);
- V1 JSON: `"synthetic": true` (optional top-level field);
- OEM: a `COMMENT` line whose first word is `SYNTHETIC`.

Every result, saved screen and export of a flagged file shows **SYNTHETIC TRAJECTORY — not a real vehicle**.
Every result shows the 18 SDS warning ("Not for conjunction assessment … 18th Space Defense Squadron (18 SDS) …
Not for safety-of-life use."), flagged or not.

The committed files are dated **2026-12-07**: V1/OEM epoch 2026-12-07 00:00:00 UTC, V2 liftoff window
2026-12-07 00:00–02:00 UTC. A V2 sweep must end within 7 days of the newest catalogue fetch, and a V1/OEM file
is screened at its own epoch. **Regenerate the files on the day you test** (takes a second, offline, no network,
no database):

```
venv\Scripts\python.exe -m testpack.make_testpack                      # dated tomorrow (UTC)
venv\Scripts\python.exe -m testpack.make_testpack --date 2026-12-20    # a chosen day
venv\Scripts\python.exe -m testpack.make_testpack --check              # re-check the files on disk only
```

The script checks every file against the real validators and prints the first error of each bad file. The
messages below are copied from that output. Dates in the messages follow the file dates.

## Where each file goes

Plan tab, after signing in (the Plan screens need an analyst sign-in):

- **Locked time (V1 TEME / OEM)** mode:
  - **A · CCSDS OEM upload (KVN):** click the dashed box and choose an `.oem` file. The server validates it straight away.
  - **B · Provided Trajectory V1 · TEME JSON:** open the `.json` file in a text editor, copy it all, and paste it into the text box. The browser checks it as you type.
- **Sliding window (V2 Earth-fixed)** mode:
  - **A · Provided Trajectory V2:** click "Choose a V2 JSON file", or paste into the text box and press **Check file**.
  - **B · Liftoff window (UTC):** Start and End are filled from the file (at most 2 h). Both are **UTC**; the grey time on the right is IST. Then press **Run sweep**.

## Files, what to do, expected result

### Plan V2 (sliding window): `v2/`

| File | What to do | Expected result (exact) |
|---|---|---|
| `v2_valid_550km_2h.json` | Choose it in V2 mode. Keep the filled Start/End (2 h). **Run sweep.** | Check: `Valid V2 · 181 states · 900 s · max gap 5 s · point 0 is 0 m from the site · SYNTHETIC`. Start `2026-12-07T00:00:00`, End `2026-12-07T02:00:00`. The sweep runs (progress bar, about 25 s on the owner machine). It finishes with a strip of 7,201 liftoff seconds, the **SYNTHETIC TRAJECTORY — not a real vehicle** badge, the 18 SDS warning and a "Not screened: N catalogued object(s) …" line. Then `Saved as sweep #N.` Expect mostly "Close approach" and "Cannot be CLEAR" seconds; the exact mix depends on the catalogue that day. Never "safe", "cleared" or "go". |
| `v2_valid_3000km_2h.json` | Same as above. | Check: `Valid V2 · 181 states · 900 s · max gap 5 s · point 0 is 0 m from the site · SYNTHETIC`. The sweep completes with the same labels. There are more unresolved objects than at 550 km, so expect "Cannot be CLEAR" seconds. |
| `v2_bad_window_8h.json` | Choose it. The check passes. Set **End** to Start + 8 h (`2026-12-07T08:00:00`). **Run sweep.** | Check: valid, plus the note `The declared window (8 h) is longer than this deployment's sweep limit (6 h, EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS); each sweep must stay within 6 h of it.` Run is refused: `422 Unprocessable Entity: {"detail":{"errors":["The sweep window is 8 h; this deployment's limit is 6 h (EPHEMERIS_PLAN_V2_MAX_WINDOW_HOURS)."]}}`. No job starts and nothing is saved. A public deployment says 4 h instead of 6 h. |
| `v2_bad_liftoff_10d_ahead.json` | Choose it (window 2026-12-17 00:00–02:00 UTC). Keep the filled Start/End. **Run sweep.** | Check: valid. Run is refused: `422 … The trajectory ends 2026-12-17 02:15 UTC, more than 7 days after the newest successful catalogue fetch (<date time> UTC). Re-run closer to the launch.` No job starts. |
| `v2_bad_missing_launch_site.json` | Choose it. | Check fails: `launch_site: missing or not an object (lat_deg, lon_deg, alt_m, datum).` **Run sweep** stays disabled. |
| `v2_bad_time_not_increasing.json` | Choose it. | Check fails: `points[10].t_sec: 45 is not after the previous 45; times must strictly increase.` **Run sweep** stays disabled. |

### OEM (KVN), Locked-time mode, card A: `oem/`

| File | What to do | Expected result (exact) |
|---|---|---|
| `oem_valid_teme_utc.oem` | Choose it. Then press **Screen OEM file against catalogue**. | `✓ Valid OEM · SYNTHETIC-TEST-ARC · 61 states · 300 s · max gap 5 s · SYNTHETIC · sha256 …`, with the note `Marked SYNTHETIC by the COMMENT on line 14: results will carry 'SYNTHETIC TRAJECTORY — not a real vehicle'.` Launch time (card C) is locked to `2026-12-07 00:00:00 UTC`. The screen stores the trajectory and the result: it appears under **Saved screens** as `SYNTHETIC-TEST-ARC SYNTHETIC`, with an **Export** link. The result shows the **SYNTHETIC TRAJECTORY — not a real vehicle** badge, the 18 SDS warning, "Close approach" or "Cannot be CLEAR", and the "Not screened: N …" line. Never "safe" or "cleared". |
| `oem_bad_frame_eme2000.oem` | Choose it. | `REF_FRAME = EME2000; V1 accepts only TEME (the SGP4 catalogue frame). No frame conversion is applied, so EME2000, ICRF, GCRF, ITRF and others are rejected.` The Screen button stays disabled. |
| `oem_bad_time_system_tai.oem` | Choose it. | `TIME_SYSTEM = TAI; V1 accepts only UTC.` The Screen button stays disabled. |
| `oem_bad_two_segments.oem` | Choose it. | `2 segments found (META_START at lines 5, 46); V1 accepts exactly one segment.` The Screen button stays disabled. |
| `oem_bad_time_not_increasing.oem` | Choose it. | `line 26: epoch 2026-12-07T00:00:50+00:00 is earlier than the previous state (times must increase).` The Screen button stays disabled. |

### Plan V1 (TEME JSON), Locked-time mode, card B: `v1/`

The browser checks pasted JSON before anything is sent, so the bad files never reach the server. The
server answer is in brackets, for an API test.

| File | What to do | Expected result (exact) |
|---|---|---|
| `v1_valid_550km.json` | Paste it all into card B. Press **Screen JSON trajectory against catalogue**. | `✓ Valid · 61 states · 300 s · max gap 5 s · max altitude 550 km · SYNTHETIC`. Card C is locked to `2026-12-07 00:00:00 UTC`. The result is stored under **Saved screens** (marked `SYNTHETIC`). It shows the **SYNTHETIC TRAJECTORY — not a real vehicle** badge, the 18 SDS warning, "Close approach" or "Cannot be CLEAR", and the "Not screened: N …" line. **Export** downloads JSON that starts with `"warning"` and `"synthetic_banner"`. |
| `v1_bad_frame_gcrf.json` | Paste it. | `reference_frame must be "TEME" (V1 applies no frame conversion; ECI, GCRF, J2000 and ITRF are rejected).` The Screen button stays disabled. [Server: `reference_frame: Input should be 'TEME'`, 422.] |
| `v1_bad_units_m.json` | Paste it. | Two lines: `position_units must be "km".` and `velocity_units must be "km/s".` The Screen button stays disabled. [Server: `position_units: Input should be 'km'`, 422.] |
| `v1_bad_2001_points.json` | Paste it (about 330 KB). | `The trajectory has 2001 points; a screen accepts at most 2000. Resample it to fewer states (for example one every 10–15 s) or split it into parts of at most 2000 points.` The Screen button stays disabled. [Server: the same text, 422; an OEM file with more than 2,000 states gets the same message when it is chosen.] |

### Limits for V1 and OEM screens (since 2026-12-06)

- At most **2,000 states** per screened trajectory (`v1_bad_2001_points.json` above; was 120 until 2026-12-06 0b).
  A stored trajectory with more states is refused with the same message when you screen it. States are never
  dropped or decimated silently: resampling is the user's decision.
- **One running screen per user.** Pressing Screen again (in a second tab) while your first screen is running gives
  `You already have a screen running. Wait for it to finish, then try again.` [409]. Different users are not blocked.
- Screen time on the owner machine: about **3 s fixed + 6–7 ms per state** (61 states 4 s, 480 states 7 s,
  2,000 states 15 s; it was 80 s for 61 states before 2026-12-06). Expect about 1.5× on the Arm VM (≈ 22 s at 2,000).

## Writes, so you know before you press a button

Validating a file writes nothing. These actions **do** write to the live database:

- **Screen** (V1 or OEM): stores the trajectory (immutable, cannot be deleted) and the screen result. Saved
  screens are personal, like sweeps: only the analyst who ran a screen can list, reopen or export it (others get 404).
- **Run sweep** (V2): stores the sweep in `plan_sweep_runs` (the newest 20 per user are kept).
- Both add one `audit_log` row.
- **Export** (saved screen or sweep) adds one `audit_log` row and nothing else.

The refused cases above store nothing.
