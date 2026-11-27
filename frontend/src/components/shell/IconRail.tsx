import { useEffect, useState } from "react";
import { fetchIngestionStatus, IngestionStatus } from "../../api";
import { GLASS } from "./glass";

export type RailView = "object" | "alerts" | "assistant" | "plan" | "sources";

const ICONS: Record<RailView, JSX.Element> = {
  // Simple geometric glyphs drawn here (no icon assets).
  object: (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
      <circle cx="10" cy="10" r="6.5" />
      <circle cx="10" cy="10" r="2" />
      <path d="M10 1.5v3M10 15.5v3M1.5 10h3M15.5 10h3" strokeLinecap="round" />
    </svg>
  ),
  alerts: (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path d="M10 3 18 17H2L10 3Z" strokeLinejoin="round" />
      <path d="M10 8.5v3.5M10 14.5v.01" strokeLinecap="round" />
    </svg>
  ),
  assistant: (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path d="M3.5 4.5h13v9h-7l-4 3v-3h-2v-9Z" strokeLinejoin="round" />
      <path d="M7 9h6" strokeLinecap="round" />
    </svg>
  ),
  plan: (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path d="M4 16c3-1 4-4 5.5-7S14 4.5 16 4" strokeLinecap="round" />
      <circle cx="4" cy="16" r="1.6" />
      <circle cx="16" cy="4" r="1.6" />
    </svg>
  ),
  sources: (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
      <ellipse cx="10" cy="5" rx="6" ry="2.2" />
      <path d="M4 5v10c0 1.2 2.7 2.2 6 2.2s6-1 6-2.2V5M4 10c0 1.2 2.7 2.2 6 2.2s6-1 6-2.2" />
    </svg>
  ),
};

const LABELS: Record<RailView, string> = {
  object: "Object details",
  alerts: "Critical and High alerts",
  assistant: "Assistant",
  plan: "Launch screening summary (use the Plan tab)",
  sources: "Data sources",
};

/** Keyboard shortcut per tool (single key, ignored while typing in a field). Esc closes the side panel. */
export const SHORTCUTS: Record<RailView, string> = {
  object: "O",
  alerts: "A",
  assistant: "I",
  plan: "P",
  sources: "D",
};

const ORDER: RailView[] = ["object", "alerts", "assistant", "plan", "sources"];

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

const STATE_DOT: Record<IngestionStatus["state"], string> = {
  OK: "bg-emerald-500",
  DEGRADED: "bg-amber-400",
  STALE: "bg-red-500",
};

export default function IconRail({
  view,
  open,
  onSelect,
  onClose,
  disabled = [],
}: {
  view: RailView;
  open: boolean;
  onSelect: (v: RailView) => void;
  onClose?: () => void;
  disabled?: RailView[];
}) {
  const [tip, setTip] = useState<RailView | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
      if (e.key === "Escape") {
        onClose?.();
        return;
      }
      const v = ORDER.find((k) => SHORTCUTS[k] === e.key.toUpperCase());
      if (v && !disabled.includes(v)) {
        e.preventDefault();
        onSelect(v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onSelect, onClose, disabled]);

  const [ingestion, setIngestion] = useState<IngestionStatus | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => fetchIngestionStatus().then((s) => alive && setIngestion(s)).catch(() => alive && setIngestion(null));
    load();
    const id = setInterval(load, 60_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  return (
    <nav
      aria-label="Side panel"
      className={`${GLASS} absolute right-4 top-[84px] z-30 rounded-2xl p-1.5 flex flex-col items-center gap-1`}
    >
      {ORDER.map((v) => {
        const isDisabled = disabled.includes(v);
        const active = open && view === v;
        return (
          <div key={v} className="relative" onMouseEnter={() => setTip(v)} onMouseLeave={() => setTip(null)}>
          <button
            onClick={() => !isDisabled && onSelect(v)}
            onFocus={() => setTip(v)}
            onBlur={() => setTip(null)}
            aria-label={`${LABELS[v]} (shortcut ${SHORTCUTS[v]})`}
            aria-keyshortcuts={SHORTCUTS[v]}
            aria-pressed={active}
            aria-disabled={isDisabled}
            data-rail={v}
            className={`w-9 h-9 grid place-items-center rounded-xl transition-colors ${
              isDisabled
                ? "text-gray-600 cursor-not-allowed"
                : active
                ? "bg-[#3987e5] text-white"
                : "text-gray-300 hover:text-white hover:bg-white/10"
            }`}
          >
            {ICONS[v]}
          </button>
          {tip === v && (
            <span
              role="tooltip"
              className="absolute right-full top-1/2 -translate-y-1/2 mr-2 whitespace-nowrap glass-surface rounded-lg px-2.5 py-1.5 text-[11px] text-gray-100 flex items-center gap-2 pointer-events-none"
            >
              {LABELS[v]}
              {isDisabled && <span className="text-gray-500">· unavailable</span>}
              <kbd className="font-mono text-[10px] px-1.5 py-0.5 rounded border border-white/20 bg-white/10 text-white">{SHORTCUTS[v]}</kbd>
            </span>
          )}
          </div>
        );
      })}
      <div className="w-6 h-px bg-white/10 my-1" />
      <div
        className="w-9 h-7 grid place-items-center"
        role="status"
        title={ingestion ? `${ingestion.label}` : "Ingestion status unavailable"}
        aria-label={ingestion ? `Ingestion: ${ingestion.label}` : "Ingestion status unavailable"}
      >
        <span className={`w-2.5 h-2.5 rounded-full ${ingestion ? STATE_DOT[ingestion.state] : "bg-gray-600"}`} />
      </div>
    </nav>
  );
}
