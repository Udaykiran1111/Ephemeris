import { useState } from "react";
import type { ProvidedScreenResult, SweepInterval, SweepSummary } from "../../api";
import SweepStrip from "./SweepStrip";
import {
  closestIndex, formatDuration, formatIst, formatUtc, noClearLine, percent, secondToIso,
} from "./sweepStripModel";

/** Step 14 section 4 wording, shown before any result too (the server repeats it in every result). */
export const CONJUNCTION_ASSESSMENT_WARNING =
  "Not for conjunction assessment. Ephemeris screens against public general-perturbations element sets " +
  "(TLE/OMM). Their accuracy is not sufficient for conjunction assessment or collision-avoidance decisions. " +
  "Spacecraft operators should contact the 18th Space Defense Squadron (18 SDS) through Space-Track.org for " +
  "conjunction assessment. Not for safety-of-life use.";

export function WarningBox({ text = CONJUNCTION_ASSESSMENT_WARNING }: { text?: string }) {
  return (
    <div className="rounded-lg border border-[#ec835a]/50 bg-black px-4 py-2.5 text-[12px] leading-relaxed text-gray-100" role="note">
      <span className="font-semibold text-[#ec835a]">⚠ </span>{text}
    </div>
  );
}

const VERDICT_TITLE = {
  CLOSE_APPROACH: "Inside screening radius",
  CANNOT_SCREEN: "Cannot be CLEAR",
  CLEAR: "No qualifying encounter",
} as const;

