import { useEffect, useState } from "react";
import { fetchIngestionStatus, fetchSchedulerState, IngestionStatus, SchedulerState } from "../../api";

/**
 * Data-sources panel (UI Batch 3): every source the page shows, its freshness from the ingestion ledger
 * (GET /ingestion/status, read from ingestion_runs) and its attribution. Space-Track appears only for the
 * owner scope. Two requests when opened, both read-only and already within the perf budget's status calls.
 * No external link is fetched: attributions are plain text.
 */
type Groups = Record<string, { finished_at: string | null; newest_epoch: string | null }>;

const NOT_FOR_SAFETY = "Not for safety-of-life use.";

function ago(iso: string | null | undefined): string {
  if (!iso) return "no successful run recorded";
  const h = (Date.now() - Date.parse(iso)) / 3.6e6;
  if (!Number.isFinite(h)) return "unknown";
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
  if (h < 48) return `${h.toFixed(1)} h ago`;
  return `${(h / 24).toFixed(1)} days ago`;
}

function utc(iso: string | null | undefined): string {
  return iso ? `${iso.slice(0, 16).replace("T", " ")} UTC` : "—";
}

function Source({ name, children, testId }: { name: string; children: React.ReactNode; testId: string }) {
  return (
    <section data-source={testId} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
      <h3 className="text-[12px] font-semibold text-white">{name}</h3>
      <div className="mt-1.5 text-[10.5px] text-gray-300 leading-relaxed space-y-1">{children}</div>
    </section>
  );
}

export default function DataSourcesPanel({ isOwnerScope }: { isOwnerScope: boolean }) {
  const [status, setStatus] = useState<(IngestionStatus & { supplementary_groups?: Groups }) | null>(null);
  const [sched, setSched] = useState<SchedulerState | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    fetchIngestionStatus()
      .then((s) => alive && setStatus(s as IngestionStatus & { supplementary_groups?: Groups }))
      .catch(() => alive && setFailed(true));
    fetchSchedulerState().then((s) => alive && setSched(s)).catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  const groups = Object.entries(status?.supplementary_groups ?? {});
  const launches = groups.filter(([g]) => g.startsWith("intdes:"));
  const named = groups.filter(([g]) => !g.startsWith("intdes:") && !/space-?track/i.test(g));
  const spacetrack = groups.filter(([g]) => /space-?track/i.test(g));
  const newestLaunch = launches.map(([, v]) => v.finished_at).filter(Boolean).sort().pop() ?? null;

  return (
    <div className="space-y-3" data-testid="data-sources">
      <p className="text-[11px] font-semibold text-amber-200">{NOT_FOR_SAFETY}</p>

      <Source name="CelesTrak: element sets (GP / OMM)" testId="celestrak">
        {failed ? (
          <p className="text-gray-500">Freshness unavailable (ingestion status could not be read).</p>
        ) : !status ? (
          <p className="text-gray-500">Loading…</p>
        ) : (
          <>
            <p>
              Status <span className="text-white">{status.label}</span> · required groups{" "}
              <span className="font-mono">{status.required_groups.join(", ")}</span>: last success{" "}
              <span className="tabular-nums text-white">{ago(status.last_success_at)}</span>
              {status.newest_epoch && <> · newest epoch <span className="tabular-nums">{utc(status.newest_epoch)}</span></>}
            </p>
            {named.length > 0 && (
              <ul className="font-mono tabular-nums text-[10px] text-gray-400">
                {named.map(([g, v]) => (
                  <li key={g} className="flex justify-between gap-2">
                    <span className="truncate">{g}</span>
                    <span>{ago(v.finished_at)}</span>
                  </li>
                ))}
              </ul>
            )}
            {launches.length > 0 && (
              <p className="text-gray-400">
                Per-launch feeds: {launches.length} fetched, newest {ago(newestLaunch)}.
              </p>
            )}
            {status.failing_groups.length > 0 && (
              <p className="text-amber-200">Failing: {status.failing_groups.join(", ")}</p>
            )}
          </>
        )}
        <p className="text-gray-400">
          Scheduler{" "}
          {sched ? (sched.effective === "on" ? "on (one request per 30-min tick at most)" : sched.effective) : "state unknown"}
          {sched?.next_due?.satcat && <> · SATCAT next due {sched.next_due.satcat === "now" ? "now" : utc(sched.next_due.satcat)}</>}.
        </p>
        <p className="text-gray-500">
          Attribution: orbital element sets and SATCAT courtesy of CelesTrak (celestrak.org, T. S. Kelso). Fetched only by the Ephemeris scheduler, with an honest User-Agent; this page
          never calls CelesTrak.
        </p>
      </Source>

      <Source name="CelesTrak: SATCAT" testId="satcat">
        <p>Names, owners, launch and decay dates, shown from our own copy in the database (never fetched by this page).</p>
        <p className="text-gray-500">Freshness of the SATCAT copy is not part of the ingestion status; the scheduler's daily SATCAT job updates decay dates.</p>
      </Source>

      <Source name="NASA imagery" testId="nasa">
        <p>Earth by day: Blue Marble: Next Generation (December 2004). Earth at night: Black Marble 2016.</p>
        <p className="text-gray-400">Static textures served from this site; not live imagery (no clouds, no current weather).</p>
        <p className="text-gray-500">Credit: NASA Earth Observatory (Reto Stöckli, NASA GSFC; Suomi NPP VIIRS). No NASA endorsement implied.</p>
      </Source>

      {isOwnerScope && (
        <Source name="Space-Track (owner scope only)" testId="spacetrack">
          {spacetrack.length > 0 ? (
            <ul className="font-mono tabular-nums text-[10px] text-gray-400">
              {spacetrack.map(([g, v]) => (
                <li key={g} className="flex justify-between gap-2"><span>{g}</span><span>{ago(v.finished_at)}</span></li>
              ))}
            </ul>
          ) : (
            <p>No Space-Track ingestion recorded in the ledger.</p>
          )}
          <p className="text-gray-500">Space-Track.org data, under its User Agreement: shown to the owner only and never exported.</p>
        </Source>
      )}

      <p className="text-[10px] text-gray-500 leading-relaxed">
        Positions are propagated with SGP4 from the latest public element sets; accuracy falls with distance from the epoch.
        Alerts mark encounters inside a screening radius only; no probability of collision is computed. {NOT_FOR_SAFETY}
      </p>
    </div>
  );
}
