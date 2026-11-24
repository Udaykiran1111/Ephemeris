import { useEffect, useState } from "react";
import {
  MachineSummary,
  MachineDetail,
  MasterBatchPlanResponse,
  BestHourResult,
  EvaluatedPlanSummary,
  CreateMachineResponse,
  BatchJobStatus,
  listMachines,
  getMachine,
  startBatchRun,
  pollBatchRun,
  runBestHour,
  getBatchRun,
  getBestHourRun,
} from "../api";
import MachineHistoryRail from "./plan/MachineHistoryRail";
import NewMachineModal from "./plan/NewMachineModal";
import BatchRunningOverlay from "./plan/BatchRunningOverlay";
import TrajectoryOverlayChart from "./plan/TrajectoryOverlayChart";
import PlanResultsPanel from "./plan/PlanResultsPanel";
import BestHourPanel from "./plan/BestHourPanel";
import PlanPlaybackModal from "./plan/PlanPlaybackModal";
import { panel, panelHeader, sectionTitle, subtleLabel, mutedText, buttonPrimary, buttonSecondary } from "../theme";

export default function LaunchPlanPanel() {
  const [machines, setMachines] = useState<MachineSummary[]>([]);
  const [loadingMachines, setLoadingMachines] = useState(true);
  const [selectedMachineId, setSelectedMachineId] = useState<string | null>(null);
  const [machineDetail, setMachineDetail] = useState<MachineDetail | null>(null);

  const [showNewMachineModal, setShowNewMachineModal] = useState(false);
  const [alsoScanBestHour, setAlsoScanBestHour] = useState(false);
  const [running, setRunning] = useState(false);
  const [jobStatus, setJobStatus] = useState<BatchJobStatus | null>(null);
  const [runningBestHourOnly, setRunningBestHourOnly] = useState(false);

  const [batchResult, setBatchResult] = useState<MasterBatchPlanResponse | null>(null);
  const [bestHourResult, setBestHourResult] = useState<BestHourResult | null>(null);
  const [selectedPlanIds, setSelectedPlanIds] = useState<Set<string>>(new Set());
  const [playbackPlan, setPlaybackPlan] = useState<EvaluatedPlanSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    refreshMachineList();
  }, []);

  async function refreshMachineList() {
    setLoadingMachines(true);
    try {
      setMachines(await listMachines());
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoadingMachines(false);
    }
  }

  async function handleSelectMachine(machineId: string) {
    setSelectedMachineId(machineId);
    setBatchResult(null);
    setBestHourResult(null);
    setSelectedPlanIds(new Set());
    setError(null);
    try {
      const detail = await getMachine(machineId);
      setMachineDetail(detail);

      if (detail.batch_runs.length > 0) {
        const latest = detail.batch_runs[detail.batch_runs.length - 1];
        const result = await getBatchRun(machineId, latest.run_id);
        setBatchResult(result);
        setSelectedPlanIds(new Set(result.top_plans.map((p) => p.plan_id)));
      }
      if (detail.best_hour_runs.length > 0) {
        const latestBH = detail.best_hour_runs[detail.best_hour_runs.length - 1];
        setBestHourResult(await getBestHourRun(machineId, latestBH.run_id));
      }
    } catch (err: any) {
      setError(err.message);
    }
  }

  function handleMachineCreated(result: CreateMachineResponse) {
    setShowNewMachineModal(false);
    refreshMachineList();
    setSelectedMachineId(result.machine_id);
    setMachineDetail({ machine_id: result.machine_id, config: result.config, created_at: result.created_at, batch_runs: [], best_hour_runs: [] });
    setBatchResult(null);
    setBestHourResult(null);
    setSelectedPlanIds(new Set());
  }

  async function handleRunBatch() {
    if (!selectedMachineId) return;
    setRunning(true);
    setJobStatus(null);
    setError(null);
    try {
      const { job_id } = await startBatchRun(selectedMachineId, machineDetail?.config.provided_trajectory ? false : alsoScanBestHour);
      const finalStatus = await pollBatchRun(selectedMachineId, job_id, (status) => setJobStatus(status));

      if (finalStatus.status === "FAILED") {
        setError(finalStatus.error ?? "Batch run failed");
      } else if (finalStatus.batch_result) {
        setBatchResult(finalStatus.batch_result);
        setBestHourResult(finalStatus.best_hour_result);
        setSelectedPlanIds(new Set(finalStatus.batch_result.top_plans.map((p) => p.plan_id)));
        refreshMachineList();
        const detail = await getMachine(selectedMachineId);
        setMachineDetail(detail);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function handleRunBestHourOnly() {
    if (!selectedMachineId) return;
    setRunningBestHourOnly(true);
    setError(null);
    try {
      setBestHourResult(await runBestHour(selectedMachineId));
      refreshMachineList();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setRunningBestHourOnly(false);
    }
  }

  function togglePlanSelection(planId: string) {
    setSelectedPlanIds((prev) => {
      const next = new Set(prev);
      if (next.has(planId)) {
        next.delete(planId);
      } else if (next.size < 24) {
        next.add(planId);
      }
      return next;
    });
  }

  const allPlans = batchResult ? [...batchResult.top_plans, ...batchResult.rejection_ledger] : [];
  const isProvidedTrajectory = Boolean(machineDetail?.config.provided_trajectory);

  return (
    <div className="flex flex-col h-full bg-transparent text-gray-300 gap-4 p-1">
      {/* Header */}
      <div className="flex justify-between items-center pb-3 border-b border-white/10">
        <div>
          <h1 className="text-lg font-semibold text-white tracking-tight">Launch // Plan</h1>
          <p className={`${mutedText} mt-0.5`}>Provided-trajectory launch-window screening against the tracked-object catalogue</p>
        </div>
        <div className="text-xs text-gray-500 border border-white/10 rounded-md px-3 py-1.5">
          Open-loop ascent guidance — target altitude is not yet steered; achieved orbit reflects the vehicle's natural trajectory
        </div>
      </div>

      {error && (
        <div className="text-sm text-red-400 border border-red-900/50 bg-red-950/30 rounded-md px-3 py-2">{error}</div>
      )}

      <div className="flex gap-4 flex-1 min-h-0">
        <MachineHistoryRail
          machines={machines}
          selectedMachineId={selectedMachineId}
          loading={loadingMachines}
          onSelect={handleSelectMachine}
          onNewMachine={() => setShowNewMachineModal(true)}
        />

        {!machineDetail ? (
          <div className="flex-1 flex items-center justify-center border border-white/10 rounded-md text-gray-500 text-sm">
            Select a machine, or create a new one to begin.
          </div>
        ) : (
          <>
            {/* Left: machine config + run controls */}
            <div className="w-80 shrink-0 flex flex-col gap-4 overflow-y-auto">
              <div className={panel}>
                <div className={panelHeader}>
                  <span className={sectionTitle}>Machine Config</span>
                </div>
                <div className="p-4 space-y-3 text-sm">
                  <div>
                    <span className={subtleLabel}>Mission</span>
                    <div className="text-white mt-0.5">{machineDetail.config.mission_name}</div>
                  </div>
                  <div>
                    <span className={subtleLabel}>Vehicle</span>
                    <div className="text-white mt-0.5">{machineDetail.config.vehicle_class}</div>
                    <div className={`${mutedText} mt-0.5`}>
                      {machineDetail.config.provided_trajectory
                        ? "Provided Trajectory (V1)"
                        : machineDetail.config.custom_stages
                        ? "Custom Vehicle (Approximate)"
                        : "Reference Vehicle"}
                    </div>
                  </div>
                  {isProvidedTrajectory && machineDetail.config.provided_trajectory && (
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <span className={subtleLabel}>Input Frame</span>
                        <div className="text-white mt-0.5">{machineDetail.config.provided_trajectory.reference_frame}</div>
                      </div>
                      <div>
                        <span className={subtleLabel}>Source Epoch</span>
                        <div className="text-white mt-0.5 text-xs">{machineDetail.config.provided_trajectory.reference_epoch_utc}</div>
                      </div>
                    </div>
                  )}
                  <div>
                    <span className={subtleLabel}>Payload</span>
                    <div className="text-white mt-0.5">
                      {machineDetail.config.payload_name} ({machineDetail.config.payload_mass_kg} kg)
                    </div>
                  </div>
                  <div>
                    <span className={subtleLabel}>{isProvidedTrajectory ? "Launch Site Metadata" : "Launch Site"}</span>
                    <div className="text-white mt-0.5">{machineDetail.config.launch_site_name}</div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <span className={subtleLabel}>{isProvidedTrajectory ? "Target Alt Metadata" : "Target Alt"}</span>
                      <div className="text-white mt-0.5">{machineDetail.config.target_altitude_km} km</div>
                    </div>
                    <div>
                      <span className={subtleLabel}>{isProvidedTrajectory ? "Target Inc Metadata" : "Target Inc"}</span>
                      <div className="text-white mt-0.5">{machineDetail.config.target_inclination_deg}°</div>
                    </div>
                  </div>
                  <div>
                    <span className={subtleLabel}>Base Liftoff (UTC)</span>
                    <div className="text-white mt-0.5">{new Date(machineDetail.config.candidate_launch_time).toUTCString().replace("GMT", "UTC")}</div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <span className={subtleLabel}>Window</span>
                      <div className="text-white mt-0.5">{machineDetail.config.window_duration_hours}h</div>
                    </div>
                    <div>
                      <span className={subtleLabel}>Candidates</span>
                      <div className="text-white mt-0.5">{isProvidedTrajectory ? "Hourly + minute rescan" : machineDetail.config.num_candidates}</div>
                    </div>
                  </div>
                </div>
              </div>

              <div className={panel}>
                <div className={panelHeader}>
                  <span className={sectionTitle}>Simulate</span>
                </div>
                <div className="p-4 space-y-3">
                  {isProvidedTrajectory ? (
                    <p className="text-xs text-gray-500">
                      A single absolute TEME ephemeris can screen only its matching source epoch. Other window times and incomplete catalogue coverage return CANNOT_SCREEN; no trajectory retargeting is assumed.
                    </p>
                  ) : (
                    <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                      <input type="checkbox" checked={alsoScanBestHour} onChange={(e) => setAlsoScanBestHour(e.target.checked)} className="accent-white" />
                      Also scan for best launch hour
                    </label>
                  )}
                  <button onClick={handleRunBatch} disabled={running} className={buttonPrimary}>
                    {running ? "Screening…" : isProvidedTrajectory ? "Screen Provided Trajectory" : "Run Batch"}
                  </button>
                  {!isProvidedTrajectory && (
                    <button onClick={handleRunBestHourOnly} disabled={runningBestHourOnly} className={`${buttonSecondary} w-full`}>
                      {runningBestHourOnly ? "Scanning…" : "Find Best Launch Time (24h)"}
                    </button>
                  )}
                </div>
              </div>

              {(machineDetail.batch_runs.length > 0 || machineDetail.best_hour_runs.length > 0) && (
                <div className={panel}>
                  <div className={panelHeader}>
                    <span className={sectionTitle}>Run History</span>
                  </div>
                  <div className="max-h-56 overflow-y-auto">
                    {machineDetail.batch_runs.map((r) => (
                      <button
                        key={r.run_id}
                        onClick={async () => {
                          if (!selectedMachineId) return;
                          setBatchResult(await getBatchRun(selectedMachineId, r.run_id));
                        }}
                        className="w-full text-left px-4 py-2.5 border-b border-white/5 hover:bg-white/5 text-xs"
                      >
                        <div className="text-gray-300">{new Date(r.created_at).toUTCString().replace("GMT", "UTC")}</div>
                        <div className="text-gray-500 mt-0.5">
                          {r.top_plan_count} acceptable / {r.total_simulated} evaluated
                          {r.included_best_hour_scan ? " · with best-hour scan" : ""}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Middle: trajectory overlay or running state */}
            {running ? (
              <BatchRunningOverlay config={machineDetail.config} jobStatus={jobStatus} />
            ) : batchResult && allPlans.length > 0 ? (
              <TrajectoryOverlayChart
                plans={allPlans}
                selectedPlanIds={selectedPlanIds}
                onToggle={togglePlanSelection}
                onReplay={(plan) => setPlaybackPlan(plan)}
              />
            ) : (
              <div className="flex-1 flex items-center justify-center border border-white/10 rounded-md text-gray-500 text-sm">
                Run a batch to see ascent trajectories here.
              </div>
            )}

            {/* Right: results or best-hour */}
            <div className="w-96 shrink-0 flex flex-col gap-4 overflow-y-auto">
              {batchResult && selectedMachineId && (
                <PlanResultsPanel
                  machineId={selectedMachineId}
                  batchResult={batchResult}
                  selectedPlanIds={selectedPlanIds}
                  onToggle={togglePlanSelection}
                  onReplay={(plan) => setPlaybackPlan(plan)}
                />
              )}
              {bestHourResult && <BestHourPanel result={bestHourResult} />}
              {!batchResult && !bestHourResult && (
                <div className="flex-1 flex items-center justify-center border border-white/10 rounded-md text-gray-500 text-sm p-4 text-center">
                  Results and PDF export will appear here once a run completes.
                </div>
              )}
            </div>
          </>
        )}
      </div>

      {showNewMachineModal && <NewMachineModal onClose={() => setShowNewMachineModal(false)} onCreated={handleMachineCreated} />}

      {playbackPlan && machineDetail && (
        <PlanPlaybackModal plan={playbackPlan} config={machineDetail.config} onClose={() => setPlaybackPlan(null)} />
      )}
    </div>
  );
}
