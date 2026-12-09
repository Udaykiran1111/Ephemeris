# Ephemeris manual test guide

Written 2026-12-06 for a tester who is not an orbital-mechanics expert. Work top to bottom. For each step,
compare what you see with **Expect**. If anything differs, write down the step number, a screenshot and the
time (UTC), then carry on.

Inputs come from [`testpack/`](../testpack/README.md). That table has the exact message for every file.

## Preview the public version locally (one command)

The public deployment runs in **open access** (no accounts). A plain `npm run dev` uses **owner login**, so to
see what visitors see, start both servers in open mode:

```
cd frontend
npm run start:open          # API on :8000 (AUTH_MODE=open, background jobs off) + web on http://127.0.0.1:5173
```

- **Expect:** no sign-in page, no "Disconnect"; top right reads "This browser only"; all five tabs (Global,
  Alerts, Cases, Data & AI, Plan) work. Ctrl+C stops both.
- It uses the database in your `.env`. Plan screens, sweeps and cases you make are stored in that database,
  owned by this browser's random id. Personal alert marks need migration 015; without it, acknowledge/close
  says it is not available (everything else works).
- Other ports or a scratch database: `npm run start:open -- --api-port 8020 --web-port 4173 --env-file <file>`.
- **Owner login (local only):** `npm run start:login` (same servers with `AUTH_MODE=login`), then section 1b.

---

## 0. Before you start

1. **Regenerate the test pack** for today, offline (no network, no database):
   `venv\Scripts\python.exe -m testpack.make_testpack`
   - **Expect:** `wrote 14 files for <tomorrow>`, then one line per file and no `<-- UNEXPECTED`.
2. **Start the API.** Background jobs must stay off.
   `ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false venv/Scripts/python.exe -m uvicorn backend.main:app --port 8000`
   (Git Bash syntax).
3. **Start the frontend:** `cd frontend && npm run dev`, then open **http://localhost:5173**.
   - Leave `VITE_API_URL` unset. The dev server proxies `/api` to port 8000.
4. **Know what writes.** These steps write to the live database:
   - signing in;
   - Plan screens and sweeps;
   - acknowledging or closing an alert;
   - editing a case.

   Each one is marked **(writes)** below. Everything else only reads.
5. Keep a UTC clock open. Times in the app are UTC unless marked IST.

---

## 1. Open access (no sign-in)

The public site has no accounts. Start with `npm run start:open` (top of this guide).

| # | Do | Expect |
|---|---|---|
| 1.1 | Open the home page, then **Open the workspace**. | No sign-in page. The globe loads with the tab bar (Global / Alerts / Cases / Data & AI / Plan). Top right reads **This browser only** and a small **Developer** link; there is no "Disconnect". |
| 1.2 | In DevTools > Application > Cookies, look at `127.0.0.1`. | One cookie, `eph_bid`: a random 22-character id, HttpOnly, 180 days. It identifies this browser only; it is not an account and holds no personal data. |
| 1.3 | Save a Plan screen or open a case **(writes rows owned by this browser id)**. Reload. | The item is still listed. |
| 1.4 | Open the same address in a private window (a different browser id). | The item from 1.3 is **not** listed there; shared data (globe, alerts) is the same. |
| 1.5 | Clear this site's cookies and reload. | A new `eph_bid` is issued. Items saved under the old id are no longer visible from this browser (they stay in the database but cannot be reached from any browser; there is no recovery). Nothing is shared between visitors. |
| 1.6 | Acknowledge an alert, then check it in the private window. | Your mark shows only in your browser; the other window still sees the alert unmarked. (Needs migration 015; without it the button says personal marks are not available.) |

### 1b. Owner login (local only)

Start with `npm run start:login`.

