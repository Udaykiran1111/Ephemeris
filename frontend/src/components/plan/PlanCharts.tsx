/**
 * Plan tab charts (S5 phase 4). Plain SVG, no chart library.
 * Honesty rules (tests/test_honesty_lint.py, ChartTexts): never green, no "safe"/"clear" imagery; every tier is
 * drawn with a hatch AND named in text; numbers are tabular; every chart has a text alternative (a data table in
 * <details>); black background. Tiers come from sweepStripModel (the V2 strip uses the same ones).
 */
import { ReactNode, useId } from "react";
import type { ProvidedEncounter, ProvidedScreenResult, SweepSummary, TrackPoint } from "../../api";
import { LOW_CONF_COLOUR, TIER_COLOUR, TIER_TEXT, Tier, tierOf } from "./sweepStripModel";

const AXIS = "#6b7280";
const GRID = "#1f2937";
const LINE = "#d1d5db";
const LOW_TEXT = "unresolved object – low confidence; never sets the verdict";
const fmt = (n: number, d = 1) => n.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });

type MarkKind = Tier | "L";
const KIND_TEXT: Record<MarkKind, string> = { ...TIER_TEXT, L: LOW_TEXT };
const KIND_COLOUR: Record<MarkKind, string> = { ...TIER_COLOUR, L: LOW_CONF_COLOUR };

/** Hatch patterns: A dense cross-hatch, B diagonal, C sparse diagonal, L dots (matches the V2 strip). */
function Hatches({ uid }: { uid: string }) {
  const p = (k: MarkKind, step: number, body: ReactNode) => (
    <pattern id={`${uid}-${k}`} width={step} height={step} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width={step} height={step} fill={KIND_COLOUR[k]} fillOpacity={0.28} />
      {body}
    </pattern>
  );
  return (
    <defs>
      {p("A", 4, <><line x1="0" y1="0" x2="0" y2="4" stroke={KIND_COLOUR.A} strokeWidth="1.6" /><line x1="0" y1="0" x2="4" y2="0" stroke={KIND_COLOUR.A} strokeWidth="1.6" /></>)}
      {p("B", 5, <line x1="0" y1="0" x2="0" y2="5" stroke={KIND_COLOUR.B} strokeWidth="1.6" />)}
      {p("C", 8, <line x1="0" y1="0" x2="0" y2="8" stroke={KIND_COLOUR.C} strokeWidth="1.4" />)}
      {p("L", 5, <circle cx="2.5" cy="2.5" r="1" fill={KIND_COLOUR.L} />)}
    </defs>
  );
}

function Legend({ uid, kinds }: { uid: string; kinds: MarkKind[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[10.5px] text-gray-300 mt-1.5">
      {kinds.map((k) => (
        <li key={k} className="flex items-center gap-1.5">
          <svg width="14" height="10" aria-hidden="true"><Hatches uid={`${uid}l`} /><rect width="14" height="10" fill={`url(#${uid}l-${k})`} stroke={KIND_COLOUR[k]} strokeWidth="0.8" /></svg>
          {KIND_TEXT[k]}
        </li>
      ))}
    </ul>
  );
}

function Figure({ title, caption, children, table }: { title: string; caption: string; children: ReactNode; table: ReactNode }) {
  return (
    <figure className="rounded border border-white/10 bg-black p-3">
      <h4 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">{title}</h4>
      <div className="mt-2">{children}</div>
      <figcaption className="text-[10.5px] text-gray-500 mt-1.5">{caption}</figcaption>
      <details className="mt-1 text-[10.5px] text-gray-400">
        <summary className="cursor-pointer select-none">Data as a table</summary>
        <div className="max-h-48 overflow-auto mt-1">{table}</div>
      </details>
    </figure>
  );
}

function Table({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full tabular-nums">
      <thead><tr>{head.map((h) => <th key={h} className="text-left font-medium pr-3">{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="pr-3">{c}</td>)}</tr>)}</tbody>
    </table>
  );
}

