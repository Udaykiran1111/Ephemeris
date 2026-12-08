import { OPEN_ACCESS } from "../lib/authMode";
import { useEffect, useState } from "react";
import { fetchCases, updateCase, deleteCase, fetchCaseAlerts, Case, Alert } from "../api";
import { API_BASE } from "../lib/apiBase";

interface CasesPanelProps {
  onEntitySelect?: (entityId: number) => void;
}

export default function CasesPanel({ onEntitySelect }: CasesPanelProps) {
  const [cases, setCases] = useState<Case[]>([]);
  const [selectedCase, setSelectedCase] = useState<Case | null>(null);
  const [linkedAlerts, setLinkedAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [alertsLoading, setAlertsLoading] = useState(false);
  const [filterStatus, setFilterStatus] = useState<string>("all");

  // Edit controls
  const [notes, setNotes] = useState("");
  const [status, setStatus] = useState<Case["status"]>("open");
  const [isEditing, setIsEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  const userRole = localStorage.getItem("ephemeris_role");

  useEffect(() => {
    loadCases();
  }, []);

  useEffect(() => {
    if (selectedCase) {
      setNotes(selectedCase.notes || "");
      setStatus(selectedCase.status);
      loadCaseAlerts(selectedCase.id);
    } else {
      setLinkedAlerts([]);
    }
  }, [selectedCase]);

  async function loadCases() {
    setLoading(true);
    try {
      const data = await fetchCases();
      setCases(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }

  async function loadCaseAlerts(caseId: number) {
    setAlertsLoading(true);
    try {
      const data = await fetchCaseAlerts(caseId);
      setLinkedAlerts(data);
      // A case is a collection of alerts. Selecting it resolves the first
      // linked object through the shared dashboard selection, not a local index.
      if (data[0]) onEntitySelect?.(data[0].entity_id);
    } catch (err) {
      console.error(err);
    } finally {
      setAlertsLoading(false);
    }
  }

  async function handleSave() {
    if (!selectedCase) return;
    setSaving(true);
    try {
      const updated = await updateCase(selectedCase.id, status, notes);
      setCases(prev => prev.map(c => c.id === selectedCase.id ? updated : c));
      setSelectedCase(updated);
      setIsEditing(false);
      alert("Case updated successfully!");
    } catch (err) {
      alert("Failed to update case");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(caseId: number) {
    if (!confirm("Are you sure you want to delete this case?")) return;
    try {
      await deleteCase(caseId);
      setCases(prev => prev.filter(c => c.id !== caseId));
      if (selectedCase?.id === caseId) {
        setSelectedCase(null);
      }
      alert("Case deleted.");
    } catch (err) {
      alert("Failed to delete case. Superivsor access required.");
    }
  }

  const filteredCases = cases.filter(c => {
    if (filterStatus !== "all" && c.status !== filterStatus) return false;
    return true;
  });

  return (
    <div className="flex flex-col h-full text-xs font-mono">
      {/* Title */}
      <div className="flex justify-between items-center mb-4 pb-2 border-b border-white/15">
        <h3 className="text-sm font-semibold tracking-wider uppercase text-white">Situations // Cases Log</h3>
        <button onClick={loadCases} className="px-2 py-0.5 border border-white/20 hover:border-white/50 text-[10px]">RELOAD</button>
      </div>

      <div className="grid grid-cols-2 gap-4 flex-1 min-h-0">
        {/* Left Side: Cases List */}
        <div className="flex flex-col border-r border-white/10 pr-4 overflow-y-auto panel-scroll min-h-0">
          {/* Status Filter */}
          <div className="mb-3">
             <select 
               value={filterStatus}
               onChange={(e) => setFilterStatus(e.target.value)}
               className="w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white focus:outline-none"
             >
                <option value="all">ALL DEPARTMENTS</option>
                <option value="open">OPEN</option>
                <option value="under_review">UNDER REVIEW</option>
                <option value="closed">CLOSED</option>
                <option value="escalated">ESCALATED</option>
             </select>
          </div>

          <div className="space-y-1">
            {loading ? (
              <div className="text-gray-500 text-center py-6">Loading incident archive...</div>
            ) : filteredCases.length === 0 ? (
              <div className="text-gray-600 text-center py-6">No cases recorded.</div>
            ) : (
              filteredCases.map(c => {
                let badge = "text-red-400 bg-red-950/40 border border-red-950";
                if (c.status === "under_review") badge = "text-yellow-400 bg-yellow-950/40 border border-yellow-950";
                if (c.status === "closed") badge = "text-emerald-400 bg-emerald-950/40 border border-emerald-950";
                if (c.status === "escalated") badge = "text-purple-400 bg-purple-950/40 border border-purple-990";

                return (
                  <div 
                    key={c.id}
                    onClick={() => setSelectedCase(c)}
                    className={`p-3 border rounded-sm cursor-pointer transition-all ${selectedCase?.id === c.id ? "bg-white/5 border-white/30" : "bg-[#07090e] border-white/5 hover:border-white/15"}`}
                  >
                    <div className="flex justify-between items-start gap-1">
                      <div className="font-bold text-white leading-tight truncate flex-1">{c.title}</div>
                      <span className={`px-1.5 py-0.5 text-[8px] uppercase font-bold ${badge}`}>{c.status}</span>
                    </div>
                    <div className="flex justify-between items-center text-[9px] text-gray-500 mt-2">
                      <span>Ref: #{c.id}</span>
                      <span>By: {c.created_by}</span>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Side: Case Detail */}
        <div className="overflow-y-auto panel-scroll min-h-0 pl-1">
          {selectedCase ? (
            <div className="space-y-4">
              {/* Header Details */}
              <div className="flex justify-between items-start border-b border-white/10 pb-2">
                <div>
                  <h4 className="text-white font-bold text-sm tracking-tight">{selectedCase.title}</h4>
                  <div className="text-[10px] text-gray-500 mt-1">
                    Initialized at {new Date(selectedCase.created_at).toLocaleString()} by {selectedCase.created_by}
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => {
                      const token = localStorage.getItem("ephemeris_token");
                      fetch(`${API_BASE}/reports/case/${selectedCase.id}`, {
                        headers: token ? { Authorization: `Bearer ${token}` } : {},
                      })
                        .then(r => r.blob())
                        .then(blob => {
                          const url = window.URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = url;
                          a.download = `ephemeris_case_${selectedCase.id}.pdf`;
                          a.click();
                        })
                        .catch(() => alert("Failed to download case report PDF"));
                    }}
                    className="border border-white/20 hover:border-white/50 text-gray-300 hover:text-white px-2 py-0.5 text-[9px] uppercase font-bold"
                  >
                    PDF REPORT
                  </button>
                  {(OPEN_ACCESS || userRole === "supervisor") && (
                    <button 
                      onClick={() => handleDelete(selectedCase.id)}
                      className="border border-red-500/30 text-red-400 hover:bg-red-500 hover:text-white px-2 py-0.5 text-[9px]"
                    >
                      DELETE
                    </button>
                  )}
                </div>
              </div>

              {/* Status and Notes editing */}
              <div className="bg-white/5 p-3 rounded-sm border border-white/5 space-y-3">
                {isEditing ? (
                  <>
                    <div>
                      <label className="block text-[9px] text-gray-400 mb-1">AUDIT STATUS</label>
                      <select 
                        value={status}
                        onChange={(e) => setStatus(e.target.value as any)}
                        className="w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white focus:outline-none"
                      >
                        <option value="open">OPEN</option>
                        <option value="under_review">UNDER REVIEW</option>
                        <option value="closed">CLOSED</option>
                        <option value="escalated">ESCALATED</option>
                      </select>
                    </div>

                    <div>
                      <label className="block text-[9px] text-gray-400 mb-1">ANALYSIS NOTES</label>
                      <textarea 
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full bg-[#0a0a0f] border border-white/15 rounded px-2 py-1 text-white h-24 focus:outline-none focus:border-white/40 resize-none font-mono text-[11px]"
                      />
                    </div>

                    <div className="flex gap-2">
                      <button 
                        onClick={handleSave}
                        disabled={saving}
                        className="bg-emerald-700 hover:bg-emerald-600 disabled:bg-emerald-900 text-white font-bold py-1 px-3 uppercase text-[10px]"
                      >
                        {saving ? "SAVING..." : "COMMIT CHANGES"}
                      </button>
                      <button 
                        onClick={() => setIsEditing(false)}
                        className="border border-white/20 px-3 py-1 text-[10px]"
                      >
                        Cancel
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="flex justify-between items-center text-[10px]">
                      <div>STATUS: <span className="text-white font-bold uppercase">{selectedCase.status}</span></div>
                      <button 
                        onClick={() => setIsEditing(true)}
                        className="border border-white/25 hover:border-white/50 px-2 py-0.5 text-[9px]"
                      >
                        EDIT NOTES // STATUS
                      </button>
                    </div>

                    <div>
                      <h5 className="text-[9px] text-gray-500 mb-1">CASE SUMMARY & AUDIT TRAIL</h5>
                      <p className="bg-black/45 border border-white/5 p-2 rounded text-gray-300 leading-relaxed text-[11px] whitespace-pre-line font-light">
                        {selectedCase.notes || "No analyst findings submitted."}
                      </p>
                    </div>
                  </>
                )}
              </div>

              {/* Connected Alerts */}
              <div>
                <h5 className="text-[#f2ab3b] font-bold text-[10px] uppercase mb-2">Connected Threat Alerts</h5>
                <div className="space-y-1">
                  {alertsLoading ? (
                    <div className="text-gray-500 text-center py-4">Querying links...</div>
                  ) : linkedAlerts.length === 0 ? (
                    <div className="text-gray-600 text-[10px] text-center py-4">No specific alerts correlated.</div>
                  ) : (
                    linkedAlerts.map(a => {
                      const alertDate = new Date(a.created_at).toLocaleString();
                      return (
                        <button
                          key={a.id}
                          type="button"
                          onClick={() => onEntitySelect?.(a.entity_id)}
                          className="w-full p-2 border border-white/5 bg-[#05060a] rounded-sm text-[10px] text-left hover:border-white/30 hover:bg-white/5 transition-colors"
                        >
                          <div className="flex justify-between text-white font-bold">
                            <span>#{a.id} - Catalogue entity #{a.entity_id}</span>
                            <span className="text-gray-400">{a.rule}</span>
                          </div>
                          <div className="text-gray-500 mt-1">
                            Val: {a.trigger_value?.toFixed(2)} vs Thr: {a.threshold_value?.toFixed(2)} on {alertDate}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="text-gray-600 text-center py-8">Select a case file from the list to display parameters, notes, and records.</div>
          )}
        </div>
      </div>
    </div>
  );
}