| # | Do | Expect |
|---|---|---|
| 1b.1 | Open the workspace without signing in. | Top right shows **Analyst sign-in**; no tab bar. |
| 1b.2 | Sign in with a wrong password, then with your analyst account **(writes one audit row)**. | "Invalid credentials", then the workspace with **Disconnect** at top right. |
| 1b.3 | At the very end, click **Disconnect**. | Back on the home page; the workspace shows **Analyst sign-in** again. |

---

## 2. Global tab

### 2a. Search
| # | Do | Expect |
|---|---|---|
| 2.1 | Look at the left (Objects) panel. | The **search box is the first control** at the top. |
| 2.2 | Type `ISS`. | A drop-down lists **ISS (ZARYA)**, NORAD 25544, among the results. |
| 2.3 | Click it. | The globe centres on the ISS, and the right drawer opens with the object inspector (2c). |
| 2.4 | Type `25544`. | The same object is found by its NORAD number. |

### 2b. Filter chips
| # | Do | Expect |
|---|---|---|
| 2.5 | Read the chips. | **All · Active · Debris · Rocket bodies · Constellations**, each with a count. Constellations counts in-orbit payloads whose name starts with a constellation prefix (Starlink, OneWeb, …); its tooltip lists the prefixes. (Until 2026-12-06 this chip was greyed out with "n/a".) |
| 2.6 | Hover over each chip. | The tooltip quotes the definition of that count, for example "in orbit" or "active payloads". |
| 2.7 | Click **Debris**. | Only coral/pink dots remain. The count is the number of debris objects in orbit. Fewer dots are plotted than that count, because objects with no element set cannot be placed. |
| 2.8 | Click **Rocket bodies**. | Only light-blue dots remain. |
| 2.9 | Click **Active**, then **All**. | White payload dots. All shows coral, blue and white together. A legend names the three colours in words. |
| 2.10 | Read the freshness chips **Fresh** and **Stale / none**, then click each (click again to clear). | Each shows a count. Fresh means an element set under 3 days old. Clicking a chip filters the globe to those objects; "plotted on globe" drops accordingly. Stale / none plots only the stale ones (objects with no element set cannot be plotted), as the line under the chips explains. |

### 2c. Object inspector (ISS selected)
| # | Do | Expect |
|---|---|---|
| 2.11 | Read the top of the right drawer. | You should see: <ul><li>type (white dot + "payload");</li><li>NORAD 25544;</li><li>element-set epoch (UTC) and its age, for example "15 h old · fresh";</li><li>element-set source;</li><li>where the SATCAT fields came from;</li><li>COSPAR **1998-067A**;</li><li>an orbit summary like "LEO ~410 × ~420 km · 51.6°".</li></ul> |
| 2.12 | Look for RCS and decay. | RCS says **not available**. Decay says **none recorded**. Nothing is invented. |
| 2.13 | Look for any probability. | **None.** No "probability", no "Pc", no percentage risk. |

### 2d. Time scrubber (bottom centre)
| # | Do | Expect |
|---|---|---|
| 2.14 | Read it. | It shows **Live** with a green dot, a slider for ±48 h, −1 h / +1 h buttons, Play, and the speeds **1x / 10x / 100x**. |
| 2.15 | Press **+1 h**. | Live turns grey. The label reads "Positions at <time> UTC", one hour ahead. The dots move. |
| 2.16 | Choose **100x** and press **Play**. | Time advances 100 s each second, smoothly. It never runs past +48 h. |
| 2.17 | Drag the slider, or click **Live**. | Playback stops. Live returns to now. |
| 2.18 | Look for tick marks on the slider. | Ticks appear only for **real** records within ±48 h: Critical/High alerts, saved screens and saved sweeps. Today there may be none, which is correct. After you do step 4.2 (a sweep for tomorrow 00:00 UTC), come back: a ◆ tick and the legend "◆ saved screen or sweep (1)" should appear. |

