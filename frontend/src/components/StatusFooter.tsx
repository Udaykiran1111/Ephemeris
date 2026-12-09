import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert,
  AlertMonitorStatus,
  fetchAlertMonitorStatus,
  fetchIngestionStatus,
  fetchRecentAlerts,
  fetchSchedulerState,
  IngestionStatus,
  SchedulerState,
} from "../api";
import { screeningPill } from "../lib/alertWording";

/**
 * Honest status footer: live ingestion status (from the ingestion_runs ledger),
 * the newest Critical/High alert, and the data-scope statement.
 *
 * Replaces a static "[SYSTEM NORMAL]" claim, an audit-log ticker and a
 * "NOTIONAL DATA DEMONSTRATION" label. Audit logging itself is unchanged.
 */
const STATE_STYLE: Record<IngestionStatus["state"], { dot: string; text: string; icon: string }> = {
  OK: { dot: "bg-emerald-500", text: "text-emerald-300", icon: "●" },
  DEGRADED: { dot: "bg-amber-400", text: "text-amber-300", icon: "▲" },
  STALE: { dot: "bg-red-500", text: "text-red-300", icon: "■" },
};

function ago(iso: string | null): string {
  if (!iso) return "never";
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
  if (h < 48) return `${h.toFixed(1)} h ago`;
  return `${(h / 24).toFixed(1)} days ago`;
}

export default function StatusFooter({ variant = "bar" }: { variant?: "bar" | "overlay" } = {}) {
  const [ingestion, setIngestion] = useState<IngestionStatus | null>(null);
  const [ingestionError, setIngestionError] = useState(false);
  const [latest, setLatest] = useState<Alert | null>(null);
  const [alertsKnown, setAlertsKnown] = useState(false);
  const [sched, setSched] = useState<SchedulerState | null>(null);
  const [monitor, setMonitor] = useState<AlertMonitorStatus | null>(null);

  useEffect(() => {
    let alive = true;
    const refresh = () => {
      fetchIngestionStatus()
        .then((s) => alive && (setIngestion(s), setIngestionError(false)))
        .catch(() => alive && setIngestionError(true));
      fetchAlertMonitorStatus()
        .then((m) => alive && setMonitor(m))
        .catch(() => alive && setMonitor(null));
      fetchSchedulerState()
        .then((s) => alive && setSched(s))
        .catch(() => alive && setSched(null));
      fetchRecentAlerts(24 * 14, { minSeverity: "high" })
        .then((a) => alive && (setLatest(a[0] ?? null), setAlertsKnown(true)))
        .catch(() => alive && setAlertsKnown(false));
    };
    refresh();
    const id = setInterval(refresh, 60_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const style = ingestion ? STATE_STYLE[ingestion.state] : null;

  return (
    <footer
      className={`${
        variant === "overlay" ? "h-9 bg-gradient-to-t from-black/80 to-transparent" : "h-10 shrink-0 border-t border-white/5 bg-black"
      } flex items-center gap-6 font-mono text-[10px] text-gray-400 px-6 select-none tabular-nums`}
      aria-label="System status"
    >
      <div className="flex items-center gap-2 shrink-0" role="status">
        {ingestionError || !ingestion || !style ? (
          <span className="text-gray-500">Ingestion status unavailable</span>
        ) : (
          <>
            <span className={`inline-block w-2 h-2 rounded-full ${style.dot}`} aria-hidden="true" />
            <span className={style.text}>
              {style.icon} {ingestion.label}
            </span>
            <span className="text-gray-500">· last success {ago(ingestion.last_success_at)}</span>
          </>
        )}
      </div>

      <div className="shrink-0" title={sched ? sched.reason : "Scheduler state unavailable"}>
        {!sched ? (
          <span className="text-gray-500">Scheduler: unknown</span>
        ) : sched.effective === "halted" ? (
          <span className="text-red-300">■ Scheduler halted</span>
        ) : sched.effective === "on" ? (
          <span className="text-emerald-300">
            ● Scheduler on
            {sched.next_due.active && sched.next_due.active !== "now" && (
              <span className="text-gray-500"> · next active {sched.next_due.active.slice(11, 16)} UTC</span>
            )}
          </span>
        ) : (
          <span className="text-gray-400">○ Scheduler off <span className="text-gray-500">(kill switch)</span></span>
        )}
      </div>

      <div className="flex-1 min-w-0 truncate">
        {monitor?.active && monitor.active_message ? (
          <span className="text-gray-300" data-testid="monitors-active" title={monitor.active_message}>
            ● {monitor.active_message}
          </span>
        ) : monitor?.inactive && monitor.message ? (
          <span className="text-amber-200" data-testid="monitors-inactive" title={monitor.message}>▲ {monitor.message}</span>
        ) : alertsKnown &&
          (latest ? (
            <span title={latest.severity_reason || undefined}>
              <span className="text-gray-500">Newest alert:</span>{" "}
              <span className="uppercase">{latest.severity}</span> · {latest.rule}
              {screeningPill(latest) && <> · {screeningPill(latest)}</>} · #{latest.entity_id}
              {latest.related_entity_id != null && ` ↔ #${latest.related_entity_id}`} ·{" "}
              {new Date(latest.created_at).toISOString().replace("T", " ").slice(0, 16)} UTC
            </span>
          ) : (
            <span className="text-gray-500">
              No Critical/High alerts in the last 14 days (monitors {monitor?.monitors_running ? "running" : "state unknown"})
            </span>
          ))}
      </div>

      <div className="shrink-0 text-gray-500">
        Public catalogue data (CelesTrak TLE/OMM) · screening, not operational ·{" "}
        <Link to="/scope" className="hover:text-white underline-offset-2 hover:underline">What this is and isn't</Link> ·{" "}
        <Link to="/terms" className="hover:text-white underline-offset-2 hover:underline">Terms</Link> ·{" "}
        <Link to="/privacy" className="hover:text-white underline-offset-2 hover:underline">Privacy</Link> ·{" "}
        <Link to="/developer" className="hover:text-white underline-offset-2 hover:underline">Developer</Link>
      </div>
    </footer>
  );
}