const kindOf = (km: number, low: boolean): MarkKind => (low ? "L" : (tierOf(km) as Tier));

/* ── (1) Ground track ─────────────────────────────────────────────────────────── */
export type Marker = { t: number; km: number; name: string; low: boolean };

export function GroundTrack({ track, markers }: { track: TrackPoint[]; markers: Marker[] }) {
  const uid = useId().replace(/:/g, "");
  const W = 720, H = 360;
  const x = (lon: number) => ((lon + 180) / 360) * W;
  const y = (lat: number) => ((90 - lat) / 180) * H;
  const segs: string[] = [];
  let cur = "";
  track.forEach((p, i) => {
    const jump = i > 0 && Math.abs(p.lon - track[i - 1].lon) > 180;
    cur += `${cur && !jump ? "L" : "M"}${x(p.lon).toFixed(1)},${y(p.lat).toFixed(1)}`;
    if (jump) { segs.push(cur.slice(0, cur.lastIndexOf("M"))); cur = cur.slice(cur.lastIndexOf("M")); }
  });
  segs.push(cur);
  const at = (t: number) => track.reduce((b, p) => (Math.abs(p.t - t) < Math.abs(b.t - t) ? p : b), track[0]);
  const kinds = [...new Set(markers.map((m) => kindOf(m.km, m.low)))];
  return (
    <Figure title="Ground track and encounter positions"
            caption={`Sub-trajectory points (${track.length} samples, WGS-84 latitude/longitude); markers at the sampled time of each listed approach, numbered as in the table. Map: NASA Blue Marble.`}
            table={<Table head={["#", "Object", "T+ (s)", "Miss (km)", "Lat", "Lon"]}
                          rows={markers.map((m, i) => { const p = at(m.t); return [i + 1, m.name, fmt(m.t, 0), fmt(m.km, 2), fmt(p.lat, 2), fmt(p.lon, 2)]; })} />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img"
           aria-label={`Ground track over ${fmt(track[track.length - 1]?.t ?? 0, 0)} seconds with ${markers.length} encounter marker(s)`}>
        <Hatches uid={uid} />
        <image href="/textures/earth_day_1024.jpg" x="0" y="0" width={W} height={H} preserveAspectRatio="none"
               style={{ filter: "grayscale(1) brightness(0.45) contrast(1.1)" }} />
        {[-60, -30, 0, 30, 60].map((l) => <line key={l} x1="0" x2={W} y1={y(l)} y2={y(l)} stroke={GRID} strokeWidth="0.6" />)}
        {segs.map((d, i) => <path key={i} d={d} fill="none" stroke={LINE} strokeWidth="1.4" />)}
        {track[0] && <circle cx={x(track[0].lon)} cy={y(track[0].lat)} r="3.5" fill="#000" stroke={LINE} strokeWidth="1.4" />}
        {markers.map((m, i) => {
          const p = at(m.t); const k = kindOf(m.km, m.low);
          return (
            <g key={i}>
              <rect x={x(p.lon) - 6} y={y(p.lat) - 6} width="12" height="12" fill={`url(#${uid}-${k})`} stroke={KIND_COLOUR[k]} strokeWidth="1.2" />
              <text x={x(p.lon) + 9} y={y(p.lat) + 4} fontSize="10" fill="#e5e7eb" className="tabular-nums">{i + 1}</text>
            </g>
          );
        })}
      </svg>
      <Legend uid={uid} kinds={kinds} />
    </Figure>
  );
}

/* ── (2) Altitude and speed versus time ───────────────────────────────────────── */
function LinePanel({ track, pick, label, unit, digits }: { track: TrackPoint[]; pick: (p: TrackPoint) => number; label: string; unit: string; digits: number }) {
  const W = 340, H = 160, L = 46, B = 22, T = 20, R = 14;
  const t1 = track[track.length - 1]?.t || 1;
  const vals = track.map(pick);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 1e-6) { lo -= 1; hi += 1; }
  const X = (t: number) => L + (t / t1) * (W - L - R);
  const Y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const d = track.map((p, i) => `${i ? "L" : "M"}${X(p.t).toFixed(1)},${Y(pick(p)).toFixed(1)}`).join("");
  const ticks = [lo, (lo + hi) / 2, hi];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img"
         aria-label={`${label} from ${fmt(vals[0], digits)} to ${fmt(vals[vals.length - 1], digits)} ${unit}; range ${fmt(lo, digits)}–${fmt(hi, digits)} ${unit}`}>
      {ticks.map((v, i) => (
        <g key={i}>
          <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke={GRID} strokeWidth="0.6" />
          <text x={L - 4} y={Y(v) + 3} fontSize="9" fill={AXIS} textAnchor="end" className="tabular-nums">{fmt(v, digits)}</text>
        </g>
      ))}
      {[0, t1 / 2, t1].map((t, i) => <text key={i} x={X(t)} y={H - 6} fontSize="9" fill={AXIS} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="tabular-nums">T+{fmt(t, 0)} s</text>)}
      <path d={d} fill="none" stroke={LINE} strokeWidth="1.4" />
      <text x={L} y={11} fontSize="9.5" fill="#9ca3af">{label} ({unit})</text>
    </svg>
  );
}