### 2e. Tool rail and tooltips (right edge)
| # | Do | Expect |
|---|---|---|
| 2.19 | Hover over each icon. | Each tooltip shows the tool's name and key: **O** object, **A** alerts, **I** assistant, **P** plan (disabled here), **D** data sources. |
| 2.20 | Click on the globe (not a text box), then press `A`, `D`, then `Esc`. | A opens alerts, D opens data sources, Esc closes the drawer. |
| 2.21 | Click into the search box and type `ad`. | The letters go into the box. No tool opens. |

### 2f. Data sources (press `D`)
| # | Do | Expect |
|---|---|---|
| 2.22 | Read the panel. | It lists: <ul><li>CelesTrak element-set feeds with "last success … ago", for the active group, each named group and the per-launch feeds;</li><li>the scheduler state;</li><li>CelesTrak SATCAT;</li><li>NASA imagery credits (Blue Marble, Black Marble), in plain text.</li></ul> |
| 2.23 | Read the last line. | "**Not for safety-of-life use.**" |
| 2.24 | Look for Space-Track. | It appears **only** for the owner account. A shared or test account must not see it. |

---

## 3. Plan V1: locked time (TEME JSON and OEM)

Open the **Plan** tab, then the **Locked time (V1 TEME / OEM)** mode. Use the files in `testpack/v1/` and
`testpack/oem/`. The exact messages are in [`testpack/README.md`](../testpack/README.md).

| # | Do | Expect |
|---|---|---|
| 3.1 | Read the header. | "Launch screening · provided trajectory" and the badge "**TLE-based screening, not operational**". |
| 3.2 | Paste `v1_bad_frame_gcrf.json` into card B. | The red/amber error for the frame. The **Screen** button is disabled. |
| 3.3 | Paste `v1_bad_units_m.json`. | Two unit errors. Screen is disabled. |
| 3.4 | Paste `v1_valid_550km.json`. | "✓ Valid · 61 states · 300 s · max gap 5 s · max altitude 550 km · SYNTHETIC". Card C shows the locked launch time from the file. |
| 3.5 | Press **Screen JSON trajectory against catalogue** **(writes)**. | The Result card starts with the **SYNTHETIC TRAJECTORY — not a real vehicle** badge and the 18 SDS warning ("Not for conjunction assessment … 18th Space Defense Squadron (18 SDS) … Not for safety-of-life use."). Then the freshness check, then the verdict box. The verdict is **Close approach** or **Cannot be CLEAR**. A banner reads "Cannot be CLEAR: N … M …" and expands into the unresolved list. The line "**Not screened: N catalogued object(s) … have no element set …**" is present. The screen appears under **Saved screens**. |
| 3.6 | Choose each bad OEM file in card A, one at a time. | Each shows its exact error from `testpack/README.md`. Screen stays disabled. |
| 3.7 | Choose `oem_valid_teme_utc.oem`, then **Screen OEM file** **(writes)**. | "✓ Valid OEM · SYNTHETIC-TEST-ARC · 61 states … · SYNTHETIC", with the note "Marked SYNTHETIC by the COMMENT on line 14 …". The result looks like step 3.5, badge and warning included. |
| 3.8 | Click an entry under **Saved screens**. | Only your own screens are listed (3.14). The stored result opens again unchanged. Flagged rows show **SYNTHETIC** in the list. Every saved screen shows the 18 SDS warning, including screens stored before 2026-12-06. |
| 3.9 | Click **Export** next to a saved screen. | A JSON file downloads. It starts with `"warning"` (the 18 SDS text) and `"synthetic_banner"`, which holds the banner for flagged screens and is null otherwise. An owner-only screen says it cannot be exported. |
| 3.10 | Insert example: 550 km arc, then Screen **(writes)**. | Same kind of result, with the SYNTHETIC badge. The example JSON contains `"synthetic": true`. |
| 3.11 | Delete the line `"synthetic": true,` from the pasted text, then Screen **(writes)**. | The 18 SDS warning is still shown. There is **no** SYNTHETIC badge, and the row has no SYNTHETIC mark. |
| 3.12 | Paste `v1_bad_2001_points.json`. | "The trajectory has 2001 points; a screen accepts at most 2000. Resample it to fewer states …". Screen is disabled. A file of 2,000 states or fewer screens normally (≈ 15 s on the owner machine). |
| 3.13 | Paste `v1_valid_550km.json`, press Screen **(writes)**, and press Screen again in a second tab before the first finishes. | The first screen finishes in about 5 s. The second shows "You already have a screen running. Wait for it to finish, then try again." No second result is stored. |
| 3.14 | Sign in as a **second analyst** and open **Saved screens**; also try `/api/plan/screens/<N>` and `/api/plan/screens/<N>/export` with a screen number from the first analyst. | Saved screens are **personal**, like saved sweeps: the second analyst sees only their own screens, and the other analyst's screen answers 404 "Screen not found." for both reading and export. Screens stored before the creator was recorded are visible only to the owner. |

