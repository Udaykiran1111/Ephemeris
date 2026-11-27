import { useEffect, useState } from "react";
import { PANEL } from "./glass";

/**
 * Bottom-centre time scrubber (Step 8c).
 *
 * Range ±48 h around now in 10-minute steps. `scrubAt` is an absolute UTC time
 * (ms) or null for Live. The parent throttles requests to ~1/s; the server snaps
 * to 60-s buckets and caches per bucket.
 */
export const SCRUB_RANGE_MIN = 48 * 60;
const STEP_MIN = 10;

function utcLabel(d: Date): string {
  const day = d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
  return `${day}, ${d.toISOString().slice(11, 16)} UTC`;
}

function offsetLabel(min: number): string {
  if (min === 0) return "now";
  const sign = min > 0 ? "+" : "−";
  const a = Math.abs(min);
  const h = Math.floor(a / 60);
  const m = a % 60;
  return `${sign}${h} h${m ? ` ${m} min` : ""}`;
}

export default function TimeScrubber({
  scrubAt,
  onChange,
  loading,
  propagatedAt,
  error,
}: {
  scrubAt: number | null;
  onChange: (at: number | null) => void;
  loading: boolean;
  propagatedAt: string | null;
  error: string | null;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const live = scrubAt === null;
  const offsetMin = live ? 0 : Math.round((scrubAt - now) / 60000);
  const shown = new Date(live ? now : scrubAt);
  const setOffset = (min: number) => {
    const clamped = Math.max(-SCRUB_RANGE_MIN, Math.min(SCRUB_RANGE_MIN, min));
    onChange(clamped === 0 ? null : now + clamped * 60000);
  };
  const ticks = [-48, -36, -24, -12, 0, 12, 24, 36, 48];

  return (
    <section aria-label="Time" className={`${PANEL} absolute left-1/2 -translate-x-1/2 bottom-12 z-20 w-[480px] px-5 pt-3 pb-2.5`}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-[12.5px] text-[#7fb2f0] font-medium tabular-nums">
          {utcLabel(shown)}
          {!live && <span className="text-gray-400 font-normal"> · {offsetLabel(offsetMin)}</span>}
        </span>
        <div className="flex items-center gap-1.5">
          <button onClick={() => setOffset(offsetMin - 60)} className="px-1.5 py-0.5 rounded-md text-[10.5px] text-gray-300 hover:bg-white/10" aria-label="Back one hour">−1 h</button>
          <button onClick={() => setOffset(offsetMin + 60)} className="px-1.5 py-0.5 rounded-md text-[10.5px] text-gray-300 hover:bg-white/10" aria-label="Forward one hour">+1 h</button>
          <button
            onClick={() => onChange(null)}
            aria-pressed={live}
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[10px] uppercase tracking-wider ${
              live ? "text-emerald-300 bg-emerald-500/10" : "text-gray-300 hover:bg-white/10"
            }`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${live ? "bg-emerald-400" : "bg-gray-500"}`} aria-hidden="true" /> Live
          </button>
        </div>
      </div>

      <input
        type="range"
        min={-SCRUB_RANGE_MIN}
        max={SCRUB_RANGE_MIN}
        step={STEP_MIN}
        value={offsetMin}
        onChange={(e) => setOffset(Number(e.target.value))}
        aria-label="Time offset from now"
        aria-valuetext={offsetLabel(offsetMin)}
        className="scrubber mt-2.5 w-full"
      />
      <div className="mt-0.5 flex justify-between text-[9px] font-mono text-gray-400 tabular-nums" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t}>{t === 0 ? "now" : `${t > 0 ? "+" : ""}${t}h`}</span>
        ))}
      </div>

      <p className="mt-1.5 text-[10px] text-gray-500 text-center leading-[14px] h-[28px] overflow-hidden tabular-nums">
        {error ? (
          <span className="text-amber-300">{error}</span>
        ) : (
          <>
            {live ? "Live" : loading ? "Propagating…" : propagatedAt ? `Positions at ${propagatedAt.slice(0, 16).replace("T", " ")} UTC` : ""}
            {" · "}propagated from latest element sets; accuracy falls with distance from epoch
          </>
        )}
      </p>
    </section>
  );
}
