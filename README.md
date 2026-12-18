# Ephemeris

**Screen a launch trajectory against the public satellite catalogue, and be told what could not be checked.**

![Ephemeris demo: globe, ISS inspector, a Plan result with the Excluded line and charts, and a V2 sweep heatmap](docs/demo/ephemeris_demo.gif)

**[Watch the full 2.5-minute demo](https://drive.google.com/file/d/10Wn_f3ZCZErXkZ0LqcUTmtocrYG9sRYp/view?usp=sharing)**

*Clips from a local recording. The heatmap frame is from a synthetic ascent, not a real vehicle.*

Ephemeris is a planning pre-check. It shows tracked objects in Earth orbit on a 3-D globe and screens a supplied
launch trajectory against them, using public element sets from CelesTrak. When the public data cannot support an
answer, the result says so instead of guessing. It is a research project: **not operational, not a collision
probability tool, and not for safety-of-life use.**

## Demo

[![The Ephemeris landing page. Click to watch the demo video.](docs/images/poster.jpg)](https://drive.google.com/file/d/10Wn_f3ZCZErXkZ0LqcUTmtocrYG9sRYp/view?usp=sharing)

[Watch the video](https://drive.google.com/file/d/10Wn_f3ZCZErXkZ0LqcUTmtocrYG9sRYp/view?usp=sharing).
Screen recording of the app running locally; the public deployment is coming.

## Screenshots

| Globe | Object inspector |
|---|---|
| ![Globe with tracked objects and filters](docs/images/globe.jpg) | ![ISS inspector showing where each value came from](docs/images/object-inspector.jpg) |
| **Plan V1 result** | **Plan charts** (NASA ISS ephemeris slice) |
| ![Screening result that lists encounters and why it cannot be CLEAR](docs/images/plan-v1-result.jpg) | ![Altitude, speed and encounter charts](docs/images/plan-charts.jpg) |
| **Plan V2 window sweep** (synthetic ascent) | **Developer page** |
| ![Heatmap of liftoff time against time after liftoff](docs/images/plan-v2-heatmap.jpg) | ![Developer page](docs/images/developer.jpg) |

## What it does

The public build needs no account. Anything you save belongs to your browser only, through a random cookie id.

| Tab | What you can do |
|---|---|
| **Global** | Explore the globe, search by name or NORAD number, filter by object type and data age, and see where each value came from. |
| **Alerts** | Read rule-based alerts (orbit decay, manoeuvre heuristic, close approach). When the monitors are off, old alerts are labelled as historical. |
| **Cases** | Group alerts into a case with notes, and export a report. |
| **Data & AI** | Ask an assistant that answers only from Ephemeris records and a small curated incident set, and otherwise says it found nothing. |
| **Plan** | V1 screens a TEME JSON or CCSDS OEM trajectory at its own time. V2 sweeps every second of a launch window for an Earth-fixed ascent. |

Every screening ends as **Close approach**, **Cannot be CLEAR** or **No qualifying encounter**.

## How the whole system works

Each part below is short and has one diagram. Details live in [FINAL_STATUS.md](docs/FINAL_STATUS.md) and the
[internal notes](docs/internal/).

### 1. The whole system, end to end

Public element sets come in from CelesTrak, are checked and stored, then propagated with SGP4 and compared with
your trajectory. FastAPI serves the result to a React and Vite web app with a three.js globe.

```mermaid
flowchart LR
    A["CelesTrak: element sets and SATCAT"] --> B["Ingestion: fetch, validate, normalise"]
    B --> C[("PostgreSQL with PostGIS")]
    C --> D["SGP4 propagation"]
    E["Your trajectory"] --> F["Screening"]
    D --> F
    F --> G["Verdict and unresolved objects"]
    G --> H["FastAPI"]
    C --> H
    H --> I["React and Vite: globe, Plan, charts"]
```

- The screening radius is at least 75 km and grows where the data is weaker. It is a chosen follow-up gate, not a collision threshold.
- Objects that cannot be bounded (manoeuvring, drag-affected, stale, or needing more than 300 km) are listed as unresolved and block a CLEAR result.

### 2. What happens when you press Screen in Plan V1

The file is checked first, and a bad file never reaches the screen. A stale catalogue gives "Cannot screen" instead
of a verdict.

```mermaid
flowchart TD
    A["Validate the file: TEME JSON or CCSDS OEM, km units, UTC, at most 2000 states"] --> B["Check frame and times"]
    B --> C["EME2000 files are converted to TEME"]
    C --> D["Choose the screening window: JSON at its own time, OEM a stated slice, 2 h by default"]
    D --> E["Freshness gate on the catalogue"]
    E --> F["Propagate the catalogue with SGP4"]
    F --> G["Screen with radius-v3, excluding the screened object itself"]
    G --> H{"Verdict, checked in this order"}
    H -->|"approach inside the radius"| I["CLOSE_APPROACH"]
    H -->|"an in-band object is unresolved"| J["CANNOT_SCREEN"]
    H -->|"nothing inside, nothing unresolved"| K["CLEAR: no qualifying encounter"]
    I --> L["Warnings: 18 SDS, Not screened N, SYNTHETIC if flagged"]
    J --> L
    K --> L
```

The catalogue freshness check runs before anything else. Screenshot of a V1 screen of NASA's public ISS ephemeris
(2 h window from 2026-12-13 20:00 UTC) against the catalogue as loaded that day:

![Catalogue freshness shown first: 13,100 objects reach the altitude band, 12,229 have no element set](docs/images/plan-freshness.jpg)

*Freshness panel of a V1 screen: counts of objects by element-set age, and the objects with no element set (not screened). Data: NASA ISS ephemeris slice, local catalogue of 2026-12-13.*

The result states what it excluded, so the list can be checked:

![Data-quality notes naming the ISS modules and docked vehicles that were excluded](docs/images/plan-excluded.jpg)

*The "Excluded" line and the screened slice (721 states, 10 s grid). Data: the same NASA ISS ephemeris slice.*

The verdict, the screening radius and the reasons it cannot be CLEAR:

![V1 result with a close approach inside the radius and the Cannot be CLEAR banner](docs/images/plan-v1-result.jpg)

*A V1 result: closest approach inside the screening radius and the unresolved objects that block CLEAR. Data: NASA ISS ephemeris slice, catalogue of 2026-12-13.*

The result also draws charts from the same screen:

![Ground track with numbered encounter markers over a world map](docs/images/plan-ground-track.jpg)

*Ground track of the screened slice, each encounter numbered. Data: NASA ISS ephemeris slice.*

![Altitude, speed and encounter miss-distance charts](docs/images/plan-charts.jpg)

*Altitude, speed and miss distance against time. Data: NASA ISS ephemeris slice.*

### 3. V2: sliding-window sweeps

V2 takes an ascent trajectory flown relative to the launch site (Earth-fixed) and tries every whole second of liftoff
inside a window you choose. Each liftoff second is rotated into the catalogue frame and tested against the
catalogue.

```mermaid
flowchart TD
    A["Earth-fixed ascent file and a launch window"] --> B{"Window within the deployment limit?"}
    B -->|"no"| X["Refused: 422"]
    B -->|"yes"| C{"Free slot?"}
    C -->|"one sweep already running and one queued"| Y["Refused"]
    C -->|"yes"| D["Queued: one sweep runs at a time"]
    D --> E["2 worker processes test every liftoff second"]
    E --> F["Closest approach per liftoff second and object"]
    F --> G["Heatmap: liftoff time against time after liftoff"]
```

- One sweep runs for the whole server and one waits; a third request is refused. Each browser may have one running or queued sweep, and at most 6 started per hour.
- The window limit is set per deployment: 6 h by default, 4 h when the deployment is marked public. A longer window is refused with a plain message.
- A sweep that runs longer than 300 s is stopped and no partial result is kept.
- The 2 workers match the planned 2-core VM.

![Heatmap of liftoff time against time after liftoff, with hatched cells inside the radius](docs/images/plan-v2-heatmap.jpg)

*V2 heatmap: each cell is the closest sampled approach for a 6 s liftoff bin and a 15 s flight bin. Data: a synthetic ascent, not a real vehicle.*

### 4. The verdict and honesty rules

These rules are checked by a permanent test (`tests/test_honesty_lint.py`) over the API text, the frontend and generated PDFs.

| Rule | What it means |
|---|---|
| Words never used | "safe", "cleared", "go/no-go", "window open", and any collision probability value |
| The only verdicts | Close approach, Cannot be CLEAR, No qualifying encounter |
| 18 SDS warning | Shown with every screening result, saved screen and export: not for conjunction assessment, contact the 18th Space Defense Squadron, not for safety-of-life use |
| "Not screened: N" | Every Plan result counts the catalogued objects that have no element set and so were not part of the result |
| SYNTHETIC banner | A file flagged synthetic carries "SYNTHETIC TRAJECTORY, not a real vehicle" on the result, the saved row and the export |
| Unresolved reasons | Each unresolved object has a reason: element set older than 14 days, manoeuvring or drag-affected, radius would exceed 300 km, or epoch after the screen. Any of them blocks CLEAR |
| Empty alerts | An empty alert list is never called safe |
| Colour | Never the only cue; a word or hatch pattern always accompanies it |

### 5. Ingestion and the scheduler

A separate one-shot process fetches data; the API never calls CelesTrak. Each run makes at most one request.

```mermaid
flowchart TD
    A["Timer every 30 minutes"] --> B{"Switches on and not halted?"}
    B -->|"no"| Z["Do nothing"]
    B -->|"yes"| C["Pick one due job"]
    C --> D["active group: every 3 h"]
    C --> E["3 debris groups, planet and SATCAT: every 24 h"]
    C --> F["15 per-launch feeds: every 72 h each"]
    D --> G["Fetch, validate, normalise, store"]
    E --> G
    F --> G
    G --> H{"HTTP 403 or 429?"}
    H -->|"yes"| I["Stop and halt until the owner clears it"]
    H -->|"no"| J["Record the run in the ledger"]
    J --> K["Freshness gate: a stale catalogue gives Cannot screen"]
```

- The active group is never fetched sooner than 2 hours after its last attempt.
- On the per-launch feeds any 403 halts the scheduler. On group feeds, CelesTrak's "not updated" 403 is normal and is not a halt.
- Both the environment switch and the database switch default to off.

![Data sources panel listing each feed, its last success and the scheduler state](docs/images/data-sources.jpg)

*The Data sources panel: feed freshness, scheduler state and NASA imagery credits. Data: the local database as captured on 2026-11-27.*

### 6. Alerts and monitors

Alerts come from two rule-based checks, an anomaly check (orbit decay, manoeuvre heuristic) and a conjunction check.
They run as a separate one-shot process, never inside the API, and are **off by default**.

```mermaid
flowchart LR
    A["Timer"] --> B{"Env switch and database switch both on?"}
    B -->|"no"| C["Exit, nothing written"]
    B -->|"yes"| D["Run due jobs: anomaly every 12 h, conjunction every 6 h"]
    D --> E["Alerts and a monitor_runs row"]
    E --> F["Alerts tab"]
    C --> G["Alerts tab: monitors inactive, older alerts labelled historical"]
```

An empty Alerts list therefore usually means the monitors have not run, not that nothing is there. The tab says so
and labels old alerts as historical.

![Alerts tab with the monitors-inactive banner and alerts marked as historical](docs/images/alerts-historical.jpg)

*The Alerts tab with the "Alert monitors inactive" banner. Data: the local database, newest alert 2026-10-19.*

### 7. Open access and privacy

```mermaid
flowchart LR
    A["Browser"] --> B["Random id cookie, HttpOnly, up to 180 days"]
    B --> C["Server keeps a one-way hash of the id"]
    C --> D["Your saved Plan items, cases and alert marks"]
    D --> E["Visible only to this browser"]
```

- There are no accounts, sign-in, analytics or advertising.
- The id is 128 random bits and holds no personal data. The server stores only a hash of it, next to your saved Plan items, cases and your own alert acknowledge and close marks.
- Clear your cookies and those items can no longer be reached from your browser.
- Per-IP, per-browser and global limits apply to anonymous use.
- Space-Track data is never included and is refused on the public build.

### 8. Planned deployment (planned, not live yet)

**Nothing below is running.** No Oracle VM exists, and the full Docker stack has not been run as a whole.

```mermaid
flowchart LR
    A["Visitor"] --> B["Caddy: automatic HTTPS"]
    B --> C["Docker: web and FastAPI"]
    C --> D[("PostgreSQL with PostGIS")]
    E["Scheduler timer"] --> D
    subgraph VM["Oracle Always Free Arm VM: 2 OCPU, 12 GB (planned)"]
        B
        C
        D
        E
    end
```

The plan, with the go-live order and checks, is in [DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md).

## Honest limits

From [FINAL_STATUS.md](docs/FINAL_STATUS.md):

- Accuracy has been checked on **one object, the ISS**, against one NASA ephemeris file. It is a sanity check, not a calibration.
- **Most low-orbit screens end as "Cannot be CLEAR"**, because thousands of objects cannot be bounded with public data.
- Public element sets are good to roughly kilometre level near epoch and worse with age. That is not enough for conjunction assessment; operators should go to the 18th Space Defense Squadron.
- The alert monitors are currently off, so no alerts does not mean no risk.
- It is not deployed yet, and the production stack has not been run as a whole.
- The assistant's live language-model path has not been tested.

## How this differs from an operational launch screening (COLA)

Ephemeris is a planning pre-check. It is not a replacement for an operational launch screening, and nothing here
should be used as one.

- **Public elements, not operator ephemerides.** It uses public element sets from CelesTrak. Operators' own ephemerides are not used.
- **No covariance and no collision probability.** It never computes one. The screening radius is a chosen gate for follow-up, not a collision threshold.
- **It cannot say a window is open.** It never reports a launch window as safe, cleared or open.
- **Validated on one object only.** Accuracy was checked on the ISS against one NASA ephemeris file. That is a sanity check, not a calibration.
- **Most LEO windows end as "Cannot be CLEAR".** Thousands of objects cannot be bounded with public data, so that is the common, honest answer.
- **For a real conjunction assessment, contact the 18th Space Defense Squadron** (18 SDS) through Space-Track.org.

## Results

| Check | Result | Source |
|---|---|---|
| ISS position error vs NASA (99th percentile) | 1.9 km or less up to 2 days; 3.6 km at 2 to 3 days; 31 km at 5 to 7 days; 162 km at 7 to 14 days | [accuracy report](docs/accuracy_iss_report.md) |
| EME2000 to TEME conversion in low orbit | agrees to 1 to 2 m | [status](docs/FINAL_STATUS.md) |
| Variants derived from real OEM files | 28 of 28 behave as stated | [OEM report](docs/real_oem_report.md) |
| Offline tests in `tests/` | 797 pass | [work log](docs/internal/PLAN_AND_STATE.md) |

## Run it locally

You need Docker, Python 3.13, Node 20.19+ or 22.12+, and Git. Commands are for Windows PowerShell; on Linux or
macOS use `venv/bin/python`.

1. Create a `.env` file in the repository root:

   ```
   DATABASE_URL=postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris
   EPHEMERIS_ALLOW_DEV_JWT_SECRET=1
   ```

   The second line is for local development only.

2. Start the database, install, and create the tables:

   ```powershell
   docker compose up -d db
   python -m venv venv
   venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   venv\Scripts\python.exe -m deploy.migrate up --database-url postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris
   ```

3. Load some public data. Please respect CelesTrak's limits and do not re-fetch the same group within two hours.

   ```powershell
   venv\Scripts\python.exe -m pipeline.run --group active
   ```

4. Start the API and the web app, then open http://127.0.0.1:5173:

   ```powershell
   cd frontend
   npm install
   npm run start:open
   ```

A new database holds only what you loaded, so screening may report that it cannot screen.

**Tests**, from the repository root:

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -t .
cd frontend; npm run build
```

The wider runner, `tools\run_tests.py`, also runs older suites kept outside `tests/` (825 tests in total); two of them currently fail, one in the manoeuvre provenance suite and one in `backend/plan/test_provided_trajectory.py`.

## Repository layout

| Folder | Contents |
|---|---|
| `backend/` | FastAPI app and screening code |
| `frontend/` | React and three.js app |
| `pipeline/`, `ingestion/` | Data fetching, normalising and scheduling |
| `db/` | Schema and migrations |
| `deploy/` | Docker, Caddy, backup and deployment scripts |
| `tests/`, `testpack/`, `tools/` | Tests, synthetic trajectory inputs, utilities |
| `docs/` | [Documentation index](docs/README.md) |

## Data sources and terms

- Orbital data comes from [CelesTrak](https://celestrak.org/) public feeds; follow its usage rules.
- NASA's public ephemeris files were used for testing. They are not included here.
- **No Space-Track data is in this repository.**
- Earth imagery is from NASA. Sources and licences for every image are in [image_credits.md](docs/image_credits.md).

## Built with AI assistance

Built by Uday Kiran, with Claude Code assisting with implementation.

## Author

**Uday Kiran**: [Portfolio](https://uday-kiran-tau.vercel.app/) · [GitHub](https://github.com/Udaykiran1111) · [LinkedIn](https://www.linkedin.com/in/uday-kiran-vattikuti/)

Independent project, not affiliated with any space agency or operator.

## Licence

Code is released under the [MIT licence](LICENSE). The logo, the portrait and other images keep the terms listed
in [image_credits.md](docs/image_credits.md).