function IntervalTable({ title, rows, total, empty, lowConfidence = false }: {
  title: string; rows: SweepInterval[]; total: number; empty: string; lowConfidence?: boolean;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 12);
  return (
    <section className="rounded-xl border border-white/10 bg-black px-4 py-3">
      <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400 mb-2">{title} ({total.toLocaleString()})</h3>
      {rows.length === 0 ? (
        <p className="text-[11px] text-gray-400">{empty}</p>
      ) : (
        <>
          <table className="w-full text-[11px] font-mono tabular-nums">
            <thead className="text-gray-500 text-left">
              <tr><th className="font-normal pr-3">Start (UTC / IST)</th><th className="font-normal pr-3">End (UTC / IST)</th>
                <th className="font-normal pr-3">Length</th><th className="font-normal pr-3">Objects</th><th className="font-normal">Closest</th></tr>
            </thead>
            <tbody>
              {shown.map((iv) => {
                const o = iv.objects[0];
                return (
                  <tr key={iv.start_utc} className="border-t border-white/5 align-top">
                    <td className="pr-3 py-1 text-gray-200">{formatUtc(iv.start_utc).slice(11)}<br /><span className="text-gray-500">{formatIst(iv.start_utc).slice(11)}</span></td>
                    <td className="pr-3 py-1 text-gray-200">{formatUtc(iv.end_utc).slice(11)}<br /><span className="text-gray-500">{formatIst(iv.end_utc).slice(11)}</span></td>
                    <td className="pr-3 py-1">{formatDuration(iv.liftoff_seconds)}</td>
                    <td className="pr-3 py-1">{iv.objects_total.toLocaleString()}</td>
                    <td className="py-1 font-sans">
                      {o ? <>{o.name ?? `NORAD ${o.norad_id}`} <span className="text-gray-500">({o.norad_id})</span>: {o.min_miss_km.toFixed(1)} km
                        <span className="text-gray-500"> · T+{o.at_t_sec} s · {lowConfidence ? `listed within ${o.radius_km} km (no radius claimed)` : `radius ${o.radius_km} km`} · set {o.element_age_days} d old</span></> : "–"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {rows.length > 12 && (
            <button className="mt-1 text-[10.5px] text-gray-400 underline underline-offset-2 hover:text-white" onClick={() => setAll((a) => !a)}>
              {all ? "Show fewer" : `Show all ${rows.length.toLocaleString()} listed`}
            </button>
          )}
          {total > rows.length && <p className="text-[10.5px] text-gray-500 mt-1">{(total - rows.length).toLocaleString()} more not listed (cap).</p>}
        </>
      )}
    </section>
  );
}

export default function SweepResults({ summary, loadDetail }: {
  summary: SweepSummary;
  loadDetail?: (liftoffUtc: string) => Promise<ProvidedScreenResult & { liftoff_utc: string }>;
}) {
  const [detail, setDetail] = useState<(ProvidedScreenResult & { liftoff_utc: string }) | null>(null);
  const [detailState, setDetailState] = useState<string | null>(null);
  const total = summary.liftoff_times;
  const c = summary.liftoff_seconds;
  const tiers = summary.closest_approach_per_second.tiers;
  const line = noClearLine(summary.unresolved_total);
  const lowIdx = closestIndex(summary.low_confidence_closest_per_second.km);
  const lowNorad = lowIdx !== null ? summary.low_confidence_closest_per_second.norad_id[lowIdx] : null;
  const lowObj = lowNorad !== null ? summary.objects_lookup[String(lowNorad)] : null;
  const resIdx = closestIndex(summary.closest_approach_per_second.km);
  const resNorad = resIdx !== null ? summary.closest_approach_per_second.norad_id[resIdx] : null;
  const resObj = resNorad !== null ? summary.objects_lookup[String(resNorad)] : null;

  const open = async (k: number) => {
    const iso = secondToIso(summary.window_utc.start, k);
    if (!loadDetail) {
      setDetailState(`${formatUtc(iso)} · the full result for one second is available from a live sweep.`);
      return;
    }
    setDetailState(`Loading ${formatUtc(iso)}…`);
    try {
      setDetail(await loadDetail(iso));
      setDetailState(null);
    } catch (e: any) {
      setDetailState(e.message || "Could not load this second.");
    }
  };

  return (
    <div className="space-y-3">
      <WarningBox text={summary.warning} />
      <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
        <span className="border border-white/20 rounded-md px-2 py-0.5 text-gray-200">{summary.label}</span>
        <span className="border border-white/15 rounded-md px-2 py-0.5 text-gray-300" title={summary.radius_model}>
          {summary.radius_model_name} · element sets ≤ {summary.max_element_age_days} d
        </span>
        {summary.synthetic_banner && <span className="border border-[#c9b48c]/60 rounded-md px-2 py-0.5 text-[#c9b48c] font-semibold">{summary.synthetic_banner}</span>}
      </div>

      <section className="rounded-xl border border-white/10 bg-black px-4 py-3 space-y-2">
        {line && <p className="text-[12.5px] text-gray-100 font-medium">{line}</p>}
        {summary.unresolved_banner && <p className="text-[11.5px] text-gray-300 leading-snug">{summary.unresolved_banner}</p>}
        <p className="text-[11.5px] text-gray-300 leading-snug">{summary.window_statement}</p>
        <div className="grid grid-cols-3 gap-2 pt-1">
          {(["CLOSE_APPROACH", "CANNOT_SCREEN", "CLEAR"] as const).map((v) => (
            <div key={v} className="rounded-lg border border-white/10 px-3 py-2">
              <div className="text-[10px] uppercase tracking-[0.12em] text-gray-400">{VERDICT_TITLE[v]}</div>
              <div className="text-[15px] text-white font-mono tabular-nums">{c[v].toLocaleString()} <span className="text-[11px] text-gray-400">s · {percent(c[v], total)}</span></div>
            </div>
          ))}
        </div>
        <p className="text-[10.5px] text-gray-400 font-mono tabular-nums">
          Closest per second: under 10 km {tiers.under_10_km.toLocaleString()} s ({percent(tiers.under_10_km, total)}) ·
          10–25 km {tiers["10_to_25_km"].toLocaleString()} s ({percent(tiers["10_to_25_km"], total)}) ·
          25 km to radius {tiers["25_km_to_radius"].toLocaleString()} s ({percent(tiers["25_km_to_radius"], total)}) ·
          none inside {tiers.none_inside_radius.toLocaleString()} s
        </p>
      </section>

      <section className="rounded-xl border border-white/10 bg-black px-4 py-3">
        <SweepStrip summary={summary} onSelect={open} />
        <div className="mt-2 space-y-0.5 text-[11px] text-gray-300">
          {resIdx !== null && resNorad !== null && (
            <p>Closest approach inside the radius: <span className="font-mono tabular-nums">{summary.closest_approach_per_second.km[resIdx]?.toFixed(1)} km</span> — {resObj?.name ?? `NORAD ${resNorad}`} (NORAD {resNorad}), liftoff {formatUtc(secondToIso(summary.window_utc.start, resIdx))} / {formatIst(secondToIso(summary.window_utc.start, resIdx)).slice(11)}</p>
          )}
          {lowIdx !== null && lowNorad !== null && (
            <p className="text-gray-400">Closest low-confidence approach (unresolved object): <span className="font-mono tabular-nums">{summary.low_confidence_closest_per_second.km[lowIdx]?.toFixed(1)} km</span> — {lowObj?.name ?? `NORAD ${lowNorad}`} (NORAD {lowNorad}{lowObj?.unbounded ? `, ${lowObj.unbounded}` : ""}), liftoff {formatUtc(secondToIso(summary.window_utc.start, lowIdx))} / {formatIst(secondToIso(summary.window_utc.start, lowIdx)).slice(11)}. Never blocking.</p>
          )}
        </div>
      </section>

      {(detail || detailState) && (
        <section className="rounded-xl border border-white/10 bg-black px-4 py-3 space-y-2">
          {detailState && <p className="text-[11px] text-gray-400">{detailState}</p>}
          {detail && (
            <>
              <WarningBox text={(detail as any).warning} />
              <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">
                Liftoff {formatUtc(detail.liftoff_utc)} · {formatIst(detail.liftoff_utc).slice(11)} — {VERDICT_TITLE[detail.outcome]}
              </h3>
              <p className="text-[12px] text-gray-100">{detail.statement}</p>
              {detail.encounters.length > 0 && (
                <table className="w-full text-[11px] font-mono tabular-nums">
                  <thead className="text-gray-500 text-left"><tr><th className="font-normal">Object</th><th className="font-normal">Miss</th><th className="font-normal">T+</th><th className="font-normal">Radius</th></tr></thead>
                  <tbody>
                    {detail.encounters.slice(0, 10).map((e) => (
                      <tr key={e.norad_id} className="border-t border-white/5"><td className="font-sans">{e.entity_name ?? e.norad_id} ({e.norad_id})</td><td>{e.miss_distance_km.toFixed(2)} km</td><td>{e.t_sec} s</td><td>{e.screening_radius_km} km</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
        </section>
      )}

      <IntervalTable title="Blocked intervals: inside the screening radius" rows={summary.blocked_intervals}
                     total={summary.blocked_intervals_total} empty="No liftoff second has a resolved object inside its screening radius." />
      <IntervalTable title="Low-confidence intervals: unresolved objects, never blocking" rows={summary.low_confidence_intervals}
                     total={summary.low_confidence_intervals_total} empty="No unresolved object comes within the 75 km listing radius." lowConfidence />

      <section className="rounded-xl border border-white/10 bg-black px-4 py-3 text-[10.5px] text-gray-400 space-y-1">
        <p>{summary.fixed_azimuth_assumption}</p>
        <p>{summary.frame_conversion.statement}</p>
        <p title={summary.radius_model}>Screening radius model: {summary.radius_model}</p>
        {summary.not_screened_note && <p>{summary.not_screened_note}</p>}
        <p>Objects in the altitude band: {summary.objects_screened.toLocaleString()} · window {formatUtc(summary.window_utc.start)} – {formatUtc(summary.window_utc.end).slice(11)} ({formatIst(summary.window_utc.start).slice(11)} – {formatIst(summary.window_utc.end).slice(11)})</p>
      </section>
    </div>
  );
}
