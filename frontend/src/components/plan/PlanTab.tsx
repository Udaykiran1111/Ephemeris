import { V1Charts } from "./PlanCharts";
import { useEffect, useMemo, useState } from "react";
import {
  createScreen,
  exportScreen,
  getScreen,
  listScreens,
  MAX_TRAJECTORY_FILE_BYTES,
  ProvidedScreenResult,
  ProvidedTrajectoryRejected,
  SavedScreen,
  SavedScreenSummary,
  TrajectoryCheck,
  uploadTrajectory,
  validateOemFile,
} from "../../api";
import LaunchPlanPanel from "../LaunchPlanPanel";
import SweepPanel from "./SweepPanel";
import { WarningBox } from "./SweepResults";
import { exampleTrajectory, validateProvidedText } from "./providedValidation";

/**
 * Plan tab, OEM-first (Step 8c).
 *
 * Input: Provided Trajectory V1 (TEME JSON) with inline validation. CCSDS OEM
 * upload is shown but disabled until Step 7. Launch time is locked to the
 * trajectory's reference epoch. The result shows the catalogue-freshness check
 * first, then the verdict. CLEAR is worded "No qualifying encounter in the
 * available catalogue at this sampling resolution" (server text).
 *
 * The vehicle simulator (machine planner) is parked behind
 * VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true.
 */
const LEGACY_ENABLED = import.meta.env.VITE_ENABLE_LEGACY_TRAJECTORY_TIERS === "true";

const CATEGORY_TEXT: Record<string, string> = {
  stale_over_14d: "element set > 14 d old",
  epoch_after_screen: "epoch after screen time",
  unreadable_epoch: "epoch unreadable",
  does_not_propagate: "does not propagate",
  cannot_bound_position: "manoeuvring or drag-affected: public element set cannot bound position",
  radius_over_300_km: "screening radius would exceed 300 km: public element set cannot bound position",
};

const STATE_DOT: Record<string, string> = { OK: "bg-emerald-500", DEGRADED: "bg-amber-400", STALE: "bg-red-500" };

const OUTCOME_STYLE: Record<ProvidedScreenResult["outcome"], { box: string; word: string; title: string }> = {
  CLEAR: { box: "border-[#3987e5]/50 bg-[#3987e5]/10", word: "text-[#7fb2f0]", title: "No qualifying encounter" },
  CLOSE_APPROACH: { box: "border-[#ec835a]/60 bg-[#ec835a]/10", word: "text-[#ec835a]", title: "Inside screening radius" },
  CANNOT_SCREEN: { box: "border-white/20 bg-white/[0.04]", word: "text-gray-200", title: "Cannot screen" },
};

function Card({ title, step, children }: { title: string; step?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-white/10 bg-black/25 px-4 py-3">
      <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400 mb-2">
        {step && <span className="text-gray-500 mr-1.5">{step}</span>}
        {title}
      </h3>
      {children}
    </section>
  );
}

function Row({ k, v, title }: { k: string; v: React.ReactNode; title?: string }) {
  return (
    <div className="flex justify-between gap-3 py-0.5 text-[11.5px]" title={title}>
      <span className="text-gray-400">{k}</span>
      <span className="text-gray-100 font-mono tabular-nums text-right">{v}</span>
    </div>
  );
}

