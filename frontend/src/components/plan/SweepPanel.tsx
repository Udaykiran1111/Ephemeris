import { useEffect, useRef, useState } from "react";
import {
  SavedSweepRow, SweepJob, SweepSummary, V2ValidationResult, cancelSweepV2, exportSavedSweepV2, getSavedSweepV2,
  getSweepV2, listSavedSweepsV2, startSweepV2, sweepDetailV2, validateTrajectoryV2,
} from "../../api";
import SweepResults, { WarningBox } from "./SweepResults";
import { formatIst, formatUtc } from "./sweepStripModel";
import { usePlanWording } from "./planWording";

/**
 * Plan V2: sliding launch window (Earth-fixed, launch-relative trajectory).
 * Input -> server-side validation -> sweep job (worker processes) -> window strip and intervals.
 * Planning pre-check only; nothing is stored (persistence is step B6).
 */

const toInput = (iso: string) => iso.replace("Z", "").slice(0, 19);
const fromInput = (v: string) => (v.length === 16 ? `${v}:00Z` : `${v}Z`);

export default function SweepPanel() {
  const [raw, setRaw] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [check, setCheck] = useState<V2ValidationResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [job, setJob] = useState<SweepJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const poll = useRef<number | null>(null);
  const [saved, setSaved] = useState<SavedSweepRow[]>([]);
  const [savedNote, setSavedNote] = useState<string | null>(null);
  const [opened, setOpened] = useState<{ id: number; summary: SweepSummary } | null>(null);
  const [exportMsg, setExportMsg] = useState<string | null>(null);

  const refreshSaved = () =>
    listSavedSweepsV2().then((r) => { setSaved(r.sweeps); setSavedNote(r.note); }).catch(() => setSaved([]));
  useEffect(() => { refreshSaved(); }, []);
  useEffect(() => () => { if (poll.current) window.clearInterval(poll.current); }, []);

  const openSaved = async (id: number) => {
    setExportMsg(null);
    try {
      const row = await getSavedSweepV2(id);
      if (row.summary && row.kind === "window") setOpened({ id, summary: row.summary });
      else setExportMsg(`Saved sweep #${id} has no window summary (${row.status.toLowerCase()}).`);
    } catch (e: any) {
      setExportMsg(e.message || "Could not open the saved sweep");
    }
  };

  const exportSaved = async (id: number) => {
    setExportMsg(null);
    try {
      const blob = await exportSavedSweepV2(id);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `ephemeris_sweep_${id}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e: any) {
      setExportMsg(e.message || "Export failed");
    }
  };

  const runCheck = async (text: string) => {
    setChecking(true);
    setError(null);
    setJob(null);
    try {
      const res = await validateTrajectoryV2(text);
      setCheck(res);
      if (res.ok && res.summary?.window_start_utc && res.summary.window_end_utc) {
        const s = res.summary.window_start_utc;
        const limitH = res.summary.window_limit_hours ?? 2;
        const e = new Date(Math.min(Date.parse(res.summary.window_end_utc), Date.parse(s) + Math.min(2, limitH) * 3600e3))
          .toISOString().replace(".000Z", "Z");
        setStart(toInput(s));
        setEnd(toInput(e));
      }
    } catch (e: any) {
      setCheck(null);
      setError(e.message || "Validation failed");
    } finally {
      setChecking(false);
    }
  };

  const run = async () => {
    if (!check?.ok) return;
    setError(null);
    setJob(null);
    setOpened(null);
    try {
      const started = await startSweepV2({ name: fileName ?? "provided-trajectory-v2", trajectory: JSON.parse(raw),
                                           window_start_utc: fromInput(start), window_end_utc: fromInput(end) });
      const tick = async () => {
        try {
          const j = await getSweepV2(started.job_id);
          setJob(j);
          if (!["QUEUED", "RUNNING"].includes(j.status) && poll.current) {
            window.clearInterval(poll.current);
            poll.current = null;
            refreshSaved();
          }
        } catch (e: any) {
          setError(e.message || "Could not read the sweep status");
        }
      };
      await tick();
      poll.current = window.setInterval(tick, 1000);
    } catch (e: any) {
      setError(e.message || "Could not start the sweep");
    }
  };

  const running = job && ["QUEUED", "RUNNING"].includes(job.status);
  const summary = job?.status === "COMPLETED" ? job.result ?? null : null;

  return (
    <div className="flex-1 min-h-0 grid grid-cols-[400px_1fr] gap-5 pt-4">
      <div className="min-h-0 overflow-y-auto panel-scroll pr-1 space-y-3">
        <section className="rounded-xl border border-white/10 bg-black px-4 py-3 space-y-2">
          <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">A · Provided Trajectory V2 (Earth-fixed, launch-relative)</h3>
          <label className="block rounded-lg border border-dashed border-white/20 hover:border-white/40 px-3 py-2 text-[11.5px] cursor-pointer">
            <span className="text-gray-100">{fileName ?? "Choose a V2 JSON file"}</span>
            <span className="block text-gray-400">ITRF · seconds since liftoff · fixed azimuth · declared liftoff window</span>
            <input type="file" accept=".json,application/json" className="sr-only" aria-label="V2 trajectory file"
                   onChange={async (e) => {
                     const f = e.target.files?.[0];
                     e.target.value = "";
                     if (!f) return;
                     const t = await f.text();
                     setFileName(f.name);
                     setRaw(t);
                     runCheck(t);
                   }} />
          </label>
          <textarea value={raw} onChange={(e) => { setRaw(e.target.value); setFileName(null); setCheck(null); }}
                    placeholder="…or paste a Provided Trajectory V2 JSON document"
                    className="w-full h-28 bg-black border border-white/15 rounded-md p-2 text-[10.5px] font-mono text-gray-200" />
          <button disabled={!raw.trim() || checking} onClick={() => runCheck(raw)}
                  className="text-[11px] px-2.5 py-1 rounded-md border border-white/20 hover:bg-white/10 disabled:opacity-40">
            {checking ? "Checking…" : "Check file"}
          </button>
          <div aria-live="polite" className="text-[11px]">
            {check?.ok && check.summary && (
              <p className="text-gray-200">
                Valid V2 · {check.summary.states} states · {check.summary.duration_s} s · max gap {check.summary.max_gap_s} s ·
                point 0 is {check.summary.start_offset_from_site_m} m from the site{check.summary.synthetic ? " · SYNTHETIC" : ""}
              </p>
            )}
            {check && !check.ok && (
              <ul className="text-amber-200 list-disc pl-4 space-y-0.5">{check.errors.slice(0, 8).map((e) => <li key={e}>{e}</li>)}</ul>
            )}
            {check?.notes.map((n) => <p key={n} className="text-gray-400">{n}</p>)}
          </div>
        </section>

        <section className="rounded-xl border border-white/10 bg-black px-4 py-3 space-y-2">
          <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">B · Liftoff window (UTC)</h3>
          {check?.summary?.window_start_utc && (
            <p className="text-[10.5px] text-gray-400">
              Supplier says valid {formatUtc(check.summary.window_start_utc)} – {formatUtc(check.summary.window_end_utc!).slice(11)} ·
              this deployment sweeps at most {check.summary.window_limit_hours} h at a time.
            </p>
          )}
          {(["Start", "End"] as const).map((k) => {
            const v = k === "Start" ? start : end;
            return (
              <label key={k} className="flex items-center justify-between gap-2 text-[11px]">
                <span className="text-gray-400 w-10">{k}</span>
                <input type="datetime-local" step={1} value={v} disabled={!check?.ok}
                       onChange={(e) => (k === "Start" ? setStart(e.target.value) : setEnd(e.target.value))}
                       className="bg-black border border-white/15 rounded-md px-2 py-1 font-mono tabular-nums text-gray-100" />
                <span className="text-gray-500 font-mono tabular-nums w-36 text-right">{v ? formatIst(fromInput(v)).slice(11) : ""}</span>
              </label>
            );
          })}
          <p className="text-[10.5px] text-gray-400">Assumes the vehicle flies the same ground path at every liftoff time in the window. Step 1 s.</p>
          <div className="flex items-center gap-2">
            <button disabled={!check?.ok || !!running || !start || !end} onClick={run}
                    className="text-[11.5px] px-3 py-1.5 rounded-md border border-white/25 bg-white/[0.06] hover:bg-white/10 disabled:opacity-40">
              Run sweep
            </button>
            {running && (
              <button onClick={() => job && cancelSweepV2(job.job_id).then(setJob).catch(() => undefined)}
                      className="text-[11px] px-2.5 py-1 rounded-md border border-white/20 hover:bg-white/10">Cancel</button>
            )}
          </div>
          {job && running && (
            <div className="text-[10.5px] text-gray-400" aria-live="polite">
              {job.phase} · {Math.round(job.progress.fraction * 100)} % ({job.progress.done} / {job.progress.total} time blocks)
              <div className="h-1 bg-white/10 rounded mt-1"><div className="h-1 bg-gray-300 rounded" style={{ width: `${job.progress.fraction * 100}%` }} /></div>
            </div>
          )}
          {job && ["FAILED", "CANCELLED", "STOPPED"].includes(job.status) && (
            <p className="text-[11px] text-amber-200">{job.status.toLowerCase()}: {job.error}</p>
          )}
          {error && <p className="text-[11px] text-amber-200">{error}</p>}
          {job?.saved && (
            <p className="text-[10.5px] text-gray-400">
              {job.saved.saved ? `Saved as sweep #${job.saved.id}.` : job.saved.reason}
            </p>
          )}
        </section>

        <section className="rounded-xl border border-white/10 bg-black px-4 py-3 space-y-1.5">
          <h3 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">C · Saved sweeps (yours only, newest 20 kept)</h3>
          {savedNote && <p className="text-[10.5px] text-gray-400">{savedNote}</p>}
          {!savedNote && saved.length === 0 && <p className="text-[10.5px] text-gray-400">None yet.</p>}
          <ul className="space-y-1">
            {saved.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2 text-[10.5px]">
                <button onClick={() => openSaved(s.id)} className="text-left text-gray-200 hover:text-white min-w-0 truncate">
                  #{s.id} · {formatUtc(s.window_start_utc).slice(0, 16)} UTC · {s.status.toLowerCase()}
                  {s.liftoff_seconds ? ` · ${s.liftoff_seconds.CLOSE_APPROACH ?? 0}/${s.liftoff_seconds.CANNOT_SCREEN ?? 0}/${s.liftoff_seconds.CLEAR ?? 0} s` : ""}
                  {` · ${s.radius_model_name}`}{s.synthetic ? " · SYNTHETIC" : ""}{s.data_scope === "owner" ? " · owner only" : ""}
                </button>
                {s.status === "COMPLETED" && (
                  <button onClick={() => exportSaved(s.id)} className="shrink-0 text-gray-400 underline underline-offset-2 hover:text-white"
                          title={s.data_scope === "owner" ? "Owner-only sweeps cannot be exported (Space-Track User Agreement)" : "Download JSON"}>
                    Export
                  </button>
                )}
              </li>
            ))}
          </ul>
          {exportMsg && <p className="text-[10.5px] text-amber-200">{exportMsg}</p>}
        </section>
      </div>

      <div className="min-h-0 overflow-y-auto panel-scroll pr-1 space-y-3">
        {summary ? (
          <SweepResults summary={summary} loadDetail={(iso) => sweepDetailV2(job!.job_id, iso)} />
        ) : opened ? (
          <>
            <p className="text-[10.5px] text-gray-400">Saved sweep #{opened.id}. Per-second detail needs a live sweep; re-run to open a second.</p>
            <SweepResults summary={opened.summary} />
          </>
        ) : (
          <SweepEmpty />
        )}
      </div>
    </div>
  );
}

export function SweepEmpty() {
  const wording = usePlanWording();
  return (
    <div className="space-y-3">
      <WarningBox text={wording?.warning} />
      <div className="rounded-xl border border-white/10 bg-black px-6 py-10 text-center text-[12px] text-gray-400">
        No sweep yet. Choose a V2 trajectory and a liftoff window, then run the sweep.
        <br />The result is a planning pre-check per liftoff second; nothing is stored.
      </div>
    </div>
  );
}
