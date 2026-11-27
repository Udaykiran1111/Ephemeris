/**
 * The one API base for the whole frontend.
 *
 * Default: the relative path `/api`, served by the same origin as the app. In development the Vite dev
 * server (and `vite preview`) proxies `/api/*` to the API on 127.0.0.1:8000 (see vite.config.ts); in a
 * deployment the web server does the same. `VITE_API_URL` is an optional override for local development
 * only (for example `VITE_API_URL=http://localhost:8000` in `frontend/.env.development.local`); a
 * production build should leave it unset.
 */
const override = (import.meta.env.VITE_API_URL ?? "").trim();

export const API_BASE: string = (override || "/api").replace(/\/+$/, "");
