import { useCallback, useEffect, useState } from "react";
import {
  acknowledgeAlert,
  Alert,
  AlertSeverity,
  closeAlert,
  ALERT_RANGE_HOURS,
  AlertMonitorStatus,
  AlertRange,
  createCase,
  fetchAlertMonitorStatus,
  fetchIngestionStatus,
  fetchRecentAlerts,
  IngestionStatus,
} from "../api";
import { API_BASE } from "../lib/apiBase";
import { screeningPill } from "../lib/alertWording";

const RANGE_LABEL: Record<AlertRange, string> = { "14d": "last 14 days", "90d": "last 90 days", all: "all time" };
const PDF_MAX_HOURS = 24 * 365;          // /reports/alerts accepts up to one year

interface AlertsPanelProps {
  onAlertClick?: (noradId: number) => void;
}

type StatusFilter = "active" | "open" | "acknowledged" | "closed" | "all";

const SEVERITY_STYLE: Record<AlertSeverity, string> = {
  critical: "text-red-200 bg-red-900/70 border-red-500/60",
  high: "text-orange-200 bg-orange-900/50 border-orange-500/50",
  medium: "text-yellow-200 bg-yellow-900/40 border-yellow-600/40",
  low: "text-sky-200 bg-sky-900/30 border-sky-700/40",
  info: "text-gray-300 bg-gray-800/60 border-gray-600/40",
};

const STATUS_STYLE: Record<string, string> = {
  open: "text-red-300 border-red-900/50",
  acknowledged: "text-yellow-300 border-yellow-900/50",
  closed: "text-gray-400 border-gray-700/50",
  dismissed: "text-gray-500 border-gray-800/50",
};

const RULE_LABEL: Record<string, string> = {
  conjunction_risk: "Conjunction",
  co_orbital_proximity: "Co-orbital proximity",
  orbit_decay_anomaly: "Orbit decay",
  maneuver_detected: "Maneuver (experimental)",
  catalog_gap: "Catalog gap",
};

const INGESTION_STYLE: Record<IngestionStatus["state"], string> = {
  OK: "border-emerald-800/60 bg-emerald-950/30 text-emerald-200",
  DEGRADED: "border-yellow-700/60 bg-yellow-950/30 text-yellow-200",
  STALE: "border-red-800/70 bg-red-950/40 text-red-200",
};

function metricText(a: Alert): string {
  const v = a.trigger_value;
  if (v == null) return "value n/a";
  switch (a.rule) {
    case "conjunction_risk":
    case "co_orbital_proximity":
      return `sampled miss ${v.toFixed(3)} km`;
    case "orbit_decay_anomaly":
      return `perigee decay ${v.toFixed(2)} km/day`;
    case "maneuver_detected":
      return `inclination rate ${v.toFixed(3)} deg/day`;
    case "catalog_gap":
      return `no new elements for ${v.toFixed(1)} days`;
    default:
      return `value ${v.toFixed(3)}`;
  }
}

function ago(iso: string | null): string {
  if (!iso) return "never";
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
  if (h < 48) return `${h.toFixed(1)} h ago`;
  return `${(h / 24).toFixed(1)} days ago`;
}

