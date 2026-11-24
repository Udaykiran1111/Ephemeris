import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchSpaceNews, fetchApod, fetchUpcomingLaunches, subscribeToLaunches, SpaceNewsItem, ApodItem, UpcomingLaunch } from "../api";
import Countdown from "../components/Countdown";

const SECTION_BACKDROPS = [
  "https://images.unsplash.com/photo-1517976547714-720226b864c1?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1516849841032-87cbac4d88f7?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1444703686981-a3abbc4d4fe3?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1457369804613-52c61a468e7d?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1451187580459-43490279c0fa?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1462331940025-496dfbfc7564?auto=format&fit=crop&w=2400&q=90",
  "https://images.unsplash.com/photo-1454789548928-9efd52dc4031?auto=format&fit=crop&w=2400&q=90",
];

function NotifyButton({ launchName }: { launchName: string }) {
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState<"idle" | "sent" | "error">("idle");
  async function handleSubscribe() {
    try { await subscribeToLaunches(email, "all"); setStatus("sent"); } catch { setStatus("error"); }
  }
  if (!open) return <button onClick={() => setOpen(true)} className="home-link">Notify me &rarr;</button>;
  if (status === "sent") return <div className="text-sm mt-2">Check your email to confirm.</div>;
  return <div className="flex gap-2 mt-2"><input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@email.com" className="home-input" /><button onClick={handleSubscribe} className="home-button home-button--small">Go</button></div>;
}

function SpaceSection({ image, side = "left", id, children }: { image: string; side?: "left" | "right"; id?: string; children: React.ReactNode }) {
  return <section id={id} className="orbit-section" style={{ backgroundImage: "url(" + image + ")" }}><div className="orbit-section__veil" /><div className={"orbit-section__content orbit-section__content--" + side}>{children}</div></section>;
}

