import { EvaluatedPlanSummary, MissionRequest } from "../../api";
import LaunchVisualization from "../LaunchVisualization";
import { confidenceBadgeClass, confidenceLabel } from "../../theme";

interface PlanPlaybackModalProps {
  plan: EvaluatedPlanSummary;
  config: MissionRequest;
  onClose: () => void;
}

export default function PlanPlaybackModal({ plan, config, onClose }: PlanPlaybackModalProps) {
  if (!plan.trajectory) return null;

  const conjunctions = plan.closest_object ? [plan.closest_object] : [];

  return (
    <div className="fixed inset-0 z-50 bg-black/90 p-4 flex flex-col">
      <div className="flex justify-between items-center mb-2">
        <span className={`text-xs px-2 py-1 rounded border ${confidenceBadgeClass(plan.trajectory_confidence)}`}>
          {confidenceLabel(plan.trajectory_confidence)} trajectory
        </span>
        <button onClick={onClose} className="text-gray-400 hover:text-white text-sm border border-white/15 hover:border-white/40 rounded-md px-3 py-1.5">
          Close Replay
        </button>
      </div>
      <div className="flex-1 min-h-0">
        <LaunchVisualization
          timeline={plan.trajectory}
          planLabel={`${plan.plan_id} — ${config.mission_name}`}
          vehicleClass={config.vehicle_class}
          siteLabel={config.launch_site_name}
          conjunctions={conjunctions}
        />
      </div>
    </div>
  );
}
