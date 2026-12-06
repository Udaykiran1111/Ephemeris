import { useState } from "react";
import { CatalogCounts, CatalogEntity, LivePosition } from "../../api";
import { OBJECT_COLORS, OBJECT_TYPE_LABEL, ObjectType, WHITE_DOT_OUTLINE, objectColor } from "../../lib/objectColors";
import { CHIPS, ChipId, FreshnessFilter, chipAvailable, chipCount, chipTitle, freshnessCounts } from "../../lib/globalFilters";
import { PANEL } from "./glass";

export type TierStats = {
  total: number;
  in_orbit: number;
  active: number;
  payloads: number;
  debris: number;
  rockets: number;
  with_current: number;
  without_current: number;
};

type Result = { entity: CatalogEntity; position: LivePosition | null };

const TYPE_LABEL: Record<string, string> = OBJECT_TYPE_LABEL;

/** Colour dot for an object type (lib/objectColors.ts); the white payload dot carries the same faint
 *  dark ring as on the globe. Always shown next to the type's name: colour is never the only cue. */
function Dot({ type, size = 8 }: { type: ObjectType; size?: number }) {
  const colour = objectColor(type);
  return (
    <span
      aria-hidden="true"
      className="inline-block rounded-full shrink-0"
      style={{ width: size, height: size, background: colour,
               boxShadow: colour === OBJECT_COLORS.payload ? WHITE_DOT_OUTLINE.css : undefined }}
    />
  );
}

/** Count row that doubles as the legend (colour dot + word + number: never colour alone). */
function CountRow({ type, label, value }: { type: ObjectType; label: string; value: number }) {
  return (
    <div className="flex items-center gap-2 text-[11.5px] py-0.5">
      <Dot type={type} />
      <span className="text-gray-300 flex-1">{label}</span>
      <span className="font-mono text-white tabular-nums">{value.toLocaleString()}</span>
    </div>
  );
}

