import { ConjunctionMatch } from "../api";
import { riskBadgeClass, mono } from "../theme";

interface NearbyObjectWidgetProps {
  conjunction: ConjunctionMatch | null;
  onClose: () => void;
}

export default function NearbyObjectWidget({ conjunction, onClose }: NearbyObjectWidgetProps) {
  if (!conjunction) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
      <div className="bg-black border border-white/15 rounded-lg p-5 w-full max-w-md space-y-4">
        <div className="flex justify-between items-start border-b border-white/10 pb-3">
          <div>
            <div className="text-xs text-gray-500 uppercase tracking-wide">Conjunction Detail</div>
            <h3 className="text-white text-base font-semibold mt-0.5">
              {conjunction.entity_name || `NORAD ${conjunction.norad_id}`}
            </h3>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white text-sm">
            Close
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3 text-sm">
          <div>
            <span className="text-xs text-gray-500 uppercase block">NORAD ID</span>
            <span className={`${mono} text-white`}>{conjunction.norad_id}</span>
          </div>
          <div>
            <span className="text-xs text-gray-500 uppercase block">Miss Distance</span>
            <span className={`${mono} text-white`}>{conjunction.miss_distance_km.toFixed(2)} km</span>
          </div>
          <div>
            <span className="text-xs text-gray-500 uppercase block">Relative Velocity</span>
            <span className={`${mono} text-white`}>{conjunction.relative_velocity_km_s.toFixed(3)} km/s</span>
          </div>
          <div>
            <span className="text-xs text-gray-500 uppercase block">TLE Age</span>
            <span className={`${mono} text-white`}>
              {conjunction.tle_age_days !== null ? `${conjunction.tle_age_days.toFixed(1)}d` : "—"}
            </span>
          </div>
        </div>

        <div className={`p-3 border rounded-md flex items-center justify-between ${riskBadgeClass(conjunction.risk_level)}`}>
          <span className="text-sm font-semibold uppercase">{conjunction.risk_level} risk</span>
          <span className="text-xs opacity-75">Screening radius: {conjunction.screening_radius_km?.toFixed(1) ?? "—"} km</span>
        </div>

        {conjunction.fuse_case_escalated && (
          <div className="text-xs text-red-400 border border-red-900/50 bg-red-950/30 rounded-md p-2">
            Escalated to a Fuse case ({conjunction.precedent_anomaly_count} precedent anomaly alert
            {conjunction.precedent_anomaly_count === 1 ? "" : "s"} on this object)
          </div>
        )}

        <button
          onClick={onClose}
          className="w-full border border-white/15 hover:border-white/40 text-gray-300 hover:text-white py-2 text-sm font-medium rounded-md transition-colors"
        >
          Dismiss
        </button>
      </div>
    </div>
  );
}