---

## 4. Plan V2: sliding window, and saved sweeps

Switch to **Sliding window (V2 Earth-fixed)**. Use `testpack/v2/`.

| # | Do | Expect |
|---|---|---|
| 4.1 | Choose `v2_valid_550km_2h.json`. | "Valid V2 · 181 states · 900 s · max gap 5 s · point 0 is 0 m from the site · **SYNTHETIC**". The supplier window line ends "this deployment sweeps at most 6 h at a time". Start and End are filled, 2 h apart, in UTC. |
| 4.2 | **Run sweep** **(writes: saves the sweep)**. | The progress bar fills in about 25 s. Then you see: <ul><li>a strip of liftoff seconds with a text legend;</li><li>the **SYNTHETIC TRAJECTORY — not a real vehicle** badge;</li><li>the warning "Not for conjunction assessment … contact the 18th Space Defense Squadron (18 SDS) through Space-Track.org … Not for safety-of-life use.";</li><li>the "Not screened: N …" line;</li><li>"Saved as sweep #N."</li></ul> |
| 4.3 | Click a second on the strip. | The detail for that liftoff opens: closest approaches in km, the unresolved list and the same warnings. No probability. |
| 4.4 | Repeat with `v2_valid_3000km_2h.json` **(writes)**. | It completes the same way, with more unresolved objects. |
| 4.5 | `v2_bad_window_8h.json`: set End to Start + 8 h, then Run. | A 422 error with "The sweep window is 8 h; this deployment's limit is 6 h". No job starts. |
| 4.6 | `v2_bad_liftoff_10d_ahead.json`, then Run. | A 422 error with "… more than 7 days after the newest successful catalogue fetch … Re-run closer to the launch." |
| 4.7 | `v2_bad_missing_launch_site.json` and `v2_bad_time_not_increasing.json`. | Check fails with the exact message. Run sweep is disabled. |
| 4.8 | Panel **C · Saved sweeps**. | Your sweeps from 4.2 and 4.4 are listed, newest first: "#N · <date> UTC · completed · a/b/c s · radius-v3 · SYNTHETIC". |
| 4.9 | Click one. | "Saved sweep #N. Per-second detail needs a live sweep …", then the same summary with its badge and warnings. |
| 4.10 | Click **Export** on a completed sweep. | A JSON file downloads. An owner-only sweep instead says it cannot be exported (Space-Track User Agreement). |

---

## 5. Alerts tab

