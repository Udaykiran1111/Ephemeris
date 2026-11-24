import { useEffect, useState } from "react";
import { PANEL } from "./glass";

/**
 * Bottom-centre time control, placeholder for Step 8b. The globe shows positions
 * propagated to "now"; scrubbing (±48 h) arrives in Step 8c. The slider is visibly
 * disabled so it is not mistaken for a working control.
 */
function utcLabel(d: Date): string {
  const day = d.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
  return `${day}, ${d.toISOString().slice(11, 19)} UTC`;
}

export default function TimeScrubberPlaceholder({ computedAt }: { computedAt: string | null }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  const ticks = [-48, -36, -24, -12, 0, 12, 24, 36, 48];
  return (
    <section
      aria-label="Time"
      className={`${PANEL} absolute left-1/2 -translate-x-1/2 bottom-12 z-20 w-[440px] px-5 pt-3 pb-2.5`}
    >
      <div className="flex items-center justify-between">
        <span className="text-[12.5px] text-[#7fb2f0] font-medium tabular-nums">{utcLabel(now)}</span>
        <span className="inline-flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-emerald-300">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" aria-hidden="true" /> Live
        </span>
      </div>
      <div className="mt-2.5 opacity-45" aria-disabled="true" title="Time scrubbing arrives in Step 8c">
        <div className="relative h-1 rounded-full bg-white/15">
          <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-3 h-3 rounded-full bg-gray-300" />
        </div>
        <div className="mt-1.5 flex justify-between text-[9px] font-mono text-gray-400">
          {ticks.map((t) => (
            <span key={t}>{t === 0 ? "now" : `${t > 0 ? "+" : ""}${t}h`}</span>
          ))}
        </div>
      </div>
      <p className="mt-1.5 text-[10px] text-gray-500 text-center">
        Scrubbing (±48 h) arrives in Step 8c · positions propagated
        {computedAt ? ` at ${new Date(computedAt).toISOString().slice(11, 19)} UTC` : " to now"}
      </p>
    </section>
  );
}
