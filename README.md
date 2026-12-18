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

## How it works

```mermaid
flowchart LR
    C[CelesTrak<br/>OMM and SATCAT] --> P[Ingestion pipeline<br/>fetch, validate, normalise]
    P --> D[(PostgreSQL<br/>PostGIS)]
    D --> S[SGP4<br/>propagation]
    T[Your trajectory] --> X[Screening]
    S --> X
    X --> V[Verdict and<br/>unresolved objects]
    V --> A[FastAPI]
    D --> A
    A --> F[React + Vite<br/>three.js globe]
```

- A staged pipeline fetches public element sets, checks them and records where each one came from.
- SGP4 propagates each element set to the times being screened.
- The screening radius is at least 75 km and grows where the data is weaker. It is a chosen follow-up gate, not a collision threshold.
- Objects that cannot be bounded (manoeuvring, drag-affected, stale, or needing more than 300 km) are listed as unresolved and block a CLEAR result.
- OEM files in EME2000 are converted to TEME before screening.
- FastAPI serves the results; the React frontend draws the globe and charts.

## Honest limits

From [FINAL_STATUS.md](docs/FINAL_STATUS.md):

- Accuracy has been checked on **one object, the ISS**, against one NASA ephemeris file. It is a sanity check, not a calibration.
- **Most low-orbit screens end as "Cannot be CLEAR"**, because thousands of objects cannot be bounded with public data.
- Public element sets are good to roughly kilometre level near epoch and worse with age. That is not enough for conjunction assessment; operators should go to the 18th Space Defense Squadron.
- The alert monitors are currently off, so no alerts does not mean no risk.
- It is not deployed yet, and the production stack has not been run as a whole.
- The assistant's live language-model path has not been tested.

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

The wider runner, `tools\run_tests.py`, also runs older suites kept outside `tests/`; two tests there currently fail.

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