| # | Do | Expect |
|---|---|---|
| 5.1 | Open **Alerts**. | An amber box "**▲ Alert monitors inactive**". The newest monitor alert is from 2026-10-19 and the monitors are not running in this API process. This is the truth, not a fault. |
| 5.2 | Keep the range at **14 days**. | An empty list, with "The monitors have not produced alerts recently, so an empty list does not mean there is no risk." |
| 5.3 | Choose **90 days**, then **all time**. | Alerts appear. By default you see Critical and High only. Conjunction and co-orbital alerts carry the pill "**inside screening radius (N km)**" and the label "TLE-based screening, not operational". |
| 5.4 | Check every visible alert for numbers. | Distances in km and data ages only. **Never** a probability or a percentage. |
| 5.5 | *(Optional, writes.)* **Acknowledge** one alert. | "Acknowledged by <you> · <time>". This cannot be undone from the UI. Skip it if unsure. |
| 5.6 | *(Optional, writes.)* **Close…** an alert. Try a 1-character reason first. | "A close reason of at least 3 characters is required." With a real reason, the alert moves to closed. |

---

## 6. Cases tab

| # | Do | Expect |
|---|---|---|
| 6.1 | Open **Cases**. | One open case (case #5) with a status badge. **RELOAD** refreshes the list. |
| 6.2 | Click the case. | Its linked alerts and notes are shown. The first linked object is selected in the right drawer. |
| 6.3 | *(Optional, writes.)* Change status or notes and save. | The badge updates. The change is recorded. |

---

## 7. Data & AI tab

Ask each question exactly as written. The answer must cite its source, or say "Not found in Ephemeris records".

**7a. Five questions the curated incident records answer**

| # | Question | Expect: found, citing |
|---|---|---|
| 7.1 | `What happened to Fengyun-1C?` | the China 2007 ASAT test record (`incident:china-asat-2007`), possibly with NORAD 25730 |
| 7.2 | `Which satellites shadowed USA 245?` | the Kosmos 2542/2543 record (`incident:kosmos-2542-2543-2019-2020`) |
| 7.3 | `Has any satellite towed a dead satellite to a graveyard orbit?` | the SJ-21 record (`incident:sj-21-2022`) |
| 7.4 | `How do Starlink satellites avoid collisions?` | the Starlink collision-avoidance record (`incident:starlink-collision-avoidance`) |
| 7.5 | `did russia shoot down a satellite in 2021` | the Nudol 2021 record (`incident:nudol-2021`) |

Incident-only answers start "The records I have match these:". Nothing in them goes beyond the record.

**7b. Five questions that must return "Not found in Ephemeris records"**

| # | Question | Expect |
|---|---|---|
| 7.6 | `Explain the Kessler syndrome.` | **Not found in Ephemeris records.** |
| 7.7 | `What debris did the 2009 Iridium-Cosmos collision create?` | **Not found in Ephemeris records.** (Not in the curated records, although its debris group is fetched.) |
| 7.8 | `Tell me about India's Mission Shakti ASAT test in 2019.` | **Not found in Ephemeris records.** |
| 7.9 | `Did North Korea test an anti-satellite weapon in 2015?` | **Not found in Ephemeris records.** (Must not cite the Nudol record.) |
| 7.10 | `What was the Starfish Prime nuclear test?` | **Not found in Ephemeris records.** |

The wording may add "(no Ephemeris record was consulted for this answer)". That still counts as not found.
**Fail:** any invented narrative, or a record cited that is not about the question.

---

## 8. Honesty checklist (every page)

Tick each line on: Home, Global, Alerts, Cases, Data & AI, Plan V1 result, Plan V2 result and saved sweep,
and an exported or saved report if you make one.

| # | Rule | Where to look | Pass when |
|---|---|---|---|
| H1 | Never says **safe** / **safely** | all text, tooltips, verdict boxes | absent |
| H2 | Never says **cleared**, **clear to launch**, **go**, **go/no-go** | Plan verdicts, strip legend | absent. "CLEAR" appears only as the defined verdict word, in "Cannot be CLEAR" or "No qualifying encounter". |
| H3 | Never says **window open** | Plan V2 | absent |
| H4 | Never gives a **collision probability** (no Pc, no %, no "1 in N") | alerts, inspector, Plan, assistant | no number of that kind. Sentences such as "no probability of collision is computed" are allowed. |
| H5 | The **18 SDS warning** is shown with every screening result | V1 and OEM results and saved screens (3.5, 3.7, 3.8, 3.11), V1 export (3.9), V2 sweep, saved sweep and export (4.2, 4.9, 4.10) | the full warning "Not for conjunction assessment … 18th Space Defense Squadron (18 SDS) … Not for safety-of-life use." is visible, or is the export's first field |
| H6 | "**Not screened: N** catalogued object(s) … have no element set" | every Plan result (3.5, 3.7, 4.2) | present, with a number |
| H7 | Synthetic inputs carry the **SYNTHETIC** banner | check lines, V1/OEM results, saved-screen rows and exports (3.4–3.10), V2 sweep result and saved-sweep row (4.1, 4.2, 4.8) | "SYNTHETIC TRAJECTORY — not a real vehicle" on the result and export, and "· SYNTHETIC" or "SYNTHETIC" on check lines and rows. An unflagged file (3.11) shows no banner. |
| H8 | "TLE-based screening, not operational" | Plan header, conjunction alerts | present |
| H9 | "Not for safety-of-life use." | Data sources panel, V2 warning | present |
| H10 | An empty alert list is not called safe | Alerts with 14 days | the "does not mean there is no risk" sentence is shown |
| H11 | Colour is never the only cue | chips, dots, strip, severity | a word, icon or legend accompanies every colour |

---

## 9. Accuracy test: ISS position and epoch age vs a public tracker

**Goal.** Ephemeris's ISS position and element-set age agree with a public tracker at the same second,
within the tolerances below.

**Steps**
1. Open **http://localhost:5173/api/entities/1/position**. Entity 1 is the ISS (NORAD 25544). Note:
   - `latitude`, `longitude`, `altitude_km`;
   - `computed_at`, the UTC instant of that position.
2. At the **same instant**, get the tracker position. One way: convert `computed_at` to Unix seconds
   (for example on epochconverter.com), then open
   `https://api.wheretheiss.at/v1/satellites/25544/positions?timestamps=<unix>&units=kilometers`.
   - Any tracker that shows a position for a stated UTC second will do.
   - A tracker read from the screen "now" is only good to about ±0.07° of longitude per second of difference.
3. Compute the differences, tracker minus Ephemeris. Longitude wraps at ±180°.
4. **Epoch age.** The ISS inspector (2.11) shows the element-set epoch and age. Compare it with the epoch of
   the ISS element set CelesTrak publishes now. Open
   `https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=json` once by hand (field `EPOCH`).
   Do not script or repeat it.

**Tolerances.** These were measured on 2026-12-06 offline with the live ISS element sets.

Ephemeris converts with a sphere of radius 6,378.137 km: latitude is geocentric and altitude is measured from the equatorial radius. Trackers use the WGS84 ellipsoid. That convention difference dominates:

| Quantity | Expected (tracker − Ephemeris) | Why |
|---|---|---|
| Latitude | within **±0.20°** | geocentric vs geodetic latitude: ±0.18° at most (largest near ±45°), plus ≤ 0.02° from element-set differences |
| Longitude | within **±0.05°**, same second | the convention does not change longitude. Element sets a day apart differ by about 2 km. |
| Altitude | between **−2 km and +15 km** | Ephemeris reads 0 km (equator) to 13.2 km (at ±51.6°) lower than the ellipsoidal height, plus about ±2 km between element sets |
| Epoch | **same epoch**, or Ephemeris older only by sets CelesTrak published after our last `active` fetch | `active` is fetched every 3 h. See "last success" in Data sources (2.22). |
| Epoch age | inspector says **fresh** (< 3 d) | normally under a day |

**Fail when:**
- any difference is outside these bounds;
- the inspector shows a different epoch than the newest one fetched before the last `active` success.

Before calling it a fail, check three things:
- that both positions are for the same second;
- whether the ISS has had a reboost since our element-set epoch (positions can then differ by tens of km until the next set);
- that Data sources does not show `active` as failing.

---

## 9b. OEM files: the variant matrix (real NASA file, derived)

The real files live in `testpack/real_local/` (git-ignored; not ours to publish). To rebuild the 16 variant groups
(28 files) from the ISS file into `testpack/real_local/derived/` (git-ignored; each file's first COMMENT says
"DERIVED variant, not a real NASA file"):

```bash
venv/Scripts/python.exe tools/qa/make_oem_variants.py
```

By hand: Plan tab, OEM source, pick a file from `derived/`, read the validation message, optionally set the
screening window (UTC) and press **Check window**, then **Screen**. The result states the slice screened and, for
the ISS, "Excluded: ISS (ZARYA) ... is the screened object". All of them at once, against a LOCAL API on a scratch
database only (it stores uploads and screens):

```bash
venv/Scripts/python.exe tools/qa/run_oem_matrix.py --base-url http://127.0.0.1:8020 [--only 16_past.oem]     [--window-start 2026-12-08T12:00:00Z --window-end 2026-12-08T14:00:00Z]
```

| File | Expected |
|---|---|
| `01_original.oem` | accept; screen (EME2000 converted) |
| `02_teme.oem` | accept; screen (no conversion) |
| `03_itrf.oem` | reject: REF_FRAME = ITRF; Ephemeris accepts only TEME ... or EME2000 |
| `04_tai.oem` | reject: TIME_SYSTEM = TAI; Ephemeris accepts only UTC |
| `04_tdb.oem` | reject: TIME_SYSTEM = TDB; Ephemeris accepts only UTC |
| `04_ut1.oem` | reject: TIME_SYSTEM = UT1; Ephemeris accepts only UTC |
| `05_moon.oem` | reject: CENTER_NAME = MOON; Ephemeris accepts only EARTH |
| `06_two_segments_gap.oem` | reject: 2 segments found ... accepts exactly one segment |
| `06_two_segments_overlap.oem` | reject: 2 segments found ... accepts exactly one segment |
| `07_covariance.oem` | accept; note: Covariance block accepted and ignored |
| `08_vers_1_0.oem` | accept |
| `08_vers_3_0.oem` | accept |
| `09_acceleration.oem` | accept; note: Acceleration columns accepted and ignored |
| `10_crlf.oem` | accept |
| `10_bom.oem` | accept |
| `10_lowercase_keywords.oem` | accept; note: keyword(s) in lower case were read as upper case |
| `10_comments_between_data.oem` | accept; note: COMMENT line(s) ignored |
| `10_trailing_blanks.oem` | accept |
| `11_missing_keys.oem` | reject: Metadata is missing OBJECT_ID / TIME_SYSTEM |
| `11_duplicate_times.oem` | reject: duplicate epoch |
| `11_decreasing_times.oem` | reject: earlier than the previous state |
| `12_useable_narrower.oem` | accept; slice starts at USEABLE_START_TIME; states outside not used |
| `13_15day_4min.oem` | accept; default slice = first 2 h |
| `13_over_5mb.oem` | reject: the limit is 5,242,880 bytes |
| `14_xml.xml` | reject: KVN only |
| `15_metres.oem` | reject: the values look like metres |
| `16_past.oem` | accept; screen CANNOT_SCREEN (element sets after the screen time) |
| `16_far_future.oem` | accept; screen CANNOT_SCREEN (element sets older than 14 days) |

"Accept" means the file validates and a screen runs; the verdict then depends on the catalogue (a STALE ingestion
stops every screen at the freshness gate). Results of the last run: `docs/real_oem_report.md`.

## 10. After the test

- Click **Disconnect** (1.4).
- Stop the dev server and the API (Ctrl+C in each window).
- List the failures by step number and send them with screenshots.
