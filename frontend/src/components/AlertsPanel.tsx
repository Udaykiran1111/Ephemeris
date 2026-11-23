import { useEffect, useState } from "react";
import { fetchRecentAlerts, updateAlertStatus, createCase, Alert } from "../api";

interface AlertsPanelProps {
  onAlertClick?: (noradId: number) => void;
}

export default function AlertsPanel({ onAlertClick }: AlertsPanelProps) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterRule, setFilterRule] = useState("");
  const [filterStatus, setFilterStatus] = useState<"all" | "open" | "acknowledged" | "dismissed">("open");
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  
  // Case Form
  const [showCaseForm, setShowCaseForm] = useState(false);
  const [caseTitle, setCaseTitle] = useState("");
  const [caseNotes, setCaseNotes] = useState("");
  const [caseSubmitting, setCaseSubmitting] = useState(false);

  useEffect(() => {
    loadAlerts();
  }, []);

  async function loadAlerts() {
    setLoading(true);
    try {
      const data = await fetchRecentAlerts(24 * 14); // Last 14 days
      setAlerts(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }

  async function handleStatusChange(alertId: number, status: "open" | "acknowledged" | "dismissed") {
    try {
      await updateAlertStatus(alertId, status);
      // Update locally
      setAlerts(prev => prev.map(a => a.id === alertId ? { ...a, status } : a));
    } catch (err) {
      alert("Failed to update status");
    }
  }

  async function handleCreateCase(e: React.FormEvent) {
    e.preventDefault();
    if (!caseTitle.trim()) return;
    setCaseSubmitting(true);
    try {
      await createCase(caseTitle, caseNotes, selectedIds);
      alert("Case created successfully!");
      setCaseTitle("");
      setCaseNotes("");
      setSelectedIds([]);
      setShowCaseForm(false);
    } catch (err) {
      alert("Failed to create case");
    } finally {
      setCaseSubmitting(false);
    }
  }

  const toggleSelect = (id: number) => {
    setSelectedIds(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    );
  };

  const filteredAlerts = alerts.filter(a => {
    if (filterStatus !== "all" && a.status !== filterStatus) return false;
    if (filterRule && !a.rule.toLowerCase().includes(filterRule.toLowerCase())) return false;
    return true;
  });

  return (
    <div className="flex flex-col h-full text-xs font-mono">
      {/* Title */}
      <div className="flex justify-between items-center mb-4 pb-2 border-b border-white/15">
        <h3 className="text-sm font-semibold tracking-wider uppercase text-white">Ops // Anomalies Log</h3>
        <div className="flex gap-2">
          <button 
            onClick={() => {
              const API_BASE = import.meta.env.VITE_API_URL || "/api";
              const token = localStorage.getItem("ephemeris_token");
              fetch(`${API_BASE}/reports/alerts?hours=336`, {
                headers: token ? { Authorization: `Bearer ${token}` } : {},
              })
                .then(r => r.blob())
                .then(blob => {
                  const url = window.URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = "ephemeris_alerts_report.pdf";
                  a.click();
                })
                .catch(() => alert("Failed to download alert report PDF"));
            }}
            className="px-2 py-0.5 border border-white/20 hover:border-white/50 text-[10px] text-gray-300 hover:text-white uppercase font-bold"
          >
            PDF REPORT
          </button>
          <button onClick={loadAlerts} className="px-2 py-0.5 border border-white/20 hover:border-white/50 text-[10px] text-gray-300 hover:text-white">RELOAD</button>
        </div>
      </div>

      {/* Case bundling action bar */}
      {selectedIds.length > 0 && (
        <div className="bg-[#1a0f12] border border-red-950 p-3 mb-4 rounded-sm">
          <div className="flex justify-between items-center">
            <span>{selectedIds.length} alert(s) selected for bundling.</span>
            {!showCaseForm ? (
              <button 
                onClick={() => setShowCaseForm(true)} 
                className="bg-[#c23b3b] text-white px-3 py-1 font-bold uppercase tracking-wider hover:bg-[#a61c28]"
              >
                CREATE CASE
              </button>
            ) : (
              <button 
                onClick={() => setShowCaseForm(false)} 
                className="border border-white/20 px-2 py-1 text-gray-400 hover:text-white"
              >
                Cancel
              </button>
            )}
          </div>

          {showCaseForm && (
            <form onSubmit={handleCreateCase} className="mt-3 space-y-2 border-t border-white/10 pt-3">
              <div>
                <label className="block text-[10px] text-gray-400 mb-1">CASE INVESTIGATION TITLE</label>
                <input 
                  type="text" 
                  value={caseTitle} 
                  onChange={(e) => setCaseTitle(e.target.value)} 
                  placeholder="e.g. Starlink-2544 unexpected inclination decay"
                  className="w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white focus:outline-none focus:border-white/40"
                  required
                />
              </div>
              <div>
                <label className="block text-[10px] text-gray-400 mb-1">ANALYST NOTES / INTIAL FINDINGS</label>
                <textarea 
                  value={caseNotes} 
                  onChange={(e) => setCaseNotes(e.target.value)} 
                  placeholder="Add details of proximity, maneuver patterns or conjunction parameters..." 
                  className="w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white h-16 focus:outline-none focus:border-white/40 resize-none"
                />
              </div>
              <button 
                type="submit" 
                disabled={caseSubmitting}
                className="w-full bg-emerald-700 hover:bg-emerald-600 disabled:bg-emerald-950 text-white font-bold py-1 uppercase"
              >
                {caseSubmitting ? "INITIATING CASE..." : "CONFIRM NEW INVESTIGATION"}
              </button>
            </form>
          )}
        </div>
      )}

      {/* Filters */}
      <div className="flex gap-2 mb-4 bg-white/5 p-2 rounded-sm border border-white/5">
        <div className="flex-1">
          <input 
            type="text" 
            placeholder="Filter rule name..." 
            value={filterRule}
            onChange={(e) => setFilterRule(e.target.value)}
            className="w-full bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none"
          />
        </div>
        <select 
          value={filterStatus} 
          onChange={(e) => setFilterStatus(e.target.value as any)} 
          className="bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none"
        >
          <option value="all">ALL STATUS</option>
          <option value="open">OPEN</option>
          <option value="acknowledged">ACKNOWLEDGED</option>
          <option value="dismissed">DISMISSED</option>
        </select>
      </div>

      {/* Grid Header */}
      <div className="grid grid-cols-12 gap-2 text-[10px] text-gray-500 uppercase font-bold px-2 py-1 border-b border-white/5 mb-1">
        <div className="col-span-1">Box</div>
        <div className="col-span-3">Norad // Rule</div>
        <div className="col-span-5">Metrics</div>
        <div className="col-span-3 text-right">Actions</div>
      </div>

      {/* List Container */}
      <div className="flex-grow overflow-y-auto space-y-1 pr-1 max-h-[50vh]">
        {loading ? (
          <div className="text-gray-500 text-center py-8">Loading anomaly ledger...</div>
        ) : filteredAlerts.length === 0 ? (
          <div className="text-gray-600 text-center py-8">No matching anomalies found.</div>
        ) : (
          filteredAlerts.map((a) => {
            const dateStr = new Date(a.created_at).toLocaleString();
            let statusColor = "text-red-400 bg-red-950/40 border border-red-900/40";
            if (a.status === "acknowledged") statusColor = "text-yellow-400 bg-yellow-950/40 border border-yellow-900/40";
            if (a.status === "dismissed") statusColor = "text-gray-500 bg-gray-950/40 border border-transparent";

            return (
              <div 
                key={a.id} 
                className="grid grid-cols-12 gap-2 p-2 hover:bg-white/5 transition-colors border border-white/5 items-center bg-[#07090e]"
              >
                {/* Checkbox */}
                <div className="col-span-1 flex justify-center">
                  <input 
                    type="checkbox" 
                    checked={selectedIds.includes(a.id)}
                    onChange={() => toggleSelect(a.id)}
                    className="accent-[#c23b3b] cursor-pointer"
                  />
                </div>

                {/* Entity & Rule */}
                <div className="col-span-3">
                  <div className="text-white hover:underline cursor-pointer font-bold" onClick={() => onAlertClick?.(a.entity_id)}>
                    #{a.entity_id}
                  </div>
                  <div className="text-[10px] text-[#f2ab3b] truncate" title={a.rule}>{a.rule}</div>
                </div>

                {/* Metric detail */}
                <div className="col-span-5 text-[10px] leading-tight text-gray-300">
                  <div className="truncate">Val: <span className="text-white font-mono">{a.trigger_value?.toFixed(3) || "N/A"}</span> vs Thr: <span className="text-white font-mono">{a.threshold_value?.toFixed(3) || "N/A"}</span></div>
                  <div className="text-gray-500 text-[9px] mt-0.5">{dateStr}</div>
                </div>

                {/* Actions */}
                <div className="col-span-3 flex justify-end gap-1">
                  {a.status === "open" ? (
                    <>
                      <button 
                        onClick={() => handleStatusChange(a.id, "acknowledged")} 
                        className="bg-yellow-700/20 hover:bg-yellow-700 text-yellow-300 hover:text-white px-1.5 py-0.5 border border-yellow-500/20 text-[9px] rounded-sm transition-all"
                      >
                        ACK
                      </button>
                      <button 
                        onClick={() => handleStatusChange(a.id, "dismissed")} 
                        className="bg-gray-800 hover:bg-gray-600 text-gray-400 hover:text-white px-1.5 py-0.5 text-[9px] rounded-sm transition-all"
                      >
                        DIS
                      </button>
                    </>
                  ) : (
                    <span className={`px-2 py-0.5 text-[9px] rounded-sm font-semibold uppercase ${statusColor}`}>
                      {a.status}
                    </span>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