export function AltitudeSpeed({ track, speedNote }: { track: TrackPoint[]; speedNote: string }) {
  const step = Math.max(1, Math.ceil(track.length / 40));
  return (
    <Figure title="Altitude and speed versus time" caption={`Altitude above the WGS-84 ellipsoid; ${speedNote}`}
            table={<Table head={["T+ (s)", "Altitude (km)", "Speed (km/s)"]}
                          rows={track.filter((_, i) => i % step === 0).map((p) => [fmt(p.t, 0), fmt(p.alt_km, 1), fmt(p.speed_kms, 3)])} />}>
      <div className="grid gap-2 sm:grid-cols-2">
        <LinePanel track={track} pick={(p) => p.alt_km} label="Altitude" unit="km" digits={0} />
        <LinePanel track={track} pick={(p) => p.speed_kms} label="Speed" unit="km/s" digits={2} />
      </div>
    </Figure>
  );
}

/* ── (3) Encounter timeline ───────────────────────────────────────────────────── */
export type TimelineItem = { t: number; km: number; radius: number | null; rel: number | null; name: string; low: boolean };

export function EncounterTimeline({ items, radiusMin, duration }: { items: TimelineItem[]; radiusMin: number; duration: number }) {
  const uid = useId().replace(/:/g, "");
  const W = 720, H = 230, L = 46, B = 24, T = 10, R = 12;
  const top = Math.max(radiusMin, ...items.map((i) => Math.max(i.km, i.radius ?? 0))) * 1.08 || 1;
  const tMax = Math.max(duration, ...items.map((i) => i.t)) || 1;
  const X = (t: number) => L + (t / tMax) * (W - L - R);
  const Y = (km: number) => T + (1 - km / top) * (H - T - B);
  const vMax = Math.max(1, ...items.map((i) => i.rel ?? 0));
  const size = (v: number | null) => 4 + 8 * Math.sqrt((v ?? 0) / vMax);
  const kinds = [...new Set(items.map((i) => kindOf(i.km, i.low)))];
  return (
    <Figure title="Encounters: miss distance versus time"
            caption={`Each mark is the closest sampled approach of one object (marker size = relative speed, largest ${fmt(vMax, 1)} km/s). Dashed line: minimum screening radius ${fmt(radiusMin, 0)} km; short ticks: each object's own radius. Sampled distances, not a collision probability.`}
            table={<Table head={["Object", "T+ (s)", "Miss (km)", "Radius (km)", "Rel. speed (km/s)", "Tier"]}
                          rows={items.map((i) => [i.name, fmt(i.t, 0), fmt(i.km, 2), i.radius == null ? "–" : fmt(i.radius, 0), i.rel == null ? "–" : fmt(i.rel, 2), KIND_TEXT[kindOf(i.km, i.low)]])} />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img"
           aria-label={`${items.length} encounter(s) between T+0 and T+${fmt(tMax, 0)} s; closest ${items.length ? fmt(Math.min(...items.map((i) => i.km)), 2) : "–"} km`}>
        <Hatches uid={uid} />
        {[0, top / 2, top].map((v, i) => (
          <g key={i}>
            <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke={GRID} strokeWidth="0.6" />
            <text x={L - 4} y={Y(v) + 3} fontSize="9" fill={AXIS} textAnchor="end" className="tabular-nums">{fmt(v, 0)} km</text>
          </g>
        ))}
        {[0, tMax / 2, tMax].map((t, i) => <text key={i} x={X(t)} y={H - 7} fontSize="9" fill={AXIS} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="tabular-nums">T+{fmt(t, 0)} s</text>)}
        <line x1={L} x2={W - R} y1={Y(radiusMin)} y2={Y(radiusMin)} stroke="#e5e7eb" strokeDasharray="5 4" strokeWidth="1" />
        <text x={W - R} y={Y(radiusMin) - 4} fontSize="9" fill="#e5e7eb" textAnchor="end">screening radius ≥ {fmt(radiusMin, 0)} km</text>
        {items.map((i, n) => {
          const k = kindOf(i.km, i.low); const s = size(i.rel);
          return (
            <g key={n}>
              {i.radius != null && <line x1={X(i.t) - 6} x2={X(i.t) + 6} y1={Y(i.radius)} y2={Y(i.radius)} stroke={AXIS} strokeWidth="1" />}
              <rect x={X(i.t) - s / 2} y={Y(i.km) - s / 2} width={s} height={s} fill={`url(#${uid}-${k})`} stroke={KIND_COLOUR[k]} strokeWidth="1.1" />
            </g>
          );
        })}
      </svg>
      <Legend uid={uid} kinds={kinds} />
    </Figure>
  );
}

/* ── (4) V2 heatmap ───────────────────────────────────────────────────────────── */
export function SweepHeatmap({ heat, windowStart }: { heat: NonNullable<SweepSummary["heatmap"]>; windowStart: string }) {
  const uid = useId().replace(/:/g, "");
  const W = 720, H = 300, L = 70, B = 24, T = 8, R = 10;
  const cw = (W - L - R) / heat.cols, ch = (H - T - B) / heat.rows;
  const resolved = new Map<string, number>();
  heat.cells.forEach(([r, c, km, u]) => { if (!u) resolved.set(`${r},${c}`, km); });
  const shown = heat.cells.filter(([r, c, , u]) => !u || !resolved.has(`${r},${c}`));
  const kinds = [...new Set(shown.map(([, , km, u]) => kindOf(km, !!u)))];
  const sorted = [...heat.cells].sort((a, b) => a[2] - b[2]).slice(0, 60);
  return (
    <Figure title="Sweep heatmap: liftoff time versus time after liftoff"
            caption={`Each cell: the closest sampled approach for liftoff seconds ${heat.liftoff_bin_s} s wide (rows, from ${windowStart}) and ${fmt(heat.t_bin_s, 0)} s of flight (columns). ${heat.note}`}
            table={<Table head={["Liftoff +s", "T+ (s)", "Closest (km)", "Tier"]}
                          rows={sorted.map(([r, c, km, u]) => [`${r * heat.liftoff_bin_s}–${(r + 1) * heat.liftoff_bin_s - 1}`, `${fmt(c * heat.t_bin_s, 0)}–${fmt((c + 1) * heat.t_bin_s, 0)}`, fmt(km, 2), KIND_TEXT[kindOf(km, !!u)]])} />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img"
           aria-label={`${heat.cells.length} non-empty cells over ${heat.rows} liftoff bins and ${heat.cols} flight-time bins`}>
        <Hatches uid={uid} />
        <rect x={L} y={T} width={W - L - R} height={H - T - B} fill="none" stroke={GRID} />
        {shown.map(([r, c, km, u], i) => {
          const k = kindOf(km, !!u);
          return <rect key={i} x={L + c * cw} y={T + r * ch} width={Math.max(cw, 1)} height={Math.max(ch, 1)} fill={`url(#${uid}-${k})`} stroke={KIND_COLOUR[k]} strokeWidth="0.3" />;
        })}
        {[0, Math.floor(heat.rows / 2), heat.rows].map((r, i) => <text key={i} x={L - 4} y={T + r * ch + 3} fontSize="9" fill={AXIS} textAnchor="end" className="tabular-nums">+{(r * heat.liftoff_bin_s).toLocaleString()} s</text>)}
        {[0, Math.floor(heat.cols / 2), heat.cols].map((c, i) => <text key={i} x={L + c * cw} y={H - 7} fontSize="9" fill={AXIS} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="tabular-nums">T+{fmt(c * heat.t_bin_s, 0)} s</text>)}
      </svg>
      <Legend uid={uid} kinds={kinds} />
    </Figure>
  );
}

/* ── (5) Top objects: minimum miss versus radius ──────────────────────────────── */
export type TopItem = { name: string; km: number; radius: number | null; low: boolean };

export function TopObjects({ items }: { items: TopItem[] }) {
  const uid = useId().replace(/:/g, "");
  const rows = items.slice(0, 12);
  const W = 720, rowH = 20, L = 200, R = 70, H = rows.length * rowH + 22;
  const top = Math.max(1, ...rows.map((i) => Math.max(i.km, i.radius ?? 0))) * 1.05;
  const X = (km: number) => L + (km / top) * (W - L - R);
  const kinds = [...new Set(rows.map((i) => kindOf(i.km, i.low)))];
  return (
    <Figure title="Closest objects: minimum miss versus their screening radius"
            caption="Bar: the smallest sampled miss distance of each object; white tick: that object's screening radius (wider for older element sets and some classes)."
            table={<Table head={["Object", "Min miss (km)", "Radius (km)", "Tier"]}
                          rows={items.map((i) => [i.name, fmt(i.km, 2), i.radius == null ? "–" : fmt(i.radius, 0), KIND_TEXT[kindOf(i.km, i.low)]])} />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img" aria-label={`${rows.length} closest objects`}>
        <Hatches uid={uid} />
        {rows.map((i, n) => {
          const k = kindOf(i.km, i.low); const yy = 4 + n * rowH;
          return (
            <g key={n}>
              <text x={L - 8} y={yy + 12} fontSize="10" fill="#d1d5db" textAnchor="end">{i.name.length > 30 ? i.name.slice(0, 29) + "…" : i.name}</text>
              <rect x={L} y={yy + 2} width={Math.max(2, X(i.km) - L)} height={rowH - 7} fill={`url(#${uid}-${k})`} stroke={KIND_COLOUR[k]} strokeWidth="0.8" />
              {i.radius != null && <line x1={X(i.radius)} x2={X(i.radius)} y1={yy} y2={yy + rowH - 3} stroke="#f3f4f6" strokeWidth="1.5" />}
              <text x={W - R + 6} y={yy + 12} fontSize="10" fill="#9ca3af" className="tabular-nums">{fmt(i.km, 1)} km</text>
            </g>
          );
        })}
        <text x={L} y={H - 4} fontSize="9" fill={AXIS} className="tabular-nums">0 km</text>
        <text x={W - R} y={H - 4} fontSize="9" fill={AXIS} textAnchor="end" className="tabular-nums">{fmt(top, 0)} km</text>
      </svg>
      <Legend uid={uid} kinds={kinds} />
    </Figure>
  );
}

/* ── (6) Why objects are unresolved ───────────────────────────────────────────── */
/** Reasons are not distance tiers: neutral greys, told apart by hatch and text only. */
const GROUPS: { key: string; text: string; cats: string[]; grey: string; hatch: "dots" | "diag" | "cross" | "rev" }[] = [
  { key: "manoeuvring", text: "manoeuvring or drag-affected (position cannot be bounded)", cats: ["cannot_bound_position"], grey: "#9aa3b8", hatch: "dots" },
  { key: "radius", text: "screening radius would exceed 300 km", cats: ["radius_over_300_km"], grey: "#c4c9d4", hatch: "diag" },
  { key: "old", text: "element set older than 14 days", cats: ["stale_over_14d"], grey: "#7b8394", hatch: "cross" },
  { key: "other", text: "other (epoch after the screen, unreadable, or not propagating)", cats: ["epoch_after_screen", "unreadable_epoch", "does_not_propagate"], grey: "#e5e7eb", hatch: "rev" },
];

function ReasonHatches({ uid }: { uid: string }) {
  return (
    <defs>
      {GROUPS.map((g) => (
        <pattern key={g.key} id={`${uid}-${g.key}`} width="6" height="6" patternUnits="userSpaceOnUse"
                 patternTransform={g.hatch === "rev" ? "rotate(-45)" : "rotate(45)"}>
          <rect width="6" height="6" fill={g.grey} fillOpacity="0.22" />
          {g.hatch === "dots" && <circle cx="3" cy="3" r="1.1" fill={g.grey} />}
          {(g.hatch === "diag" || g.hatch === "rev") && <line x1="0" y1="0" x2="0" y2="6" stroke={g.grey} strokeWidth="1.6" />}
          {g.hatch === "cross" && <><line x1="0" y1="0" x2="0" y2="6" stroke={g.grey} strokeWidth="1.4" /><line x1="0" y1="0" x2="6" y2="0" stroke={g.grey} strokeWidth="1.4" /></>}
        </pattern>
      ))}
    </defs>
  );
}

export function UnresolvedReasons({ byCategory, total }: { byCategory: Record<string, number>; total: number }) {
  const uid = useId().replace(/:/g, "");
  const parts = GROUPS.map((g) => ({ ...g, n: g.cats.reduce((s, c) => s + (byCategory[c] ?? 0), 0) })).filter((g) => g.n > 0);
  const sum = parts.reduce((s, g) => s + g.n, 0) || 1;
  const W = 720, H = 34;
  let x0 = 0;
  return (
    <Figure title={`Why ${total.toLocaleString()} object(s) are unresolved`}
            caption="Counts per reason; an object can have more than one reason, so the parts can add up to more than the total. Unresolved objects block a CLEAR verdict."
            table={<Table head={["Reason", "Objects"]} rows={parts.map((g) => [g.text, g.n.toLocaleString()])} />}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block" role="img"
           aria-label={parts.map((g) => `${g.text}: ${g.n}`).join("; ")}>
        <ReasonHatches uid={uid} />
        {parts.map((g) => {
          const w = (g.n / sum) * W; const x = x0; x0 += w;
          return <rect key={g.key} x={x} y="0" width={w} height={H} fill={`url(#${uid}-${g.key})`} stroke="#000" strokeWidth="1" />;
        })}
      </svg>
      <ul className="mt-1.5 grid gap-1 text-[10.5px] text-gray-300 sm:grid-cols-2">
        {parts.map((g) => (
          <li key={g.key} className="flex items-center gap-1.5">
            <svg width="14" height="10" aria-hidden="true"><ReasonHatches uid={`${uid}k`} /><rect width="14" height="10" fill={`url(#${uid}k-${g.key})`} stroke={g.grey} strokeWidth="0.8" /></svg>
            <span className="tabular-nums text-white">{g.n.toLocaleString()}</span> {g.text}
          </li>
        ))}
      </ul>
    </Figure>
  );
}

/* ── Sets ─────────────────────────────────────────────────────────────────────── */
const nameOf = (e: { entity_name?: string | null; norad_id: number }) => `${e.entity_name ?? "NORAD"} (${e.norad_id})`;

function topFromEncounters(enc: ProvidedEncounter[], low: boolean): TopItem[] {
  const best = new Map<number, ProvidedEncounter>();
  enc.forEach((e) => { const b = best.get(e.norad_id); if (!b || e.miss_distance_km < b.miss_distance_km) best.set(e.norad_id, e); });
  return [...best.values()].map((e) => ({ name: nameOf(e), km: e.miss_distance_km, radius: e.screening_radius_km, low }));
}

export function V1Charts({ result }: { result: ProvidedScreenResult }) {
  const track = result.track ?? [];
  if (!track.length) return null;
  const enc = [...result.encounters.map((e) => ({ e, low: false })), ...result.low_confidence_encounters.map((e) => ({ e, low: true }))];
  const items: TimelineItem[] = enc.map(({ e, low }) => ({ t: e.t_sec, km: e.miss_distance_km, radius: e.screening_radius_km, rel: e.relative_velocity_km_s, name: nameOf(e), low }));
  // Resolved objects (they set the verdict) first, then low-confidence ones; each group by distance.
  const top = [...topFromEncounters(result.encounters, false).sort((a, b) => a.km - b.km),
               ...topFromEncounters(result.low_confidence_encounters, true).sort((a, b) => a.km - b.km)];
  return (
    <section aria-label="Charts" className="grid gap-3">
      <GroundTrack track={track} markers={items.map((i) => ({ t: i.t, km: i.km, name: i.name, low: i.low }))} />
      <AltitudeSpeed track={track} speedNote="inertial speed (TEME)." />
      {items.length > 0 && <EncounterTimeline items={items} radiusMin={result.screening_radius_km_min} duration={track[track.length - 1].t} />}
      {top.length > 0 && <TopObjects items={top} />}
      {result.unresolved_total > 0 && result.unresolved_by_category && <UnresolvedReasons byCategory={result.unresolved_by_category} total={result.unresolved_total} />}
    </section>
  );
}

export function V2Charts({ summary }: { summary: SweepSummary }) {
  const track = summary.track ?? [];
  const objs = summary.top_close_approach_objects ?? [];
  const items: TimelineItem[] = objs.map((o) => ({ t: o.at_t_sec, km: o.min_miss_km, radius: o.radius_km, rel: o.relative_velocity_km_s, name: `${o.name ?? "NORAD"} (${o.norad_id})`, low: false }));
  return (
    <section aria-label="Charts" className="grid gap-3">
      {track.length > 0 && <GroundTrack track={track} markers={items.map((i) => ({ t: i.t, km: i.km, name: i.name, low: false }))} />}
      {track.length > 0 && <AltitudeSpeed track={track} speedNote="inertial speed (the Earth-fixed velocity plus Earth rotation); the ground track is fixed relative to the launch site for every liftoff time." />}
      {items.length > 0 && <EncounterTimeline items={items} radiusMin={75} duration={track[track.length - 1]?.t ?? 0} />}
      {summary.heatmap && summary.heatmap.cells.length > 0 && <SweepHeatmap heat={summary.heatmap} windowStart={summary.window_utc.start} />}
      {items.length > 0 && <TopObjects items={items.map((i) => ({ name: i.name, km: i.km, radius: i.radius, low: false })).sort((a, b) => a.km - b.km)} />}
      {summary.unresolved_total > 0 && summary.unresolved_by_category && <UnresolvedReasons byCategory={summary.unresolved_by_category} total={summary.unresolved_total} />}
    </section>
  );
}