export default function AlertsPanel({ onAlertClick }: AlertsPanelProps) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [ingestion, setIngestion] = useState<IngestionStatus | null>(null);
  const [ingestionError, setIngestionError] = useState(false);

  const [minSeverity, setMinSeverity] = useState<AlertSeverity>("high");
  const [range, setRangeState] = useState<AlertRange>("14d");
  const [rangeTouched, setRangeTouched] = useState(false);
  const setRange = (r: AlertRange) => { setRangeTouched(true); setRangeState(r); };
  const [monitor, setMonitor] = useState<AlertMonitorStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("active");
  const [includeSuppressed, setIncludeSuppressed] = useState(false);
  const [filterRule, setFilterRule] = useState("");

  const [busyId, setBusyId] = useState<number | null>(null);
  const [closingId, setClosingId] = useState<number | null>(null);
  const [closeReason, setCloseReason] = useState("");

  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [showCaseForm, setShowCaseForm] = useState(false);
  const [caseTitle, setCaseTitle] = useState("");
  const [caseNotes, setCaseNotes] = useState("");
  const [caseSubmitting, setCaseSubmitting] = useState(false);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const status = statusFilter === "active" || statusFilter === "all" ? undefined : statusFilter;
      const data = await fetchRecentAlerts(ALERT_RANGE_HOURS[range], { minSeverity, status, includeSuppressed });
      setAlerts(data);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load alerts");
    } finally {
      setLoading(false);
    }
  }, [minSeverity, statusFilter, includeSuppressed, range]);

  const loadMonitor = useCallback(async () => {
    try {
      setMonitor(await fetchAlertMonitorStatus());
    } catch {
      setMonitor(null);
    }
  }, []);

  useEffect(() => {
    loadMonitor();
  }, [loadMonitor]);

  // Monitors off: the last-14-days list would be empty, so open on the newest period that has alerts
  // (90 days, else all time). The banner and the "historical" line say these are not current.
  const newestAt = monitor?.newest_alert_at ? Date.parse(monitor.newest_alert_at) : null;
  useEffect(() => {
    if (rangeTouched || !monitor?.inactive || newestAt == null) return;
    const ageH = (Date.now() - newestAt) / 3.6e6;
    if (ageH > ALERT_RANGE_HOURS["14d"]) setRangeState(ageH > ALERT_RANGE_HOURS["90d"] ? "all" : "90d");
  }, [monitor, newestAt, rangeTouched]);

  const loadIngestion = useCallback(async () => {
    try {
      setIngestion(await fetchIngestionStatus());
      setIngestionError(false);
    } catch {
      setIngestionError(true);
    }
  }, []);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  useEffect(() => {
    loadIngestion();
  }, [loadIngestion]);

  function replaceAlert(updated: Alert) {
    setAlerts((prev) => prev.map((a) => (a.id === updated.id ? { ...a, ...updated } : a)));
  }

  async function handleAcknowledge(id: number) {
    setBusyId(id);
    setActionError(null);
    try {
      replaceAlert(await acknowledgeAlert(id));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to acknowledge");
    } finally {
      setBusyId(null);
    }
  }

  async function handleClose(e: React.FormEvent, id: number) {
    e.preventDefault();
    const reason = closeReason.trim();
    if (reason.length < 3) {
      setActionError("A close reason of at least 3 characters is required.");
      return;
    }
    setBusyId(id);
    setActionError(null);
    try {
      replaceAlert(await closeAlert(id, reason));
      setClosingId(null);
      setCloseReason("");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to close");
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreateCase(e: React.FormEvent) {
    e.preventDefault();
    if (!caseTitle.trim()) return;
    setCaseSubmitting(true);
    setActionError(null);
    try {
      await createCase(caseTitle, caseNotes, selectedIds);
      setCaseTitle("");
      setCaseNotes("");
      setSelectedIds([]);
      setShowCaseForm(false);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to create case");
    } finally {
      setCaseSubmitting(false);
    }
  }

  const toggleSelect = (id: number) =>
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  function downloadPdf() {
    const token = localStorage.getItem("ephemeris_token");
    const pdfHours = Math.min(ALERT_RANGE_HOURS[range], PDF_MAX_HOURS);
    fetch(`${API_BASE}/reports/alerts?hours=${pdfHours}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.blob();
      })
      .then((blob) => {
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "ephemeris_alerts_report.pdf";
        link.click();
        window.URL.revokeObjectURL(url);
      })
      .catch(() => setActionError("Failed to download alert report PDF"));
  }

  const visible = alerts.filter((a) => {
    if (statusFilter === "active" && !(a.status === "open" || a.status === "acknowledged")) return false;
    if (filterRule) {
      const q = filterRule.toLowerCase();
      const label = (RULE_LABEL[a.rule] || a.rule).toLowerCase();
      if (!a.rule.toLowerCase().includes(q) && !label.includes(q)) return false;
    }
    return true;
  });

  const counts = visible.reduce<Record<string, number>>((acc, a) => {
    const s = a.severity || "info";
    acc[s] = (acc[s] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="flex flex-col h-full text-xs font-mono">
      {/* Title */}
      <div className="flex justify-between items-center mb-3 pb-2 border-b border-white/15">
        <h3 className="text-sm font-semibold tracking-wider uppercase text-white">Ops // Alerts</h3>
        <div className="flex gap-2">
          <button
            onClick={downloadPdf}
            className="px-2 py-0.5 border border-white/20 hover:border-white/50 text-[10px] text-gray-300 hover:text-white uppercase font-bold"
          >
            PDF report
          </button>
          <button
            onClick={() => {
              loadAlerts();
              loadIngestion();
              loadMonitor();
            }}
            className="px-2 py-0.5 border border-white/20 hover:border-white/50 text-[10px] text-gray-300 hover:text-white uppercase"
          >
            Reload
          </button>
        </div>
      </div>

      {/* Alert monitors: is "no alerts" meaningful? (newest alert time + monitor state, from the API) */}
      {monitor?.inactive && monitor.message && (
        <div className="mb-3 p-2 border border-amber-400/40 bg-amber-400/[0.08] text-amber-100 rounded-sm" role="alert">
          <div className="font-bold uppercase tracking-wider text-[10px] text-amber-200">▲ Alert monitors inactive</div>
          <div className="mt-0.5 text-[11px]">{monitor.message}</div>
          {monitor.newest_alert_at && (
            <div className="mt-0.5 text-[11px] font-semibold">
              Showing historical alerts (newest {monitor.newest_alert_at.slice(0, 10)}, {ago(monitor.newest_alert_at)}); they are not current.
            </div>
          )}
          <div className="mt-0.5 text-[10px] text-amber-200/70">
            Newest alert in the database: {monitor.newest_alert_at ? monitor.newest_alert_at.slice(0, 16).replace("T", " ") + " UTC" : "none"} ·
            monitors {monitor.monitors_running ? "running" : "not running"} in this API process
          </div>
        </div>
      )}

      {/* Single ingestion status (replaces per-object Catalog Gap alerts) */}
      {ingestionError ? (
        <div className="mb-3 p-2 border border-white/15 bg-white/5 text-gray-300 rounded-sm">
          Ingestion status unavailable.
        </div>
      ) : ingestion ? (
        <div className={`mb-3 p-2 border rounded-sm ${INGESTION_STYLE[ingestion.state]}`} role="status">
          <div className="flex justify-between gap-2">
            <span className="font-bold uppercase tracking-wider">{ingestion.label}</span>
            <span className="text-[10px] opacity-80">last success {ago(ingestion.last_success_at)}</span>
          </div>
          {ingestion.reasons.length > 0 && (
            <ul className="mt-1 text-[10px] opacity-90 list-disc pl-4">
              {ingestion.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      ) : null}

      {/* Case bundling */}
      {selectedIds.length > 0 && (
        <div className="bg-[#1a0f12] border border-red-950 p-3 mb-3 rounded-sm">
          <div className="flex justify-between items-center">
            <span>{selectedIds.length} alert(s) selected for a case.</span>
            {!showCaseForm ? (
              <button
                onClick={() => setShowCaseForm(true)}
                className="bg-[#c23b3b] text-white px-3 py-1 font-bold uppercase tracking-wider hover:bg-[#a61c28]"
              >
                Create case
              </button>
            ) : (
              <button onClick={() => setShowCaseForm(false)} className="border border-white/20 px-2 py-1 text-gray-400 hover:text-white">
                Cancel
              </button>
            )}
          </div>
          {showCaseForm && (
            <form onSubmit={handleCreateCase} className="mt-3 space-y-2 border-t border-white/10 pt-3">
              <label className="block text-[10px] text-gray-400">
                Case title
                <input
                  type="text"
                  value={caseTitle}
                  onChange={(e) => setCaseTitle(e.target.value)}
                  className="mt-1 w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white focus:outline-none focus:border-white/40"
                  required
                />
              </label>
              <label className="block text-[10px] text-gray-400">
                Analyst notes
                <textarea
                  value={caseNotes}
                  onChange={(e) => setCaseNotes(e.target.value)}
                  className="mt-1 w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white h-16 focus:outline-none focus:border-white/40 resize-none"
                />
              </label>
              <button
                type="submit"
                disabled={caseSubmitting}
                className="w-full bg-emerald-700 hover:bg-emerald-600 disabled:bg-emerald-950 text-white font-bold py-1 uppercase"
              >
                {caseSubmitting ? "Creating case..." : "Confirm new case"}
              </button>
            </form>
          )}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-2 mb-2 bg-white/5 p-2 rounded-sm border border-white/5 items-center">
        <label className="flex items-center gap-1 text-[10px] text-gray-400">
          Range
          <select
            value={range}
            onChange={(e) => setRange(e.target.value as AlertRange)}
            aria-label="Time range"
            className="bg-black/60 border border-white/10 rounded px-1 py-1 text-white focus:outline-none"
          >
            <option value="14d">14 days</option>
            <option value="90d">90 days</option>
            <option value="all">All</option>
          </select>
        </label>
        <label className="flex items-center gap-1 text-[10px] text-gray-400">
          Severity
          <select
            value={minSeverity}
            onChange={(e) => setMinSeverity(e.target.value as AlertSeverity)}
            className="bg-black/60 border border-white/10 rounded px-1 py-1 text-white focus:outline-none"
          >
            <option value="high">Critical + High</option>
            <option value="medium">Medium and above</option>
            <option value="info">All severities</option>
          </select>
        </label>
        <label className="flex items-center gap-1 text-[10px] text-gray-400">
          Status
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
            className="bg-black/60 border border-white/10 rounded px-1 py-1 text-white focus:outline-none"
          >
            <option value="active">Open + acknowledged</option>
            <option value="open">Open</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="closed">Closed</option>
            <option value="all">All</option>
          </select>
        </label>
        <input
          type="text"
          placeholder="Filter rule..."
          value={filterRule}
          onChange={(e) => setFilterRule(e.target.value)}
          className="flex-1 min-w-[8rem] bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none"
        />
        <label className="flex items-center gap-1 text-[10px] text-gray-400" title="Same-assembly conjunctions and legacy catalog gaps">
          <input type="checkbox" checked={includeSuppressed} onChange={(e) => setIncludeSuppressed(e.target.checked)} />
          Show suppressed
        </label>
      </div>

      <div className="flex gap-3 text-[10px] text-gray-400 mb-2 px-1">
        <span>{visible.length} shown</span>
        {(["critical", "high", "medium", "low", "info"] as AlertSeverity[])
          .filter((s) => counts[s])
          .map((s) => (
            <span key={s} className="uppercase">
              {s}: {counts[s]}
            </span>
          ))}
      </div>

      {actionError && (
        <div className="mb-2 p-2 border border-red-900/60 bg-red-950/40 text-red-200 rounded-sm flex justify-between">
          <span>{actionError}</span>
          <button onClick={() => setActionError(null)} className="text-red-300 hover:text-white" aria-label="Dismiss message">
            ×
          </button>
        </div>
      )}

      {/* List */}
      <div className="flex-1 min-h-0 overflow-y-auto panel-scroll space-y-1 pr-1">
        {loading ? (
          <div className="text-gray-500 text-center py-8">Loading alerts...</div>
        ) : loadError ? (
          <div className="text-red-300 text-center py-8">{loadError}</div>
        ) : visible.length === 0 ? (
          <div className="text-gray-500 text-center py-8 px-4">
            No alerts match these filters ({RANGE_LABEL[range]}).
            {minSeverity === "high" && <div className="text-[10px] mt-1">Default view shows Critical and High only.</div>}
            {monitor?.inactive && (
              <div className="text-[10px] mt-1 text-amber-200/80">
                The monitors have not produced alerts recently, so an empty list does not mean there is no risk.
              </div>
            )}
          </div>
        ) : (
          visible.map((a) => {
            const sev = (a.severity || "info") as AlertSeverity;
            const isActive = a.status === "open" || a.status === "acknowledged";
            return (
              <div key={a.id} className="p-2 border border-white/5 bg-[#07090e] hover:bg-white/5 transition-colors">
                <div className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(a.id)}
                    onChange={() => toggleSelect(a.id)}
                    className="mt-0.5 accent-[#c23b3b] cursor-pointer"
                    aria-label={`Select alert ${a.id}`}
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`px-1.5 py-0.5 border rounded-sm text-[9px] font-bold uppercase ${SEVERITY_STYLE[sev]}`}
                        title={a.severity_reason || undefined}
                      >
                        {sev}
                        {a.severity_provisional ? "*" : ""}
                      </span>
                      <span className="text-[#f2ab3b]">{RULE_LABEL[a.rule] || a.rule}</span>
                      {screeningPill(a) && (
                        <span className="px-1.5 py-0.5 border border-white/15 rounded-full text-[9px] text-gray-300" data-testid="screening-pill">
                          {screeningPill(a)}
                        </span>
                      )}
                      {a.experimental && (
                        <span className="px-1 border border-purple-700/60 text-purple-300 text-[9px] uppercase rounded-sm">Experimental</span>
                      )}
                      {a.suppressed_reason && (
                        <span className="px-1 border border-gray-600 text-gray-400 text-[9px] rounded-sm" title={a.suppressed_reason}>
                          suppressed
                        </span>
                      )}
                      <span className={`ml-auto px-1.5 py-0.5 border rounded-sm text-[9px] uppercase ${STATUS_STYLE[a.status] || ""}`}>
                        {a.status}
                      </span>
                    </div>

                    <div className="mt-1 text-[10px] text-gray-300">
                      <button className="text-white hover:underline font-bold" onClick={() => onAlertClick?.(a.entity_id)}>
                        #{a.entity_id}
                      </button>
                      {a.related_entity_id != null && (
                        <>
                          {" ↔ "}
                          <button className="text-white hover:underline font-bold" onClick={() => onAlertClick?.(a.related_entity_id as number)}>
                            #{a.related_entity_id}
                          </button>
                        </>
                      )}
                      <span className="text-gray-400"> · {metricText(a)}</span>
                      <span className="text-gray-500 tabular-nums"> · {a.created_at.slice(0, 16).replace("T", " ")} UTC ({ago(a.created_at)})</span>
                    </div>

                    {a.severity_reason && <div className="mt-0.5 text-[10px] text-gray-400">{a.severity_reason}</div>}
                    {a.label && <div className="mt-0.5 text-[9px] text-gray-500 italic">{a.label}</div>}

                    {a.status === "acknowledged" && a.acknowledged_by && (
                      <div className="mt-0.5 text-[9px] text-gray-500">
                        Acknowledged by {a.acknowledged_by} {a.acknowledged_at ? `· ${new Date(a.acknowledged_at).toLocaleString()}` : ""}
                      </div>
                    )}
                    {a.status === "closed" && (
                      <div className="mt-0.5 text-[9px] text-gray-500">
                        Closed by {a.closed_by || "unknown"} · {a.close_reason}
                      </div>
                    )}

                    {isActive && (
                      <div className="mt-1.5 flex gap-1 justify-end">
                        {a.status === "open" && (
                          <button
                            onClick={() => handleAcknowledge(a.id)}
                            disabled={busyId === a.id}
                            className="bg-yellow-700/20 hover:bg-yellow-700 text-yellow-300 hover:text-white px-2 py-0.5 border border-yellow-500/20 text-[9px] rounded-sm uppercase disabled:opacity-50"
                          >
                            Acknowledge
                          </button>
                        )}
                        {closingId !== a.id && (
                          <button
                            onClick={() => {
                              setClosingId(a.id);
                              setCloseReason("");
                            }}
                            className="bg-gray-800 hover:bg-gray-600 text-gray-300 hover:text-white px-2 py-0.5 text-[9px] rounded-sm uppercase"
                          >
                            Close…
                          </button>
                        )}
                      </div>
                    )}

                    {closingId === a.id && (
                      <form onSubmit={(e) => handleClose(e, a.id)} className="mt-1.5 flex gap-1">
                        <input
                          autoFocus
                          type="text"
                          value={closeReason}
                          onChange={(e) => setCloseReason(e.target.value)}
                          placeholder="Reason for closing (required)"
                          minLength={3}
                          maxLength={2000}
                          required
                          className="flex-1 bg-black/60 border border-white/15 rounded px-2 py-0.5 text-white focus:outline-none focus:border-white/40"
                        />
                        <button
                          type="submit"
                          disabled={busyId === a.id || closeReason.trim().length < 3}
                          className="bg-gray-700 hover:bg-gray-500 text-white px-2 py-0.5 text-[9px] rounded-sm uppercase disabled:opacity-40"
                        >
                          Close alert
                        </button>
                        <button type="button" onClick={() => setClosingId(null)} className="text-gray-400 hover:text-white px-1 text-[9px]">
                          Cancel
                        </button>
                      </form>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
      <div className="mt-2 text-[9px] text-gray-500">
        All alerts (conjunction, proximity, decay, maneuver) are TLE-based screening, not operational; no collision probability. Maneuver alerts are experimental. * = severity computed on read
        (not yet stored).
      </div>
    </div>
  );
}
