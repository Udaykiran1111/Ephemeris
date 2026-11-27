import { useEffect, useRef, useState } from "react";
import { PANEL } from "./glass";

/**
 * Bottom-centre time scrubber (Step 8c; play/pause, speeds and event ticks in UI Batch 2/3).
 *
 * Range ±48 h around now in 10-minute steps. `scrubAt` is an absolute UTC time (ms) or null for Live.
 * The parent throttles requests to ~1/s; the server snaps to 60-s buckets and caches per bucket.
 *
 * Play advances the shown time once per second by 1 s, 10 s or 100 s (1x / 10x / 100x), so the request
 * rate stays at most one per second at every speed. Playback stops at the end of the range.
 *
 * Event ticks: only real records the parent passes in (Critical/High alerts, saved screens and sweeps)
 * that fall inside the range. With none, no tick is drawn; there are never placeholder ticks.
 */
export const SCRUB_RANGE_MIN = 48 * 60;
const STEP_MIN = 10;
export const SPEEDS = [1, 10, 100] as const;
export type Speed = (typeof SPEEDS)[number];

export type ScrubEvent = { t: number; kind: "alert" | "screen"; label: string };

function utcLabel(d: Date): string {
  const day = d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" });
  return `${day}, ${d.toISOString().slice(11, 19)} UTC`;
}

function offsetLabel(min: number): string {
  if (Math.abs(min) < 1) return "now";
  const sign = min > 0 ? "+" : "−";
  const a = Math.round(Math.abs(min));
  const h = Math.floor(a / 60);
  const m = a % 60;
  return `${sign}${h} h${m ? ` ${m} min` : ""}`;
}

const EVENT_STYLE: Record<ScrubEvent["kind"], { cls: string; glyph: string; word: string }> = {
  alert: { cls: "bg-[#e66767]", glyph: "▲", word: "alert" },
  screen: { cls: "bg-[#7fb2f0]", glyph: "◆", word: "saved screen or sweep" },
};