export default function PlanTab() {
  const [mode, setMode] = useState<"locked" | "sliding">("locked");
  const [text, setText] = useState("");
  const [result, setResult] = useState<ProvidedScreenResult | null>(null);
  const [serverIssues, setServerIssues] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [debounced, setDebounced] = useState(text);
  const [showLegacy, setShowLegacy] = useState(false);
  const [showUnresolved, setShowUnresolved] = useState(false);
  // Step 7: OEM upload + persisted screens.
  const [source, setSource] = useState<"json" | "oem">("json");
  const [oemFile, setOemFile] = useState<{ name: string; size: number; raw: string } | null>(null);
  const [oemCheck, setOemCheck] = useState<TrajectoryCheck | null>(null);
  const [oemChecking, setOemChecking] = useState(false);
  // OEM screening window (UTC, "YYYY-MM-DDTHH:MM"); empty = server default (first 2 hours of the usable span)
  const [winStart, setWinStart] = useState("");
  const [winEnd, setWinEnd] = useState("");
  const oemWindow = { start: winStart ? `${winStart}:00Z` : undefined, end: winEnd ? `${winEnd}:00Z` : undefined };
  const recheckWindow = async () => {
    if (!oemFile?.raw) return;
    setOemChecking(true);
    try {
      setOemCheck(await validateOemFile(oemFile.raw, oemWindow));
    } catch (e: any) {
      setOemCheck({ ok: false, errors: [e.message || "Validation failed"], notes: [], sha256: null, metadata: {}, summary: null });
    } finally {
      setOemChecking(false);
    }
  };
  const [saved, setSaved] = useState<SavedScreen | null>(null);
  const [history, setHistory] = useState<SavedScreenSummary[]>([]);

  const refreshHistory = () => listScreens(8).then(setHistory).catch(() => setHistory([]));
  useEffect(() => {
    refreshHistory();
  }, []);

  const onOemSelected = async (file: File | undefined) => {
    if (!file) return;
    setSource("oem");
    setResult(null);
    setSaved(null);
    setServerIssues([]);
    if (file.size > MAX_TRAJECTORY_FILE_BYTES) {
      setOemFile({ name: file.name, size: file.size, raw: "" });
      setOemCheck({ ok: false, errors: [`File is ${file.size.toLocaleString()} bytes; the limit is ${MAX_TRAJECTORY_FILE_BYTES.toLocaleString()} bytes.`], notes: [], sha256: null, metadata: {}, summary: null });
      return;
    }
    const raw = await file.text();
    setOemFile({ name: file.name, size: file.size, raw });
    setWinStart("");
    setWinEnd("");
    setOemChecking(true);
    try {
      setOemCheck(await validateOemFile(raw));
    } catch (e: any) {
      setOemCheck({ ok: false, errors: [e.message || "Validation failed"], notes: [], sha256: null, metadata: {}, summary: null });
    } finally {
      setOemChecking(false);
    }
  };

  useEffect(() => {
    const id = setTimeout(() => setDebounced(text), 250);
    return () => clearTimeout(id);
  }, [text]);
  const validation = useMemo(() => validateProvidedText(debounced), [debounced]);

  const sourceReady = source === "oem" ? !!(oemCheck?.ok && oemFile?.raw) : validation.ok;

  const run = async () => {
    if (!sourceReady) return;
    setRunning(true);
    setError(null);
    setServerIssues([]);
    setResult(null);
    setSaved(null);
    try {
      setShowUnresolved(false);
      // Store the exact bytes (immutable, SHA-256), then screen the stored trajectory; the result is persisted.
      const stored = source === "oem" ? await uploadTrajectory(oemFile!.raw, "oem", oemWindow) : await uploadTrajectory(text, "json");
      const screen = await createScreen(stored.sha256, source === "oem" ? oemWindow : undefined);
      setSaved(screen);
      setResult(screen.result);
      refreshHistory();
    } catch (e: any) {
      if (e instanceof ProvidedTrajectoryRejected) setServerIssues(e.issues);
      else setError(e.message || "Screening failed");
    } finally {
      setRunning(false);
    }
  };

  const epoch = source === "oem" ? oemCheck?.summary?.reference_epoch_utc : validation.summary?.epoch;

  const [exportMsg, setExportMsg] = useState<string | null>(null);
  const exportSaved = async (id: number) => {
    setExportMsg(null);
    try {
      const blob = await exportScreen(id);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `ephemeris_screen_${id}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e: any) {
      setExportMsg(String(e?.message ?? e).includes("403") ? "Owner-only screens cannot be exported (Space-Track User Agreement)." : "Export failed.");
    }
  };

  const openSaved = async (id: number) => {
    setError(null);
    try {
      const s = await getScreen(id);
      if (!s.result || !(s.result as any).freshness) {
        setError(`Saved record #${id} is not a complete screen result (for example a migration verification row).`);
        return;
      }
      setSaved(s);
      setResult(s.result);
      setShowUnresolved(false);
    } catch (e: any) {
      setError(e.message || "Could not load saved screen");
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0 text-gray-300">
      <header className="flex items-start justify-between gap-4 pb-3 border-b border-white/10">
        <div>
          <h2 className="text-[16px] font-semibold text-white">Launch screening · provided trajectory</h2>
          <p className="text-[11.5px] text-gray-400 mt-0.5">
            {mode === "locked"
              ? "Screen one supplied TEME trajectory against the public catalogue at its reference epoch."
              : "Planning pre-check: sweep every liftoff second of a window for an Earth-fixed, launch-relative trajectory."}
          </p>
          <div className="mt-2 inline-flex rounded-md border border-white/15 overflow-hidden text-[11px]" role="tablist" aria-label="Input mode">
            {([["locked", "Locked time (V1 TEME / OEM)"], ["sliding", "Sliding window (V2 Earth-fixed)"]] as const).map(([m, label]) => (
              <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                      className={`px-2.5 py-1 ${mode === m ? "bg-white/15 text-white" : "text-gray-400 hover:text-white"}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <span className="text-[10.5px] text-gray-400 border border-white/15 rounded-md px-2 py-1 shrink-0">
          TLE-based screening, not operational
        </span>
      </header>

      {mode === "sliding" ? <SweepPanel /> : (
      <div className="flex-1 min-h-0 grid grid-cols-[440px_1fr] gap-5 pt-4">
        {/* ── Input column ── */}
        <div className="min-h-0 overflow-y-auto panel-scroll pr-1 pt-0.5 pb-2 space-y-3">
          <Card title="CCSDS OEM upload (KVN)" step="A">
            <label
              className={`rounded-lg border border-dashed px-3 py-2 flex items-center gap-3 cursor-pointer select-none transition-colors ${
                source === "oem" ? "border-[#3987e5]/60 bg-[#3987e5]/[0.06]" : "border-white/20 hover:border-white/40"
              }`}
            >
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-gray-300 shrink-0" aria-hidden="true">
                <path d="M10 13V4M6.5 7.5 10 4l3.5 3.5M4 13v2.5h12V13" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <div className="text-[11.5px] min-w-0">
                <div className="text-gray-100 truncate">{oemFile ? oemFile.name : "Choose an OEM file (.oem / .txt / .kvn)"}</div>
                <div className="text-gray-400">
                  {oemFile ? `${oemFile.size.toLocaleString()} bytes` : "EARTH · TEME · UTC · one segment · ≤ 5 MB"}
                </div>
              </div>
              <input
                type="file"
                accept=".oem,.txt,.kvn,text/plain"
                aria-label="OEM file"
                className="sr-only"
                onChange={(e) => {
                  onOemSelected(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
            </label>
            <div className="mt-2" aria-live="polite">
              {oemChecking && <p className="text-[11px] text-gray-400">Validating…</p>}
              {!oemChecking && oemCheck && oemCheck.ok && oemCheck.summary && (
                <div className="text-[11px] text-emerald-300/90">
                  ✓ Valid OEM · {oemCheck.summary.object_name ?? "object"} · {oemCheck.summary.states} states ·{" "}
                  {oemCheck.summary.duration_s} s · max gap {oemCheck.summary.max_gap_s} s{oemCheck.summary.synthetic ? " · SYNTHETIC" : ""}
                  {oemCheck.sha256 && <span className="text-gray-500 font-mono"> · sha256 {oemCheck.sha256.slice(0, 12)}…</span>}
                </div>
              )}
              {oemFile?.raw && (
                <fieldset className="text-[11px] text-gray-300 border border-white/10 rounded px-2 py-2 space-y-1">
                  <legend className="px-1 text-gray-400">Screening window (UTC)</legend>
                  <p className="text-gray-500">
                    One screen covers one slice of the file: by default the first 2 hours of its usable span, at most
                    5 h 33 min. The slice screened is stated in the result.
                    {oemCheck?.summary?.file && ` File: ${oemCheck.summary.file.usable_start_utc} – ${oemCheck.summary.file.usable_stop_utc}.`}
                  </p>
                  <div className="flex flex-wrap items-end gap-2">
                    <label className="flex flex-col">Start
                      <input type="datetime-local" value={winStart} onChange={(e) => setWinStart(e.target.value)}
                             className="bg-black border border-white/20 px-1 py-0.5 tabular-nums" aria-label="Screening window start, UTC" />
                    </label>
                    <label className="flex flex-col">End
                      <input type="datetime-local" value={winEnd} onChange={(e) => setWinEnd(e.target.value)}
                             className="bg-black border border-white/20 px-1 py-0.5 tabular-nums" aria-label="Screening window end, UTC" />
                    </label>
                    <button type="button" onClick={recheckWindow} disabled={oemChecking}
                            className="border border-white/30 px-2 py-0.5 hover:bg-white/10">Check window</button>
                    {(winStart || winEnd) && (
                      <button type="button" onClick={() => { setWinStart(""); setWinEnd(""); }}
                              className="text-gray-400 underline">Use default</button>
                    )}
                  </div>
                </fieldset>
              )}
              {!oemChecking && oemCheck && !oemCheck.ok && (
                <ul className="text-[11px] text-amber-200 space-y-0.5 list-disc pl-4">
                  {oemCheck.errors.slice(0, 8).map((e) => <li key={e}>{e}</li>)}
                  {oemCheck.errors.length > 8 && <li>+{oemCheck.errors.length - 8} more</li>}
                </ul>
              )}
              {!oemChecking && oemCheck && oemCheck.notes.length > 0 && (
                <ul className="mt-1 text-[10.5px] text-gray-400 space-y-0.5 list-disc pl-4">
                  {oemCheck.notes.map((n) => <li key={n}>{n}</li>)}
                </ul>
              )}
              {source === "oem" && (
                <button onClick={() => setSource("json")} className="mt-1 text-[10.5px] text-gray-400 underline underline-offset-2 hover:text-white">
                  Use the JSON input instead
                </button>
              )}
            </div>
          </Card>

          <Card title={`Provided Trajectory V1 · TEME JSON${source === "json" ? " (active input)" : ""}`} step="B">
            <div className="flex flex-wrap gap-1.5 mb-2">
              <button onClick={() => { setSource("json"); setText(exampleTrajectory(550, 53)); }} className="text-[10.5px] px-2 py-1 rounded-md border border-white/15 hover:bg-white/10">
                Insert example: 550 km arc
              </button>
              <button onClick={() => { setSource("json"); setText(exampleTrajectory(3000, 30)); }} className="text-[10.5px] px-2 py-1 rounded-md border border-white/15 hover:bg-white/10">
                Insert example: 3,000 km arc
              </button>
              <button onClick={() => { setText(""); setResult(null); setServerIssues([]); }} className="text-[10.5px] px-2 py-1 rounded-md text-gray-400 hover:text-white">
                Clear
              </button>
            </div>
            <textarea
              value={text}
              onChange={(e) => { setSource("json"); setText(e.target.value); }}
              spellCheck={false}
              aria-label="Provided trajectory JSON"
              aria-invalid={!validation.ok && !!debounced.trim()}
              placeholder='{"reference_frame": "TEME", "reference_epoch_utc": "…Z", "time_convention": "seconds_since_reference_epoch", "position_units": "km", "velocity_units": "km/s", "points": [{"t_sec": 0, "pos_eci_km": [x, y, z], "vel_eci_kms": [vx, vy, vz]}, …]}'
              className="w-full h-32 resize-y rounded-lg bg-black/50 border border-white/10 focus:border-white/30 outline-none p-2.5 font-mono text-[10.5px] text-gray-200 placeholder-gray-600"
            />
            <p className="text-[10px] text-gray-500 mt-1">Examples are synthetic two-body arcs (epoch = current minute, flagged "synthetic": true), not real vehicles.</p>

            <div className="mt-2.5" aria-live="polite">
              {validation.ok && validation.summary ? (
                <div className="text-[11px] text-emerald-300/90">
                  ✓ Valid · {validation.summary.points} states · {validation.summary.durationS} s · max gap {validation.summary.maxGapS} s ·
                  max altitude {Math.round(validation.summary.maxAltKm).toLocaleString()} km{validation.summary.synthetic ? " · SYNTHETIC" : ""}
                </div>
              ) : debounced.trim() ? (
                <ul className="text-[11px] text-amber-200 space-y-0.5 list-disc pl-4">
                  {validation.errors.slice(0, 8).map((e) => <li key={e}>{e}</li>)}
                  {validation.errors.length > 8 && <li>+{validation.errors.length - 8} more</li>}
                </ul>
              ) : (
                <p className="text-[11px] text-gray-500">{validation.errors[0]}</p>
              )}
              {serverIssues.length > 0 && (
                <ul className="mt-2 text-[11px] text-amber-200 space-y-0.5 list-disc pl-4">
                  <li className="list-none -ml-4 text-gray-400">Rejected by the server:</li>
                  {serverIssues.map((e) => <li key={e}>{e}</li>)}
                </ul>
              )}
            </div>
          </Card>

          <Card title="Launch time" step="C">
            <div className="flex items-center gap-2 rounded-lg bg-black/40 border border-white/10 px-3 py-2">
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-gray-400" aria-hidden="true">
                <rect x="3" y="7" width="10" height="7" rx="1.5" />
                <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
              </svg>
              <span className="font-mono text-[12px] text-gray-100">{epoch ? epoch.replace("T", " ").replace("Z", " UTC") : "— set by the trajectory's reference epoch"}</span>
              <span className="ml-auto text-[10px] uppercase tracking-wider text-gray-500">locked</span>
            </div>
            <p className="text-[10.5px] text-gray-400 mt-2 leading-snug">
              Locked to the trajectory's reference epoch. A provided TEME ephemeris is an absolute sequence of states; shifting
              it to another liftoff time would not describe a physically valid trajectory, so it is screened only at the time
              it was generated for.
            </p>
          </Card>

          <button
            onClick={run}
            disabled={!sourceReady || running}
            className="w-full py-2.5 rounded-lg bg-[#3987e5] text-white text-[12.5px] font-semibold disabled:bg-white/10 disabled:text-gray-500 hover:bg-[#2a78d6] transition-colors"
          >
            {running ? "Saving and screening… (freshness check, then sampled screen)" : `Screen ${source === "oem" ? "OEM file" : "JSON trajectory"} against catalogue`}
          </button>

          <Card title="Saved screens">
            {history.length === 0 ? (
              <p className="text-[11px] text-gray-500">No saved screens yet. Every screen is stored with its trajectory hash and catalogue snapshot.</p>
            ) : (
              <ul className="space-y-0.5" aria-label="Saved screens">
                {history.map((h) => (
                  <li key={h.screen_id} className="flex items-center gap-1">
                    <button
                      onClick={() => openSaved(h.screen_id)}
                      aria-pressed={saved?.screen_id === h.screen_id}
                      className={`w-full text-left px-2 py-1 rounded-md text-[11px] flex items-center gap-2 ${
                        saved?.screen_id === h.screen_id ? "bg-white/[0.1]" : "hover:bg-white/[0.06]"
                      }`}
                    >
                      <span className="font-mono text-gray-400">#{h.screen_id}</span>
                      <span className="text-gray-200 truncate">{h.object_name ?? (h.source_format === "OEM" ? "OEM" : "JSON")}</span>
                      {h.synthetic && <span className="text-[#c9b48c] font-semibold">SYNTHETIC</span>}
                      <span className="ml-auto text-gray-400" title={h.verdict}>
                        {(OUTCOME_STYLE[h.verdict as ProvidedScreenResult["outcome"]]?.title ?? h.verdict).toLowerCase()}
                      </span>
                      <span className="text-gray-500 font-mono">{h.created_at.slice(5, 16).replace("T", " ")}</span>
                    </button>
                    <button onClick={() => exportSaved(h.screen_id)} title="Download JSON (with the 18 SDS warning)"
                            className="shrink-0 text-[10.5px] text-gray-400 underline underline-offset-2 hover:text-white">
                      Export
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {exportMsg && <p className="mt-1 text-[10.5px] text-amber-200">{exportMsg}</p>}
          </Card>

          <div className="text-[10.5px] text-gray-500 border-t border-white/10 pt-2">
            {LEGACY_ENABLED ? (
              <button onClick={() => setShowLegacy((s) => !s)} className="underline underline-offset-2 hover:text-gray-300">
                {showLegacy ? "Hide" : "Show"} legacy vehicle simulator (parked)
              </button>
            ) : (
              <span title="Enable with VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true">Vehicle simulator parked (legacy-tiers flag off).</span>
            )}
          </div>
        </div>

        {/* ── Result column ── */}
        <div className="min-h-0 overflow-y-auto panel-scroll pr-1 space-y-4">
          {LEGACY_ENABLED && showLegacy ? (
            <div className="h-full min-h-[480px]"><LaunchPlanPanel /></div>
          ) : !result ? (
            <div className="h-full grid place-items-center text-center text-[12px] text-gray-500 px-10">
              {error ? <span className="text-amber-300">{error}</span> : running ? "Checking catalogue freshness and screening…" : "Paste or insert a trajectory, then screen it. The catalogue-freshness check is shown before the result."}
            </div>
          ) : (
            <>
              {saved && (
                <div className="rounded-lg border border-white/10 bg-black/25 px-4 py-2 text-[11px] text-gray-400 leading-relaxed">
                  <span className="text-gray-200">Saved screen #{saved.screen_id}</span> · {saved.created_at.slice(0, 19).replace("T", " ")} UTC ·
                  trajectory <span className="font-mono">sha256 {saved.trajectory_sha256.slice(0, 16)}…</span>
                  {saved.source_format && <> ({saved.source_format}{saved.state_count ? `, ${saved.state_count} states` : ""})</>} ·
                  catalogue snapshot:{" "}
                  {Object.entries(saved.catalogue_snapshot?.feeds ?? {})
                    .map(([g, f]) => `${g} #${f.ingestion_run_row_id}`)
                    .join(", ") || "none"}
                </div>
              )}
              <Card title="Catalogue freshness (checked first)" step="1">
                <div className="flex items-center gap-2 mb-2 text-[12px]">
                  <span className={`w-2.5 h-2.5 rounded-full ${STATE_DOT[result.freshness.ingestion_state ?? ""] ?? "bg-gray-500"}`} aria-hidden="true" />
                  <span className="text-gray-100">{result.freshness.ingestion_label ?? "Ingestion status unknown"}</span>
                  {result.freshness.last_success_at && (
                    <span className="text-gray-500">· last success {result.freshness.last_success_at.slice(0, 16).replace("T", " ")} UTC</span>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-x-6">
                  <Row k="Objects that reach this altitude band" v={result.freshness.objects_in_altitude_band.toLocaleString()} title="Perigee at or below the trajectory's maximum altitude + 100 km" />
                  <Row k="Element sets ≤ 3 d old at launch time" v={result.freshness.current_le_3d.toLocaleString()} />
                  <Row k="3–14 d old" v={result.freshness.aging_3_to_14d.toLocaleString()} />
                  <Row k="Older than 14 d (blocks CLEAR)" v={result.freshness.stale_over_14d.toLocaleString()} />
                  <Row k="Epoch after launch time" v={result.freshness.epoch_after_screen_time.toLocaleString()} />
                  <Row k="Decayed before launch (excluded)" v={result.freshness.decayed_before_epoch_excluded.toLocaleString()} />
                  <Row
                    k="No element set (not screened)"
                    v={typeof result.freshness.no_element_set_not_screened === "number"
                      ? result.freshness.no_element_set_not_screened.toLocaleString() : "not recorded"}
                    title="Catalogued objects not decayed by the launch time that have no element set in Ephemeris; their positions are unknown"
                  />
                </div>
              </Card>

              <Card title="Result" step="2">
                {result.synthetic_banner && (
                  <p className="mb-2 inline-block border border-[#c9b48c]/60 rounded-md px-2 py-0.5 text-[11px] text-[#c9b48c] font-semibold"
                     data-testid="synthetic-banner">
                    {result.synthetic_banner}
                  </p>
                )}
                <div className="mb-3"><WarningBox text={result.warning} /></div>
                <div className={`rounded-lg border px-4 py-3 ${OUTCOME_STYLE[result.outcome].box}`} role="status">
                  <div className={`text-[11px] uppercase tracking-[0.14em] font-semibold ${OUTCOME_STYLE[result.outcome].word}`}>
                    {OUTCOME_STYLE[result.outcome].title}
                  </div>
                  <p className="text-[13px] text-gray-100 mt-1 leading-snug">{result.statement}</p>
                  {result.outcome === "CLOSE_APPROACH" && (
                    <p className="text-[11px] text-gray-300 mt-1.5">
                      The screening radius (at least {result.screening_radius_km_min} km; {result.radius_model_name ?? "radius-v2"}) is a
                      screening gate for follow-up, not a collision threshold. No probability of collision is computed.
                    </p>
                  )}
                  {result.reasons.length > 0 && (
                    <ul className="mt-2 text-[11px] text-gray-300 list-disc pl-4 space-y-0.5">
                      {result.reasons.map((r) => <li key={r}>{r}</li>)}
                    </ul>
                  )}
                </div>

                {result.not_screened_note && (
                  <p className="mt-2 text-[12px] text-gray-300 leading-snug" data-testid="not-screened-note">
                    {result.not_screened_note}
                  </p>
                )}

                {result.unresolved_banner && (
                  <div className="mt-3 rounded-lg border border-amber-400/40 bg-amber-400/[0.07] px-4 py-2.5" role="note">
                    <p className="text-[12px] text-amber-100 leading-snug">
                      <span aria-hidden="true">▲ </span>
                      {result.unresolved_banner}
                    </p>
                    <button
                      onClick={() => setShowUnresolved((s) => !s)}
                      aria-expanded={showUnresolved}
                      aria-controls="unresolved-list"
                      className="mt-1.5 text-[11px] text-amber-200 underline underline-offset-2 hover:text-white"
                    >
                      {showUnresolved ? "Hide" : "Show"} unresolved objects ({result.unresolved_total.toLocaleString()})
                    </button>
                    {showUnresolved && (
                      <div id="unresolved-list" className="mt-2 max-h-72 overflow-y-auto panel-scroll">
                        <p className="text-[10px] text-gray-400 mb-1">
                          CelesTrak groups Ephemeris fetches: {(result.freshness.fetched_groups ?? []).join(", ") || "none"}.
                          Full reason text on hover.
                        </p>
                        <table className="w-full text-[10.5px]">
                          <thead className="text-gray-400 text-left sticky top-0 z-10">
                            <tr className="[&>th]:bg-[#17140e] [&>th]:shadow-[0_1px_0_rgba(255,255,255,0.08)]">
                              <th className="font-normal py-1 pr-2">NORAD</th>
                              <th className="font-normal pr-2">Name</th>
                              <th className="font-normal pr-2">Type</th>
                              <th className="font-normal pr-2">Last epoch (UTC)</th>
                              <th className="font-normal pr-2 text-right">Age d</th>
                              <th className="font-normal pr-2">Reason</th>
                              <th className="font-normal">CelesTrak feed</th>
                            </tr>
                          </thead>
                          <tbody>
                            {result.unresolved.map((u) => (
                              <tr key={u.norad_id} className="border-t border-white/5 align-top">
                                <td className="py-1 pr-2 font-mono text-gray-200">{u.norad_id}</td>
                                <td className="pr-2 text-gray-200">{u.name ?? "—"}</td>
                                <td className="pr-2 text-gray-400">{(u.object_type ?? "—").replace("_", " ")}</td>
                                <td className="pr-2 font-mono text-gray-300 whitespace-nowrap">{u.last_epoch ? u.last_epoch.slice(0, 16).replace("T", " ") : "—"}</td>
                                <td className="pr-2 font-mono text-gray-300 text-right">{u.age_days ?? "—"}</td>
                                <td className="pr-2 text-gray-300" title={u.reason}>{u.categories.map((c) => CATEGORY_TEXT[c] ?? c).join("; ")}</td>
                                <td className={u.in_fetched_feed ? "text-gray-300" : "text-amber-200/90"} title={u.reason}>
                                  {u.in_fetched_feed ? "in a fetched feed; nothing newer published" : "not in any fetched group"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        {result.unresolved_total > result.unresolved.length && (
                          <p className="text-[10px] text-gray-500 mt-1">+{(result.unresolved_total - result.unresolved.length).toLocaleString()} more not listed.</p>
                        )}
                      </div>
                    )}
                  </div>
                )}
                <div className="grid grid-cols-2 gap-x-6 mt-3">
                  <Row k="Launch time (locked)" v={result.launch_time_utc.replace("T", " ").replace("Z", " UTC")} />
                  <Row k="Frame" v={result.reference_frame} />
                  <Row k="Supplied states" v={`${result.sampling.points} over ${result.sampling.duration_s} s`} />
                  <Row k="Sampling resolution" v={`≤ ${result.sampling.max_gap_s} s, no interpolation`} />
                  <Row k="Screening radius" v={`≥ ${result.screening_radius_km_min} km (${result.radius_model_name ?? "radius-v2"})`}
                       title={result.radius_model ?? "Widened for older element sets"} />
                  <Row k="Objects screened" v={(result.objects_screened ?? 0).toLocaleString()} />
                </div>
              </Card>

              <V1Charts result={result} />
              {result.encounters.length > 0 && (
                <Card title={`Objects inside the screening radius — element sets ≤ 14 d (${result.encounters_total.toLocaleString()})`} step="3">
                  <table className="w-full text-[11px]">
                    <thead className="text-gray-500 text-left">
                      <tr>
                        <th className="font-normal py-1">Object</th>
                        <th className="font-normal text-right">Closest sampled km</th>
                        <th className="font-normal text-right">t+ s</th>
                        <th className="font-normal text-right">Rel. km/s</th>
                        <th className="font-normal text-right">Element age d</th>
                      </tr>
                    </thead>
                    <tbody className="font-mono">
                      {result.encounters.map((m) => (
                        <tr key={m.norad_id} className="border-t border-white/5">
                          <td className="py-1 font-sans text-gray-200">{m.entity_name ?? "—"} <span className="text-gray-500">#{m.norad_id}</span></td>
                          <td className="text-right">{m.miss_distance_km.toFixed(2)}</td>
                          <td className="text-right">{m.t_sec}</td>
                          <td className="text-right">{m.relative_velocity_km_s.toFixed(2)}</td>
                          <td className="text-right">{m.tle_age_days ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {result.encounters_total > result.encounters.length && (
                    <p className="text-[10.5px] text-gray-500 mt-1.5">+{(result.encounters_total - result.encounters.length).toLocaleString()} more not listed.</p>
                  )}
                </Card>
              )}

              {result.low_confidence_encounters.length > 0 && (
                <Card title={`Stale elements — low confidence (${result.low_confidence_total.toLocaleString()})`} step="4">
                  <p className="text-[10.5px] text-gray-400 mb-2">
                    Approaches by unresolved objects (element sets older than 14 days or not propagating). Listed for
                    information only; they never set the verdict on their own.
                  </p>
                  <table className="w-full text-[11px]">
                    <thead className="text-gray-500 text-left">
                      <tr>
                        <th className="font-normal py-1">Object</th>
                        <th className="font-normal text-right">Closest sampled km</th>
                        <th className="font-normal text-right">t+ s</th>
                        <th className="font-normal text-right">Element age d</th>
                      </tr>
                    </thead>
                    <tbody className="font-mono">
                      {result.low_confidence_encounters.map((m) => (
                        <tr key={m.norad_id} className="border-t border-white/5 text-gray-400">
                          <td className="py-1 font-sans">{m.entity_name ?? "—"} <span className="text-gray-500">#{m.norad_id}</span></td>
                          <td className="text-right">{m.miss_distance_km.toFixed(2)}</td>
                          <td className="text-right">{m.t_sec}</td>
                          <td className="text-right">{m.tle_age_days ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </Card>
              )}

              {result.warnings.length > 0 && (
                <Card title="Data-quality notes">
                  <ul className="text-[11px] text-gray-300 list-disc pl-4 space-y-0.5">
                    {result.warnings.map((w) => <li key={w}>{w}</li>)}
                  </ul>
                </Card>
              )}
              <p className="text-[10.5px] text-gray-500 leading-snug">
                Sampled screen at the supplied states against SGP4-propagated public element sets. No covariance and no
                probability of collision; an encounter between samples can be missed.
              </p>
            </>
          )}
        </div>
      </div>
      )}
    </div>
  );
}