export default function Home() {
  const [news, setNews] = useState<SpaceNewsItem[]>([]);
  const [apod, setApod] = useState<ApodItem | null>(null);
  const [launches, setLaunches] = useState<UpcomingLaunch[]>([]);
  const [loadingNews, setLoadingNews] = useState(true);
  const [loadingLaunches, setLoadingLaunches] = useState(true);
  const [retryCount, setRetryCount] = useState(0);


  useEffect(() => {
    fetchSpaceNews(6).then(setNews).catch(() => setNews([])).finally(() => setLoadingNews(false));
    fetchApod().then(setApod).catch(() => setApod(null));
    fetchUpcomingLaunches(6).then(setLaunches).catch(() => setLaunches([])).finally(() => setLoadingLaunches(false));
  }, []);

  const imageAt = (offset: number) => SECTION_BACKDROPS[offset];
  const heroImage = imageAt(0);

  return <main className="home-page bg-ink text-white min-h-screen">
    <nav className="home-nav"><Link to="/" className="home-brand" aria-label="Ephemeris home"><img src="/logo2-mark.png" alt="" className="home-brand__mark" /><img src="/name1.png" alt="Ephemeris" /></Link><div className="home-nav__links"><a href="#news">News</a><a href="#launches">Launches</a><Link to="/login">Request access</Link></div></nav>

    <section className="home-hero">
      <img src={heroImage} alt="" className="home-hero__media" />
      <div className="home-hero__veil" /><div className="home-hero__copy"><p className="home-eyebrow">Orbital intelligence / live</p><h1>SEE WHAT&apos;S<br />ACTUALLY IN ORBIT.</h1><p className="home-lede">Real satellites and debris, tracked in true-to-life 3D. Investigate change with literal, traceable thresholds.</p><Link to="/explore" className="home-button">Explore space <span>&rarr;</span></Link></div><div className="home-hero__meta">SCROLL TO EXPLORE <span>&darr;</span></div>
    </section>

    <SpaceSection image={imageAt(1)}><div className="max-w-xl"><p className="home-eyebrow">The platform</p><h2>ORBITAL AWARENESS,<br />WITHOUT THE GUESSWORK.</h2><p className="home-lede">A single operational view for live tracking, anomaly review, and auditable investigation.</p></div><div className="capability-grid">{[["01", "Live tracking", "Every tracked object, positioned in real time via public orbital data."], ["02", "Anomaly detection", "Decay and close approaches, each tied to its trigger. Maneuver detection is experimental."], ["03", "Investigation workflow", "Turn any alert into a documented, audit-logged case."], ["04", "AI assistant", "Answers grounded only in real query results and retrieved incidents."]].map(([number, title, body]) => <article key={title} className="capability-card"><span>{number}</span><h3>{title}</h3><p>{body}</p></article>)}</div></SpaceSection>

    <SpaceSection image={imageAt(2)} side="right" id="news"><div className="story-panel"><p className="home-eyebrow">Latest signal</p><h2>SPACE NEWS</h2><div className="news-grid">{loadingNews ? <div className="text-sm text-white/70">Loading live headlines...</div> : news.length === 0 ? <div className="text-sm text-white/70">No space news found.</div> : news.map((item) => <a key={item.id} href={item.url} target="_blank" rel="noreferrer" className="news-card">{item.image_url && <img src={item.image_url} alt="" />}<div><p>{item.news_site}</p><h3>{item.title}</h3><span>Read story &rarr;</span></div></a>)}</div></div></SpaceSection>

    <SpaceSection image={imageAt(3)} id="launches"><div className="story-panel story-panel--wide"><p className="home-eyebrow">Launch window</p><h2>UPCOMING LAUNCHES</h2><div className="launch-list">{loadingLaunches ? <div className="py-6 text-white/70">Loading launch schedule...</div> : launches.length === 0 ? <div className="py-6 text-white/70">No upcoming space launches synced yet.</div> : launches.map((launch) => <article key={launch.id} className="launch-row"><div><h3>{launch.name}</h3><p>{launch.provider} - {launch.vehicle} - {launch.pad_location}</p></div><div className="launch-row__time"><Countdown net={launch.net} /><NotifyButton launchName={launch.name} /></div></article>)}</div></div></SpaceSection>

    <SpaceSection image={imageAt(4)} side="right"><div className="story-panel story-panel--media"><p className="home-eyebrow">Live observation</p><h2>FROM THE INTERNATIONAL SPACE STATION</h2><p className="home-lede">A live video view from the ISS, alongside real-time orbital operations.</p><div className="iss-frame"><iframe key={retryCount} src="https://www.youtube-nocookie.com/embed/live_stream?channel=UCXHStL1v2mE-M568G15yq-g&autoplay=1&mute=1" title="ISS live orbit feed" allow="autoplay; encrypted-media" allowFullScreen /><button onClick={() => setRetryCount((previous) => previous + 1)} className="home-button home-button--small">Retry feed</button></div></div></SpaceSection>

    {apod && <SpaceSection image={imageAt(5)}><div className="story-panel story-panel--wide apod-panel">{apod.media_type === "image" && <img src={apod.url} alt={apod.title} />}<div><p className="home-eyebrow">NASA / {apod.date}</p><h2>{apod.title}</h2><p className="home-lede">{apod.explanation}</p></div></div></SpaceSection>}

    <section className="home-platform" style={{ backgroundImage: "url(" + imageAt(6) + ")" }}><div className="home-platform__veil" /><div className="home-platform__content"><p className="home-eyebrow">Inside Ephemeris</p><h2>BUILT FOR THE<br />OPERATIONS ROOM.</h2><p className="home-lede">Move from an orbital view to object history, alerts, and documented actions without leaving the mission picture.</p><Link to="/explore" className="home-button">Open the platform <span>&rarr;</span></Link></div></section>

    <footer className="home-footer"><img src="/name1.png" alt="Ephemeris" /><span>&copy; Ephemeris - Built on public orbital data</span><div><Link to="/about">About</Link><Link to="/docs">Documentation</Link><Link to="/status">Status</Link><Link to="/changelog">Changelog</Link></div></footer>
  </main>;
}