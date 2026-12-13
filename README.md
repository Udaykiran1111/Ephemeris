# Ephemeris

## Demo

[![Ephemeris demo: click for the silent video](docs/demo/ephemeris_demo_poster.png)](docs/demo/ephemeris_demo.mp4)

A silent screen recording of a local run, about two and a half minutes. How to re-record: [docs/demo/README.md](docs/demo/README.md).

Orbital-awareness research prototype: a FastAPI API (`backend/`), a staged CelesTrak ingestion pipeline
and scheduler (`pipeline/`), and a React + three.js frontend (`frontend/`). Not for safety-of-life use.

Plans, decisions and current state: `docs/PLAN_AND_STATE.md`. Scheduler: `docs/scheduler.md`.
Landing performance budget: `docs/perf_budget.md`.

## Local development

```
# API on 127.0.0.1:8000 (never with background jobs or demo seeding during development)
ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false venv/Scripts/python.exe -m uvicorn backend.main:app --port 8000

# frontend on http://localhost:5173
cd frontend && npm run dev
```

### API base URL

The frontend calls the API at the **relative path `/api`** by default (`frontend/src/lib/apiBase.ts`).

- **Dev server and `vite preview`:** `frontend/vite.config.ts` proxies `/api/*` to `http://127.0.0.1:8000`
  and strips the `/api` prefix. Nothing needs to be set.
- **Deployment:** the web server in front of the built `frontend/dist` must forward `/api/*` to the API
  the same way. Leave `VITE_API_URL` unset for production builds.
- **Optional local override:** `VITE_API_URL` sends calls straight to an API host instead (cross-origin;
  the API's CORS policy allows it). The local value is `VITE_API_URL=http://localhost:8000`. Put it in
  `frontend/.env.development.local` (git-ignored, read by `npm run dev` only), never in `frontend/.env`,
  which `npm run build` also reads.

## Tests

```
ENABLE_BACKGROUND_JOBS=false SEED_DEMO_DATA=false venv/Scripts/python.exe -m unittest discover -s tests -t .
cd frontend && npm run build
```
