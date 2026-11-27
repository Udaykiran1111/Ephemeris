import { useState } from "react";
import { CatalogEntity, CatalogFilterTier, LivePosition } from "../../api";
import { OBJECT_COLORS, OBJECT_TYPE_LABEL, ObjectType, WHITE_DOT_OUTLINE, objectColor } from "../../lib/objectColors";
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
  tier,
  onTierChange,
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
  tier: CatalogFilterTier;
  onTierChange: (t: CatalogFilterTier) => void;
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
  const total = tier === "active" ? stats.active : stats.in_orbit;

  return (
    <section
      aria-label="Objects"
      className={`${PANEL} absolute left-6 top-[84px] w-[300px] flex flex-col overflow-hidden z-20`}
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
        <div className="px-4 pb-4 flex flex-col gap-3 flex-1 min-h-0">
          {/* Tier switch */}
          <div role="radiogroup" aria-label="Catalogue view" className="grid grid-cols-2 gap-1 p-1 rounded-lg bg-black/40 border border-white/10 text-[11px]">
            {(["active", "in_orbit"] as CatalogFilterTier[]).map((t) => (
              <button
                key={t}
                role="radio"
                aria-checked={tier === t}
                onClick={() => onTierChange(t)}
                className={`py-1.5 rounded-md transition-colors ${tier === t ? "bg-white/15 text-white" : "text-gray-400 hover:text-white"}`}
                title={t === "active" ? "Operational payloads (CelesTrak 'active' group)" : "All catalogued objects still in orbit"}
              >
                {t === "active" ? "Active payloads" : "In orbit"}
              </button>
            ))}
          </div>

          {/* Counts (also the globe legend) */}
          <div>
            <div className="flex items-baseline justify-between">
              <span className="text-[10.5px] uppercase tracking-[0.12em] text-gray-500">
                {tier === "active" ? "Active payloads" : "In-orbit objects"}
              </span>
              <span className="font-mono text-[18px] text-white tabular-nums">{total.toLocaleString()}</span>
            </div>
            <div className="mt-1.5 space-y-0.5">
              {tier === "active" ? (
                <>
                  <CountRow type="payload" label="Payloads" value={stats.payloads} />
                  <p className="text-[10px] text-gray-500 leading-snug pt-0.5">
                    This view holds payloads only. Rocket bodies and debris are under <span className="text-gray-300">In orbit</span>.
                  </p>
                </>
              ) : (
                <>
                  <CountRow type="payload" label="Payloads" value={stats.payloads} />
                  <CountRow type="rocket_body" label="Rocket bodies" value={stats.rockets} />
                  <CountRow type="debris" label="Debris" value={stats.debris} />
                </>
              )}
              <p className="text-[10px] text-gray-500 leading-snug pt-0.5">
                Dot colour on the globe = object type, named in each row above; the selected object is ringed.
              </p>
            </div>
            <div className="mt-2 pt-2 border-t border-white/10 text-[10.5px] text-gray-400 space-y-0.5 font-mono tabular-nums">
              <div className="flex justify-between" title="Newest usable element set at most 3 days old">
                <span>current elements (≤3 d)</span>
                <span className="text-gray-200">{stats.with_current.toLocaleString()}</span>
              </div>
              <div className="flex justify-between" title="Element set older than 3 days, or none">
                <span>stale or none</span>
                <span className="text-gray-200">{stats.without_current.toLocaleString()}</span>
              </div>
              <div className="flex justify-between" title="Objects drawn on the globe in this view">
                <span>plotted on globe</span>
                <span className="text-gray-200">{plotted.toLocaleString()}</span>
              </div>
            </div>
          </div>

          {/* Search */}
          <div className="flex flex-col flex-1 min-h-0">
            <label className="sr-only" htmlFor="object-search">Search the catalogue</label>
            <div className="relative">
              <svg className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-500" width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
                <circle cx="7" cy="7" r="4.5" />
                <path d="m10.5 10.5 3 3" strokeLinecap="round" />
              </svg>
              <input
                id="object-search"
                type="text"
                placeholder="NORAD ID or name (e.g. ISS)"
                value={query}
                onChange={(e) => onQueryChange(e.target.value)}
                className="w-full bg-black/40 border border-white/10 rounded-lg pl-8 pr-3 py-2 text-[12px] text-white placeholder-gray-500 focus:outline-none focus:border-white/30"
              />
            </div>

            <ul className="mt-2 flex-1 min-h-0 overflow-y-auto panel-scroll space-y-0.5 pr-1" aria-label="Search results">
              {query.trim() && searching && <li className="text-[11px] text-gray-500 py-2 px-1">Searching…</li>}
              {query.trim() && !searching && results.length === 0 && (
                <li className="text-[11px] text-gray-500 py-2 px-1">No matching objects in the catalogue.</li>
              )}
              {!query.trim() && (
                <li className="text-[10.5px] text-gray-500 py-1 px-1">Search, or click a point on the globe.</li>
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
