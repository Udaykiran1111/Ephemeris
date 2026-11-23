import { useMemo, useState } from "react";
import { EvaluatedPlanSummary } from "../../api";
import { mutedText, subtleLabel, mono, confidenceBadgeClass, confidenceLabel } from "../../theme";

interface TrajectoryOverlayChartProps {
  plans: EvaluatedPlanSummary[]; // must have .trajectory populated
  selectedPlanIds: Set<string>;
  onToggle: (planId: string) => void;
  onReplay: (plan: EvaluatedPlanSummary) => void;
  maxSelectable?: number;
}

const CHART_W = 900;
const CHART_H = 420;
const PAD_L = 56;
const PAD_B = 36;
const PAD_T = 16;
const PAD_R = 16;

export default function TrajectoryOverlayChart({
  plans,
  selectedPlanIds,
  onToggle,
  onReplay,
  maxSelectable = 24,
}: TrajectoryOverlayChartProps) {
  const [hoveredPlanId, setHoveredPlanId] = useState<string | null>(null);

  const plottable = plans.filter((p) => p.trajectory && p.trajectory.points.length > 0);

  const { maxT, maxAlt } = useMemo(() => {
    let mt = 1;
    let ma = 1;
    for (const p of plottable) {
      if (!selectedPlanIds.has(p.plan_id)) continue;
      for (const pt of p.trajectory!.points) {
        if (pt.t_sec > mt) mt = pt.t_sec;
        if (pt.alt_km > ma) ma = pt.alt_km;
      }
    }
    return { maxT: mt, maxAlt: ma * 1.08 };
  }, [plottable, selectedPlanIds]);

  const xScale = (t: number) => PAD_L + (t / maxT) * (CHART_W - PAD_L - PAD_R);
  const yScale = (alt: number) => CHART_H - PAD_B - (alt / maxAlt) * (CHART_H - PAD_T - PAD_B);

  function pathFor(plan: EvaluatedPlanSummary): string {
    const pts = plan.trajectory!.points;
    // Sample down for SVG path size if very dense
    const step = Math.max(1, Math.floor(pts.length / 400));
    let d = "";
    for (let i = 0; i < pts.length; i += step) {
      const p = pts[i];
      d += `${i === 0 ? "M" : "L"}${xScale(p.t_sec).toFixed(1)},${yScale(p.alt_km).toFixed(1)} `;
    }
    return d;
  }

  const yGridAlts = useMemo(() => {
    const steps = 5;
    return Array.from({ length: steps + 1 }, (_, i) => (maxAlt / steps) * i);
  }, [maxAlt]);

  return (
    <div className="flex-1 bg-black border border-white/10 rounded-md flex flex-col overflow-hidden">
      <div className="px-4 py-3 border-b border-white/10 flex items-center justify-between">
        <div>
          <span className="text-sm font-semibold text-white">Ascent Trajectories</span>
          <span className={`${mutedText} ml-2`}>
            {selectedPlanIds.size} of {plottable.length} shown (max {maxSelectable})
          </span>
        </div>
        {plottable.length > 0 && (
          <span className={`text-xs px-1.5 py-0.5 rounded border ${confidenceBadgeClass(plottable[0].trajectory_confidence)}`}>
            {confidenceLabel(plottable[0].trajectory_confidence)}
          </span>
        )}
      </div>

      <div className="flex-1 min-h-[360px] p-4">
        {plottable.length === 0 ? (
          <div className={`${mutedText} h-full flex items-center justify-center`}>No plans to display yet.</div>
        ) : (
          <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} className="w-full h-full">
            {/* Grid */}
            {yGridAlts.map((alt, i) => (
              <g key={i}>
                <line
                  x1={PAD_L}
                  x2={CHART_W - PAD_R}
                  y1={yScale(alt)}
                  y2={yScale(alt)}
                  stroke="rgba(255,255,255,0.08)"
                />
                <text x={PAD_L - 8} y={yScale(alt) + 3} fill="rgba(255,255,255,0.4)" fontSize="11" textAnchor="end">
                  {alt.toFixed(0)}
                </text>
              </g>
            ))}
            <text
              x={16}
              y={CHART_H / 2}
              fill="rgba(255,255,255,0.35)"
              fontSize="11"
              textAnchor="middle"
              transform={`rotate(-90 16 ${CHART_H / 2})`}
            >
              ALTITUDE (KM)
            </text>
            <text x={CHART_W / 2} y={CHART_H - 6} fill="rgba(255,255,255,0.35)" fontSize="11" textAnchor="middle">
              TIME (S)
            </text>

            {/* Lines */}
            {plottable.map((plan) => {
              const isSelected = selectedPlanIds.has(plan.plan_id);
              if (!isSelected) return null;
              const isHovered = hoveredPlanId === plan.plan_id;
              const isRejected = plan.status === "REJECTED";
              return (
                <path
                  key={plan.plan_id}
                  d={pathFor(plan)}
                  fill="none"
                  stroke={isRejected ? "rgba(248,113,113,0.85)" : "white"}
                  strokeWidth={isHovered ? 3 : 1.6}
                  strokeOpacity={isHovered ? 1 : 0.75}
                  style={{ cursor: "pointer" }}
                  onMouseEnter={() => setHoveredPlanId(plan.plan_id)}
                  onMouseLeave={() => setHoveredPlanId(null)}
                  onClick={() => onToggle(plan.plan_id)}
                />
              );
            })}
          </svg>
        )}
      </div>

      {/* Legend / selection list */}
      <div className="border-t border-white/10 max-h-40 overflow-y-auto">
        <div className="grid grid-cols-2 gap-x-4 px-4 py-2">
          {plottable.map((plan) => {
            const isSelected = selectedPlanIds.has(plan.plan_id);
            const disabled = !isSelected && selectedPlanIds.size >= maxSelectable;
            return (
              <label
                key={plan.plan_id}
                className={`flex items-center gap-2 py-1 text-xs ${disabled ? "opacity-40" : "cursor-pointer"}`}
                onMouseEnter={() => setHoveredPlanId(plan.plan_id)}
                onMouseLeave={() => setHoveredPlanId(null)}
              >
                <input
                  type="checkbox"
                  checked={isSelected}
                  disabled={disabled}
                  onChange={() => onToggle(plan.plan_id)}
                  className="accent-white"
                />
                <span className={mono}>{plan.plan_id}</span>
                <span className="text-gray-500 truncate">
                  {plan.status === "ACCEPTABLE" ? `Rank #${plan.rank}` : "Rejected"}
                </span>
                <button
                  onClick={(e) => {
                    e.preventDefault();
                    onReplay(plan);
                  }}
                  className="ml-auto text-gray-400 hover:text-white underline underline-offset-2"
                >
                  Replay
                </button>
              </label>
            );
          })}
        </div>
      </div>
    </div>
  );
}