export default function TimeScrubber({
  scrubAt,
  onChange,
  loading,
  propagatedAt,
  error,
  events = [],
}: {
  scrubAt: number | null;
  onChange: (at: number | null) => void;
  loading: boolean;
  propagatedAt: string | null;
  error: string | null;
  events?: ScrubEvent[];
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<Speed>(1);
  const atRef = useRef<number | null>(scrubAt);
  atRef.current = scrubAt;

  // Playback: one step per second (at most one positions request per second at any speed).
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      const base = atRef.current ?? Date.now();
      const next = base + speed * 1000;
      const end = Date.now() + SCRUB_RANGE_MIN * 60000;
      if (next >= end) {
        onChange(end);
        setPlaying(false);
        return;
      }
      onChange(next);
    }, 1000);
    return () => window.clearInterval(id);
  }, [playing, speed, onChange]);

  const live = scrubAt === null;
  const offsetMin = live ? 0 : (scrubAt - now) / 60000;
  const shown = new Date(live ? now : scrubAt);
  const setOffset = (min: number) => {
    const clamped = Math.max(-SCRUB_RANGE_MIN, Math.min(SCRUB_RANGE_MIN, min));
    onChange(clamped === 0 ? null : now + clamped * 60000);
  };
  const ticks = [-48, -36, -24, -12, 0, 12, 24, 36, 48];
  const inRange = events.filter((e) => Number.isFinite(e.t) && Math.abs(e.t - now) <= SCRUB_RANGE_MIN * 60000);
  const pct = (t: number) => ((t - now) / 60000 + SCRUB_RANGE_MIN) / (2 * SCRUB_RANGE_MIN) * 100;
  const kinds = Array.from(new Set(inRange.map((e) => e.kind)));

  return (
    <section aria-label="Time" className={`${PANEL} absolute left-1/2 -translate-x-1/2 bottom-12 z-20 w-[540px] px-5 pt-3 pb-2.5`}>
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <button
            onClick={() => setPlaying((p) => !p)}
            aria-label={playing ? "Pause" : "Play"}
            aria-pressed={playing}
            title={playing ? "Pause" : `Play at ${speed}x`}
            data-testid="scrub-play"
            className="w-7 h-7 grid place-items-center rounded-full border border-white/15 text-white hover:bg-white/10 shrink-0"
          >
            {playing ? (
              <svg width="10" height="10" viewBox="0 0 10 10" fill="currentColor" aria-hidden="true"><rect x="1.5" y="1" width="2.5" height="8" /><rect x="6" y="1" width="2.5" height="8" /></svg>
            ) : (
              <svg width="10" height="10" viewBox="0 0 10 10" fill="currentColor" aria-hidden="true"><path d="M2 1l7 4-7 4z" /></svg>
            )}
          </button>
          <span className="text-[12.5px] text-[#7fb2f0] font-medium tabular-nums truncate">
            {utcLabel(shown)}
            {!live && <span className="text-gray-400 font-normal"> · {offsetLabel(offsetMin)}</span>}
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <div role="radiogroup" aria-label="Playback speed" className="flex rounded-md border border-white/10 overflow-hidden">
            {SPEEDS.map((sp) => (
              <button
                key={sp}
                role="radio"
                aria-checked={speed === sp}
                onClick={() => setSpeed(sp)}
                className={`px-1.5 py-0.5 text-[10.5px] tabular-nums ${speed === sp ? "bg-white/15 text-white" : "text-gray-400 hover:text-white"}`}
              >
                {sp}x
              </button>
            ))}
          </div>
          <button onClick={() => setOffset(Math.round(offsetMin) - 60)} className="px-1.5 py-0.5 rounded-md text-[10.5px] text-gray-300 hover:bg-white/10" aria-label="Back one hour">−1 h</button>
          <button onClick={() => setOffset(Math.round(offsetMin) + 60)} className="px-1.5 py-0.5 rounded-md text-[10.5px] text-gray-300 hover:bg-white/10" aria-label="Forward one hour">+1 h</button>
          <button
            onClick={() => {
              setPlaying(false);
              onChange(null);
            }}
            aria-pressed={live}
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[10px] uppercase tracking-wider ${
              live ? "text-emerald-300 bg-emerald-500/10" : "text-gray-300 hover:bg-white/10"
            }`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${live ? "bg-emerald-400" : "bg-gray-500"}`} aria-hidden="true" /> Live
          </button>
        </div>
      </div>

      <div className="relative mt-2.5">
        <input
          type="range"
          min={-SCRUB_RANGE_MIN}
          max={SCRUB_RANGE_MIN}
          step={STEP_MIN}
          value={Math.round(offsetMin / STEP_MIN) * STEP_MIN}
          onChange={(e) => {
            setPlaying(false);
            setOffset(Number(e.target.value));
          }}
          aria-label="Time offset from now"
          aria-valuetext={offsetLabel(offsetMin)}
          className="scrubber w-full"
        />
        {/* Event ticks: real alerts and saved screens only */}
        <div className="absolute inset-x-0 -bottom-1 h-2 pointer-events-none" aria-hidden={inRange.length === 0}>
          {inRange.map((e, i) => (
            <button
              key={`${e.kind}-${e.t}-${i}`}
              onClick={() => {
                setPlaying(false);
                onChange(e.t);
              }}
              title={`${e.label} · ${new Date(e.t).toISOString().slice(0, 16).replace("T", " ")} UTC`}
              aria-label={`${EVENT_STYLE[e.kind].word}: ${e.label}`}
              data-event-kind={e.kind}
              className={`absolute top-0 w-[3px] h-2 -translate-x-1/2 rounded-sm pointer-events-auto ${EVENT_STYLE[e.kind].cls}`}
              style={{ left: `${pct(e.t)}%` }}
            />
          ))}
        </div>
      </div>
      <div className="mt-1 flex justify-between text-[9px] font-mono text-gray-400 tabular-nums" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t}>{t === 0 ? "now" : `${t > 0 ? "+" : ""}${t}h`}</span>
        ))}
      </div>

      <p className="mt-1.5 text-[10px] text-gray-500 text-center leading-[14px] min-h-[28px] tabular-nums">
        {error ? (
          <span className="text-amber-300">{error}</span>
        ) : (
          <>
            {playing ? `Playing ${speed}x · ` : ""}
            {live ? "Live" : loading ? "Propagating…" : propagatedAt ? `Positions at ${propagatedAt.slice(0, 16).replace("T", " ")} UTC` : ""}
            {" · "}propagated from latest element sets; accuracy falls with distance from epoch
            {kinds.length > 0 && (
              <span className="block">
                Ticks:{" "}
                {kinds.map((k) => (
                  <span key={k} className="mr-2">{EVENT_STYLE[k].glyph} {EVENT_STYLE[k].word} ({inRange.filter((e) => e.kind === k).length})</span>
                ))}
              </span>
            )}
          </>
        )}
      </p>
    </section>
  );
}
