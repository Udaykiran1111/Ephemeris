import BrandMark from "../components/BrandMark";
import { OPEN_ACCESS } from "../lib/authMode";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ApodItem,
  CatalogCounts,
  fetchApod,
  fetchCatalogCounts,
  fetchIngestionStatus,
  fetchSpaceNews,
  fetchUpcomingLaunches,
  IngestionStatus,
  SpaceNewsItem,
  subscribeToLaunches,
  UpcomingLaunch,
} from "../api";
import Countdown from "../components/Countdown";
import HeroGlobe, { HeroStatus, prefersReducedMotion } from "../components/HeroGlobe";
import { OBJECT_COLORS, WHITE_DOT_OUTLINE } from "../lib/objectColors";
import "./landing.css";

/**
 * Landing page (Step 12). Layout: full-viewport hero with our own live globe, transparent top bar,
 * full-screen scroll-snap sections, outlined buttons. All copy is ours. Images: NASA Earth textures
 * (public domain) and, when NASA marks it public domain, the APOD picture; credits in
 * docs/image_credits.md. No third-party photos, logos or text.
 *
 * Polling (docs/internal/perf_budget.md): hero positions every 30 s while visible (HeroGlobe); counts and
 * ingestion status every 5 min; launches, news and APOD once per visit (server-cached endpoints).
 */
export const STATS_REFRESH_MS = 5 * 60_000;

