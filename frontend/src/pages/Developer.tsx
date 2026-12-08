import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { assembleEmail, developer } from "../content/developer";
import BrandMark from "../components/BrandMark";

/** /developer: who builds Ephemeris. Static, no tracking, no third-party requests (the photo is on our origin). */

const ICONS: Record<string, JSX.Element> = {
  // Generic line icons (not third-party logos): globe, code brackets, person card, envelope.
  portfolio: (
    <path d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 0c2.5 2.4 3.8 5.4 3.8 9s-1.3 6.6-3.8 9m0-18C9.5 5.4 8.2 8.4 8.2 12s1.3 6.6 3.8 9M3.5 9h17M3.5 15h17" />
  ),
  github: <path d="m8.5 7.5-4.5 4.5 4.5 4.5M15.5 7.5l4.5 4.5-4.5 4.5M13.5 5l-3 14" />,
  linkedin: (
    <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v13a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5v-13ZM8 10.5V16M8 7.8v.2M11.5 16v-5.5M11.5 13c0-1.6 1-2.6 2.3-2.6 1.3 0 2.2.9 2.2 2.6v3" />
  ),
  email: <path d="M3.5 6.5h17v11h-17zM3.8 7l8.2 6.2L20.2 7" />,
  copy: <path d="M8.5 8.5h10v11h-10zM5.5 15.5v-11h10" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
};

function Icon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      {ICONS[name]}
    </svg>
  );
}

const BUTTON =
  "inline-flex items-center gap-2.5 rounded-full border border-white/15 px-4 py-2.5 text-[14px] text-white/90 " +
  "transition-colors hover:border-white/40 hover:bg-white/[0.04] focus-visible:outline focus-visible:outline-2 " +
  "focus-visible:outline-offset-2 focus-visible:outline-white";

export default function Developer() {
  const [email, setEmail] = useState<string | null>(null);   // joined only in the browser, after mount
  const [copied, setCopied] = useState<"idle" | "done" | "failed">("idle");

  useEffect(() => {
    setEmail(assembleEmail());
    document.title = `${developer.name} · ${developer.tagline}`;
  }, []);

  const copy = async () => {
    if (!email) return;
    try {
      await navigator.clipboard.writeText(email);
      setCopied("done");
    } catch {
      setCopied("failed");
    }
    window.setTimeout(() => setCopied("idle"), 2500);
  };

  return (
    <div className="min-h-screen bg-black text-white antialiased" style={{ fontFamily: "var(--font-ui)" }}>
      <header className="mx-auto flex max-w-3xl items-center justify-between px-6 pt-8 sm:px-8">
        <Link to="/" aria-label="Ephemeris home" className="rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white">
          <BrandMark size={22} withWordmark />
        </Link>
        <Link to="/" className="text-[13px] text-white/50 hover:text-white focus-visible:text-white">&larr; Back home</Link>
      </header>

      <main className="mx-auto max-w-3xl px-6 pb-20 pt-16 sm:px-8 sm:pt-24">
        <div className="flex flex-col items-start gap-10 sm:flex-row sm:items-center sm:gap-12">
          <div className="rounded-full p-[5px] ring-1 ring-white/20">
            <img src={developer.photo.src} alt={developer.photo.alt} width={168} height={168} decoding="async"
                 className="h-36 w-36 rounded-full object-cover sm:h-[168px] sm:w-[168px]" />
          </div>
          <div>
            <p className="text-[12px] font-medium uppercase tracking-[0.18em] text-white/45">{developer.tagline}</p>
            <h1 className="mt-2 text-[40px] font-semibold leading-tight tracking-[-0.02em] sm:text-[52px]">{developer.name}</h1>
          </div>
        </div>

        <p className="mt-12 max-w-[60ch] text-[17px] leading-[1.7] text-white/75">{developer.bio}</p>

        <nav aria-label="Links" className="mt-10 flex flex-wrap gap-3">
          {developer.links.map((l) => (
            <a key={l.kind} href={l.href} target="_blank" rel="noopener noreferrer" className={BUTTON}>
              <Icon name={l.kind} />
              {l.label}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          ))}
        </nav>

        <section aria-label="E-mail" className="mt-8 flex flex-wrap items-center gap-3 border-t border-white/10 pt-8">
          {email ? (
            <a href={`mailto:${email}`} className={BUTTON}>
              <Icon name="email" />
              <span className="tabular-nums">{email}</span>
            </a>
          ) : (
            <span className={BUTTON + " text-white/40"}><Icon name="email" />E-mail</span>
          )}
          <button type="button" onClick={copy} disabled={!email} className={BUTTON}
                  aria-label="Copy the e-mail address">
            <Icon name={copied === "done" ? "check" : "copy"} />
            {copied === "done" ? "Copied" : "Copy"}
          </button>
          <span role="status" aria-live="polite" className="text-[13px] text-white/50">
            {copied === "done" ? "E-mail address copied." : copied === "failed" ? "Copy failed; select the address instead." : ""}
          </span>
        </section>

        <p className="mt-16 text-[13px] leading-relaxed text-white/40">{developer.disclaimer}</p>
      </main>
    </div>
  );
}