export default function ObjectsPanel({
  chip,
  onChipChange,
  freshness,
  onFreshnessChange,
  counts,
  stats,
  plotted,
  query,
  onQueryChange,
  results,
  searching,
  selectedId,
  onSelect,
  isGuest,
}: {
  chip: ChipId;
  onChipChange: (c: ChipId) => void;
  freshness: FreshnessFilter;
  onFreshnessChange: (f: FreshnessFilter) => void;
  counts: CatalogCounts | null;
  stats: TierStats;
  plotted: number;
  query: string;
  onQueryChange: (q: string) => void;
  results: Result[];
  searching: boolean;
  selectedId: number | null;
  onSelect: (entity: CatalogEntity, position: LivePosition | null) => void;
  isGuest: boolean;
}) {
  const [open, setOpen] = useState(true);
  const current = CHIPS.find((c) => c.id === chip) ?? CHIPS[0];
  const fresh = freshnessCounts(current, counts);
  const showType = (t: ObjectType) => !current.objectType || current.objectType === t;

  return (
    <section
      aria-label="Objects"
      className={`${PANEL} absolute left-6 top-[84px] w-[316px] flex flex-col overflow-hidden z-20`}
      style={{ maxHeight: "calc(100% - 84px - 132px)" }}
    >
      <header className="flex items-center justify-between px-4 pt-3.5 pb-2">
        <h2 className="text-[13px] font-semibold text-white tracking-wide">Objects</h2>
        <button
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-label={open ? "Collapse objects panel" : "Expand objects panel"}
          className="w-6 h-6 grid place-items-center rounded-md text-gray-400 hover:text-white hover:bg-white/10"
        >
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6">
            <path d={open ? "M2.5 7.5 6 4l3.5 3.5" : "M2.5 4.5 6 8l3.5-3.5"} strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </header>

      {open && (
        <div className="px-4 pb-4 flex flex-col gap-3 flex-1 min-h-0 overflow-y-auto panel-scroll">
          {/* Search: the first control in the panel */}
          <div className="flex flex-col">
            <label className="sr-only" htmlFor="object-search">Search the catalogue</label>
            <div className="relative">
              <svg className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-500" width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
                <circle cx="7" cy="7" r="4.5" />
                <path d="m10.5 10.5 3 3" strokeLinecap="round" />
              </svg>
              <input
                id="object-search"
                type="search"
                placeholder="Search NORAD ID or name (e.g. ISS)"
                value={query}
                onChange={(e) => onQueryChange(e.target.value)}
                className="w-full bg-black/40 border border-white/10 rounded-lg pl-8 pr-3 py-2 text-[12px] text-white placeholder-gray-500 focus:outline-none focus:border-white/30"
              />
            </div>
            {query.trim() ? (
              <ul className="mt-2 max-h-[220px] overflow-y-auto panel-scroll space-y-0.5 pr-1" aria-label="Search results">
                {searching && <li className="text-[11px] text-gray-500 py-2 px-1">Searching…</li>}
                {!searching && results.length === 0 && (
                  <li className="text-[11px] text-gray-500 py-2 px-1">No matching objects in the catalogue.</li>
                )}
                {results.map(({ entity, position }) => {
                  const selected = selectedId === entity.id;
                  return (
                    <li key={entity.id}>
                      <button
                        onClick={() => onSelect(entity, position)}
                        aria-pressed={selected}
                        className={`w-full text-left flex items-center gap-2.5 px-2 py-1.5 rounded-lg transition-colors ${
                          selected ? "bg-white/[0.12] ring-1 ring-white/25" : "hover:bg-white/[0.06]"
                        }`}
                      >
                        <Dot type={(entity.object_type as ObjectType) || "unknown"} />
                        <span className="flex-1 min-w-0">
                          <span className="block text-[12px] text-gray-100 truncate">{entity.name}</span>
                          <span className="block text-[10px] text-gray-500 font-mono">
                            #{entity.norad_id} · {TYPE_LABEL[entity.object_type] ?? entity.object_type}
                            {!position && <span className="text-amber-300/80"> · no current state</span>}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="mt-1.5 text-[10.5px] text-gray-500 px-0.5">Search, or click a point on the globe.</p>
            )}
          </div>

          {/* Filter chips: counts and definitions from /catalog/counts, colours from lib/objectColors.ts */}
          <div role="radiogroup" aria-label="Show on the globe" className="flex flex-wrap gap-1.5">
            {CHIPS.map((c) => {
              const n = chipCount(c, counts);
              const on = chip === c.id;
              const available = chipAvailable(c, counts);
              return (
                <button
                  key={c.id}
                  role="radio"
                  aria-checked={on}
                  aria-disabled={!available}
                  disabled={!available}
                  onClick={() => available && onChipChange(c.id)}
                  title={chipTitle(c, counts)}
                  data-chip={c.id}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] transition-colors ${
                    !available
                      ? "border-white/5 text-gray-600 cursor-not-allowed"
                      : on
                      ? "border-white/40 bg-white/15 text-white"
                      : "border-white/10 text-gray-300 hover:text-white hover:border-white/25"
                  }`}
                >
                  {c.colourType && <Dot type={c.colourType} size={7} />}
                  <span>{c.label}</span>
                  <span className="font-mono tabular-nums text-gray-400">
                    {available ? (n == null ? "…" : n.toLocaleString()) : "n/a"}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Legend (colour dot + word + number: never colour alone) */}
          <div className="space-y-0.5">
            {current.tier === "active" ? (
              <>
                <CountRow type="payload" label="Payloads" value={stats.payloads} />
                <p className="text-[10px] text-gray-500 leading-snug pt-0.5">
                  Active holds payloads only. Rocket bodies and debris are under <span className="text-gray-300">All</span>.
                </p>
              </>
            ) : (
              <>
                {showType("payload") && <CountRow type="payload" label="Payloads" value={stats.payloads} />}
                {showType("rocket_body") && <CountRow type="rocket_body" label="Rocket bodies" value={stats.rockets} />}
                {showType("debris") && <CountRow type="debris" label="Debris" value={stats.debris} />}
              </>
            )}
            <p className="text-[10px] text-gray-500 leading-snug pt-0.5">
              Dot colour on the globe = object type, named in each row above; the selected object is ringed.
            </p>
          </div>

          {/* Freshness chips: same definitions as /catalog/counts; click to filter the globe, click again to clear */}
          <div className="pt-2 border-t border-white/10">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Element-set freshness filter">
              <button
                type="button"
                data-freshness="fresh"
                aria-pressed={freshness === "fresh"}
                onClick={() => onFreshnessChange(freshness === "fresh" ? "any" : "fresh")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] text-emerald-200 ${
                  freshness === "fresh" ? "border-emerald-300/70 bg-emerald-400/15" : "border-emerald-400/25 hover:border-emerald-300/50"}`}
                title={counts?.definitions?.with_current_elements ?? "Newest usable element set at most 3 days old"}
              >
                <span aria-hidden="true">●</span> Fresh (element set &lt; {fresh?.maxAgeDays ?? 3} d)
                <span className="font-mono tabular-nums text-gray-300">{fresh ? fresh.fresh.toLocaleString() : "…"}</span>
              </button>
              <button
                type="button"
                data-freshness="stale"
                aria-pressed={freshness === "stale"}
                onClick={() => onFreshnessChange(freshness === "stale" ? "any" : "stale")}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] text-amber-100 ${
                  freshness === "stale" ? "border-amber-200/70 bg-amber-300/15" : "border-amber-300/25 hover:border-amber-200/50"}`}
                title={fresh ? `stale ${fresh.stale.toLocaleString()} · none ${fresh.none.toLocaleString()}` : undefined}
              >
                <span aria-hidden="true">○</span> Stale / none
                <span className="font-mono tabular-nums text-gray-300">{fresh ? fresh.staleOrNone.toLocaleString() : "…"}</span>
              </button>
            </div>
            <p className="mt-1 text-[10px] text-gray-500 leading-snug">
              Counts for the {current.label} chip, from /catalog/counts. Clicking a chip filters the globe by each object&apos;s
              element-set epoch (same {fresh?.maxAgeDays ?? 3}-day rule). Objects with no element set cannot be plotted, so
              &quot;Stale / none&quot; on the globe shows the stale ones; the count includes both.
            </p>
            <div className="mt-1.5 flex justify-between text-[10.5px] text-gray-400 font-mono tabular-nums" title="Objects drawn on the globe in this view">
              <span>plotted on globe</span>
              <span className="text-gray-200">{plotted.toLocaleString()}</span>
            </div>
          </div>

          {isGuest && (
            <p className="text-[10.5px] text-amber-200/80 leading-snug border-t border-white/10 pt-2">
              Sign in to use alerts, cases, the assistant and launch screening.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