function ago(iso: string | null): string {
  if (!iso) return "never";
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
  if (h < 48) return `${h.toFixed(1)} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

function fmt(n: number | undefined): string {
  return typeof n === "number" ? n.toLocaleString() : "—";
}

function NotifyButton() {
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sent" | "error">("idle");
  const [message, setMessage] = useState("Could not subscribe.");
  if (state === "sent") return <span className="lp-note">Check your email to confirm.</span>;
  if (!open) return <button className="lp-btn lp-btn--small" onClick={() => setOpen(true)}>Notify me</button>;
  return (
    <form className="lp-notify" onSubmit={(e) => { e.preventDefault(); subscribeToLaunches(email, "all").then(() => setState("sent")).catch((err) => { setMessage(err instanceof Error && err.message !== "Subscription failed" ? err.message : "Could not subscribe."); setState("error"); }); }}>
      <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" required placeholder="you@example.com" aria-label="Email for launch notifications" />
      <button className="lp-btn lp-btn--small" type="submit">Go</button>
      {state === "error" && <span className="lp-note">{message}</span>}
    </form>
  );
}

export default function Home() {
  const [hero, setHero] = useState<HeroStatus>({ objects: 0, positionsAt: null, texture: "none" });
  const [counts, setCounts] = useState<CatalogCounts | null>(null);
  const [ingestion, setIngestion] = useState<IngestionStatus | null>(null);
  const [launches, setLaunches] = useState<UpcomingLaunch[]>([]);
  const [news, setNews] = useState<SpaceNewsItem[]>([]);
  const [apod, setApod] = useState<ApodItem | null>(null);

  useEffect(() => {
    const loadStats = () => {
      fetchCatalogCounts().then(setCounts).catch(() => setCounts(null));
      fetchIngestionStatus().then(setIngestion).catch(() => setIngestion(null));
    };
    loadStats();
    const id = window.setInterval(() => { if (!document.hidden) loadStats(); }, STATS_REFRESH_MS);
    fetchUpcomingLaunches(6).then(setLaunches).catch(() => setLaunches([]));
    fetchSpaceNews(6).then(setNews).catch(() => setNews([]));
    fetchApod().then(setApod).catch(() => setApod(null));
    return () => window.clearInterval(id);
  }, []);

  const inOrbit = counts?.tiers.in_orbit;
  const active = counts?.tiers.active;
  const showNews = news.length > 0 || !!apod;
  const apodImage = apod && apod.media_type === "image" && apod.public_domain ? apod.url : null;

  return (
    <div className={`lp-root${prefersReducedMotion() ? " lp-root--still" : ""}`}>
      <nav className="lp-bar" aria-label="Main">
        <Link to="/" className="lp-brand" aria-label="Ephemeris home">
          <BrandMark height={17} />
        </Link>
        <div className="lp-bar__links">
          {showNews && <a href="#news">News</a>}
          {launches.length > 0 && <a href="#launches">Launches</a>}
          <Link to="/developer">Developer</Link>
          {OPEN_ACCESS ? <Link to="/app">Open the workspace</Link> : <a href="#access">Request access</a>}
        </div>
      </nav>

      {/* 1 — Hero: our own live globe */}
      <section className="lp-section lp-hero" aria-label="Ephemeris">
        <HeroGlobe onStatus={setHero} />
        <div className="lp-hero__veil" />
        <div className="lp-hero__copy">
          <p className="lp-eyebrow">Public orbital data · live</p>
          <h1>Every tracked object. One honest picture.</h1>
          <p className="lp-lede">
            Ephemeris propagates the public satellite catalogue to the present moment, says how fresh each element
            set is, and screens trajectories against it, stating plainly what it cannot see.
          </p>
          <div className="lp-actions">
            <Link to="/explore" className="lp-btn">Open the live globe</Link>
            {OPEN_ACCESS
              ? <Link to="/app" className="lp-btn lp-btn--ghost">Open the workspace</Link>
              : <a href="#access" className="lp-btn lp-btn--ghost">Request access</a>}
          </div>
          <p className="lp-note">
            A planning pre-check on public TLE data: not operational, no collision probability, not for
            safety-of-life use. <Link to="/scope">What this is and isn't</Link>
          </p>
        </div>
        <p className="lp-hero__caption" aria-live="polite">
          {hero.objects > 0
            ? <>
                Live · {hero.objects.toLocaleString()}
                {active && active.total > hero.objects ? ` of ${active.total.toLocaleString()}` : ""} active payloads shown
                {" "}· positions {hero.positionsAt?.slice(11, 16)} UTC
                {/* Legend: the dot colour is never the only cue (lib/objectColors.ts). */}
                <span className="lp-legend">
                  {" "}· <i className="lp-legend__dot" style={{ background: OBJECT_COLORS.payload, boxShadow: WHITE_DOT_OUTLINE.css }} aria-hidden="true" />
                  white dot = active payload
                </span>
              </>
            : "Loading live positions…"}
          <span> · Earth: NASA Blue Marble / Black Marble</span>
        </p>
      </section>

      {/* 2 — Live numbers */}
      <section className="lp-section lp-numbers" aria-label="Live numbers">
        <div className="lp-wrap">
          <p className="lp-eyebrow">The catalogue right now</p>
          <div className="lp-stats">
            <div><span className="lp-stat">{fmt(inOrbit?.total)}</span><span className="lp-stat__label">objects in orbit</span></div>
            <div><span className="lp-stat">{fmt(inOrbit?.with_current_elements)}</span><span className="lp-stat__label">with element sets ≤ 3 days old</span></div>
            <div><span className="lp-stat">{fmt(active?.total)}</span><span className="lp-stat__label">active payloads</span></div>
            <div>
              <span className={`lp-stat lp-stat--state lp-state-${(ingestion?.state ?? "unknown").toLowerCase()}`}>
                {ingestion ? ingestion.label : "Status unavailable"}
              </span>
              <span className="lp-stat__label">last catalogue update {ingestion ? ago(ingestion.last_success_at) : "—"}</span>
            </div>
          </div>
          <p className="lp-note">
            Counts from the catalogue-count service; “current” means the newest usable element set is at most 3 days old.
            Source: public CelesTrak element sets and SATCAT.
          </p>
        </div>
      </section>

      {/* 3 — Next launches (hidden when there are none) */}
      {launches.length > 0 && (
        <section id="launches" className="lp-section" aria-label="Next launches">
          <div className="lp-wrap">
            <p className="lp-eyebrow">Next launches</p>
            <h2>Coming up</h2>
            <ul className="lp-launches">
              {launches.map((l) => (
                <li key={l.id}>
                  <div>
                    <h3>{l.name}</h3>
                    <p>{[l.provider, l.vehicle, l.pad_location].filter(Boolean).join(" · ")}</p>
                  </div>
                  <div className="lp-launches__time"><Countdown net={l.net} /></div>
                  <NotifyButton />
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {/* 4 — News and NASA picture of the day (each hidden when unavailable) */}
      {showNews && (
        <section id="news" className="lp-section" aria-label="News">
          <div className={`lp-wrap lp-news${apod && news.length > 0 ? "" : " lp-news--single"}`}>
            {news.length > 0 && (
              <div>
                <p className="lp-eyebrow">Spaceflight news</p>
                <ul className="lp-headlines">
                  {news.map((n) => (
                    <li key={n.id}>
                      <a href={n.url} target="_blank" rel="noopener noreferrer">
                        <span className="lp-headlines__site">{n.news_site}</span>
                        <span className="lp-headlines__title">{n.title}</span>
                      </a>
                    </li>
                  ))}
                </ul>
                <p className="lp-note">Headlines via the Spaceflight News API; articles belong to their publishers.</p>
              </div>
            )}
            {apod && (
              <figure className="lp-apod">
                {apodImage && <img src={apodImage} alt={apod.title} loading="lazy" decoding="async" />}
                <figcaption>
                  <p className="lp-eyebrow">NASA picture of the day · {apod.date}</p>
                  <h3>{apod.title}</h3>
                  {!apodImage && (
                    <p className="lp-note">
                      Today’s picture is not public domain{apod.copyright ? ` (© ${apod.copyright})` : ""}, so it is not shown here.{" "}
                      <a href={`https://apod.nasa.gov/apod/ap${(apod.date ?? "").replace(/-/g, "").slice(2)}.html`} target="_blank" rel="noopener noreferrer">View it on apod.nasa.gov</a>
                    </p>
                  )}
                  {apodImage && <p className="lp-note">Image: NASA (public domain), via the Astronomy Picture of the Day API.</p>}
                </figcaption>
              </figure>
            )}
          </div>
        </section>
      )}

      {/* 5 — What this is / what it is not */}
      <section className="lp-section" aria-label="What Ephemeris is">
        <div className="lp-wrap">
          <p className="lp-eyebrow">Straight answers</p>
          <h2>What this is, and what it is not</h2>
          <div className="lp-isnot">
            <div>
              <h3>It is</h3>
              <ul>
                <li>A live view of the public catalogue, propagated from published element sets (SGP4).</li>
                <li>Screening of supplied TEME trajectories at their reference epoch, with the catalogue’s freshness shown first.</li>
                <li>Alerts for orbit decay and close approaches, each tied to the rule that raised it.</li>
                <li>Explicit about gaps: stale or missing data blocks a “clear” result instead of hiding it.</li>
              </ul>
            </div>
            <div>
              <h3>It is not</h3>
              <ul>
                <li>An operational conjunction-assessment or collision-avoidance service.</li>
                <li>A source of collision probabilities — there is no covariance in public element sets.</li>
                <li>Complete: objects without recent public element sets cannot be screened.</li>
                <li>A validated maneuver detector — that rule is experimental.</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* 6 — Request access */}
      <section id="access" className="lp-section lp-access" aria-label="Request access">
        <div className="lp-wrap">
          <p className="lp-eyebrow">Analyst workspace</p>
          <h2>{OPEN_ACCESS ? "Open the workspace" : "Request access"}</h2>
          <p className="lp-lede">
            {OPEN_ACCESS
              ? "The workspace adds alerts, cases, the assistant and trajectory screening. No account is needed: what you save is kept for this browser only."
              : "The workspace adds alerts, cases, the assistant and trajectory screening. Access is by invitation while Ephemeris is in development."}
          </p>
          <div className="lp-actions">
            {OPEN_ACCESS ? (
              <>
                <Link to="/app" className="lp-btn">Open the workspace</Link>
                <Link to="/developer" className="lp-btn lp-btn--ghost">Who builds Ephemeris</Link>
              </>
            ) : (
              <>
                <Link to="/login" className="lp-btn">Request access</Link>
                <Link to="/explore" className="lp-btn lp-btn--ghost">Explore without an account</Link>
              </>
            )}
          </div>
        </div>
        <footer className="lp-footer">
          <span>Ephemeris · built on public orbital data · screening, not operational · built by <Link to="/developer">Uday Kiran</Link></span>
          <span>Earth imagery: NASA Earth Observatory (Blue Marble: Next Generation; Black Marble 2016)</span>
          <span className="lp-footer__links"><Link to="/about">About</Link><Link to="/scope">What this is and isn't</Link><Link to="/docs">Docs</Link><Link to="/status">Status</Link><Link to="/terms">Terms</Link><Link to="/privacy">Privacy</Link><Link to="/developer">Developer</Link></span>
        </footer>
      </section>
    </div>
  );
}
