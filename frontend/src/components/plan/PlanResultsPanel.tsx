import { useState } from "react";
import { EvaluatedPlanSummary, MasterBatchPlanResponse, exportMachinePdf, exportPlanPdf, downloadBlob } from "../../api";
import { mutedText, mono, screeningOutcomeBadgeClass, confidenceBadgeClass, confidenceLabel, buttonPrimary, buttonSecondary } from "../../theme";

interface PlanResultsPanelProps {
  machineId: string;
  batchResult: MasterBatchPlanResponse;
  selectedPlanIds: Set<string>;
  onToggle: (planId: string) => void;
  onReplay: (plan: EvaluatedPlanSummary) => void;
}

function PlanCard({
  plan,
  selected,
  onToggle,
  onReplay,
}: {
  plan: EvaluatedPlanSummary;
  selected: boolean;
  onToggle: () => void;
  onReplay: () => void;
}) {
  return (
    <div className={`border rounded-md p-3 ${selected ? "border-white/50 bg-white/5" : "border-white/10"}`}>
      <div className="flex items-start justify-between gap-2">
        <label className="flex items-center gap-2 cursor-pointer">
          <input type="checkbox" checked={selected} onChange={onToggle} className="accent-white" />
          <span className={`${mono} text-sm text-white`}>{plan.plan_id}</span>
          {plan.status === "ACCEPTABLE" && <span className="text-xs text-gray-400">Rank #{plan.rank}</span>}
        </label>
        <div className="flex items-center gap-1.5">
          <span className={`text-xs px-1.5 py-0.5 rounded border ${confidenceBadgeClass(plan.trajectory_confidence)}`}>
            {confidenceLabel(plan.trajectory_confidence)}
          </span>
          <span className={`text-xs px-2 py-0.5 rounded border ${screeningOutcomeBadgeClass(plan.screening_outcome)}`}>{plan.screening_outcome}</span>
        </div>
      </div>

      <div className="mt-2 text-xs text-gray-400">
        {new Date(plan.candidate_launch_time).toUTCString().replace("GMT", "UTC")}
      </div>

      <div className="grid grid-cols-2 gap-2 mt-2 text-xs">
        <div>
          <span className="text-gray-500 block">{plan.trajectory_confidence === "provided" ? "Terminal State Elements" : "Achieved Orbit"}</span>
          <span className="text-gray-200">
            {plan.achieved_perigee_km.toFixed(0)} × {plan.achieved_apogee_km.toFixed(0)} km
          </span>
        </div>
        <div>
          <span className="text-gray-500 block">Conjunctions</span>
          <span className="text-gray-200">
            {plan.total_conjunctions} ({plan.high_risk_count}H / {plan.medium_risk_count}M / {plan.low_risk_count}L)
          </span>
        </div>
        <div>
          <span className="text-gray-500 block">Closest Sampled Miss</span>
          <span className="text-gray-200">{plan.worst_miss_distance_km === null ? "—" : `${plan.worst_miss_distance_km.toFixed(1)} km`}</span>
        </div>
        <div>
          <span className="text-gray-500 block">ΔV Margin</span>
          <span className="text-gray-200">{plan.delta_v_margin_pct === null ? "Not assessed" : `${plan.delta_v_margin_pct.toFixed(1)}%`}</span>
        </div>
      </div>

      {plan.trajectory_confidence === "approximate" && (
        <div className="mt-2 text-xs text-gray-500 border-t border-white/10 pt-2">
          Approximate trajectory — this vehicle isn't hand-verified. Achieved orbit and conjunction risk carry a wider safety margin than a Validated plan.
        </div>
      )}

      {plan.closest_object && (
        <div className="mt-2 text-xs text-gray-400 border-t border-white/10 pt-2">
          Closest supplied sample: {new Date(plan.closest_object.trajectory_timestamp).toUTCString().replace("GMT", "UTC")} (T+{plan.closest_object.t_sec.toFixed(0)}s), {plan.closest_object.miss_distance_km.toFixed(2)} km at {plan.closest_object.relative_velocity_km_s.toFixed(2)} km/s relative velocity.
        </div>
      )}

      {plan.status === "REJECTED" && (
        <div className="mt-2 text-xs text-red-400/90 border-t border-white/10 pt-2">
          {plan.rejection_reason}: {plan.rejection_detail}
        </div>
      )}

      {plan.data_quality_warnings.length > 0 && (
        <div className="mt-2 text-xs text-gray-500 border-t border-white/10 pt-2 space-y-1">
          {plan.data_quality_warnings.map((warning) => <p key={warning}>{warning}</p>)}
        </div>
      )}

      {plan.nearby_objects.length > 0 && (
        <div className="mt-2 border-t border-white/10 pt-2">
          <div className="text-xs text-gray-500 mb-1">Nearby objects — closest supplied sample per object</div>
          <div className="max-h-32 overflow-y-auto text-xs">
            {plan.nearby_objects.slice(0, 8).map((encounter) => (
              <div key={encounter.norad_id} className="grid grid-cols-[1fr_auto_auto_auto] gap-2 py-1 border-b border-white/5 text-gray-300">
                <span className="truncate">{encounter.entity_name || `NORAD ${encounter.norad_id}`} · {encounter.norad_id}</span>
                <span title={encounter.trajectory_timestamp}>T+{encounter.t_sec.toFixed(0)}s</span>
                <span>{encounter.miss_distance_km.toFixed(2)} km</span>
                <span>{encounter.relative_velocity_km_s.toFixed(2)} km/s</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <button onClick={onReplay} className="mt-2 text-xs text-gray-400 hover:text-white underline underline-offset-2">
        Replay ascent
      </button>
    </div>
  );
}

export default function PlanResultsPanel({
  machineId,
  batchResult,
  selectedPlanIds,
  onToggle,
  onReplay,
}: PlanResultsPanelProps) {
  const [showFullLedger, setShowFullLedger] = useState(false);
  const [exportingMachine, setExportingMachine] = useState(false);
  const [exportingPlan, setExportingPlan] = useState(false);

  const selectedCount = selectedPlanIds.size;
  const planButtonLabel =
    selectedCount === 0 ? "Select plans to export" : selectedCount === 1 ? "Export Plan Profile" : `Export Comparison (${selectedCount})`;

  async function handleExportMachinePdf() {
    setExportingMachine(true);
    try {
      const blob = await exportMachinePdf(machineId, batchResult.batch_id);
      downloadBlob(blob, `${machineId}_${batchResult.batch_id}_machine.pdf`);
    } catch (err: any) {
      alert(`Machine PDF export failed: ${err.message}`);
    } finally {
      setExportingMachine(false);
    }
  }

  async function handleExportPlanPdf() {
    if (selectedCount === 0) return;
    setExportingPlan(true);
    try {
      const blob = await exportPlanPdf(machineId, batchResult.batch_id, Array.from(selectedPlanIds));
      const kind = selectedCount > 1 ? "comparison" : "profile";
      downloadBlob(blob, `${machineId}_${batchResult.batch_id}_plan_${kind}.pdf`);
    } catch (err: any) {
      alert(`Plan PDF export failed: ${err.message}`);
    } finally {
      setExportingPlan(false);
    }
  }

  return (
    <div className="w-96 shrink-0 bg-black border border-white/10 rounded-md flex flex-col overflow-hidden">
      <div className="px-4 py-3 border-b border-white/10">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold text-white">Ranked Candidate Times</span>
          <span className={mutedText}>{batchResult.total_simulated} evaluated</span>
        </div>
        <div className={`${mutedText} mt-0.5`}>Batch {batchResult.batch_id}</div>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        <div className="text-xs font-medium text-gray-500 uppercase tracking-wide px-1 pb-1">
          Top {batchResult.top_plans.length}
        </div>
        {batchResult.top_plans.length === 0 ? (
          <div className={`${mutedText} px-1 pb-3`}>
            No screenable clear candidate was ranked. Review the full ledger; `CANNOT_SCREEN` is not a clear result.
          </div>
        ) : (
          batchResult.top_plans.map((plan) => (
            <PlanCard
              key={plan.plan_id}
              plan={plan}
              selected={selectedPlanIds.has(plan.plan_id)}
              onToggle={() => onToggle(plan.plan_id)}
              onReplay={() => onReplay(plan)}
            />
          ))
        )}

        <button
          onClick={() => setShowFullLedger((v) => !v)}
          className="w-full text-left text-xs font-medium text-gray-500 uppercase tracking-wide px-1 pt-3 pb-1 hover:text-gray-300"
        >
          {showFullLedger ? "Hide" : "Show"} full ledger ({batchResult.rejection_ledger.length} rejected/unranked)
        </button>
        {showFullLedger &&
          batchResult.rejection_ledger.map((plan) => (
            <PlanCard
              key={plan.plan_id}
              plan={plan}
              selected={selectedPlanIds.has(plan.plan_id)}
              onToggle={() => onToggle(plan.plan_id)}
              onReplay={() => onReplay(plan)}
            />
          ))}
      </div>

      <div className="border-t border-white/10 p-3 space-y-2">
        <button onClick={handleExportPlanPdf} disabled={selectedCount === 0 || exportingPlan} className={buttonPrimary}>
          {exportingPlan ? "Generating…" : planButtonLabel}
        </button>
        <button onClick={handleExportMachinePdf} disabled={exportingMachine} className={`${buttonSecondary} w-full`}>
          {exportingMachine ? "Generating…" : "Export Machine PDF"}
        </button>
      </div>
    </div>
  );
}
