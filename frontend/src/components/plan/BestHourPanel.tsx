import { useState } from "react";
import { BestHourResult } from "../../api";
import { mutedText, mono, screeningOutcomeBadgeClass, confidenceBadgeClass, confidenceLabel } from "../../theme";

interface BestHourPanelProps {
  result: BestHourResult;
}

export default function BestHourPanel({ result }: BestHourPanelProps) {
  const [expandedHour, setExpandedHour] = useState<number | null>(result.best_entry?.hour_offset ?? null);

  const maxScore = Math.max(1, ...result.entries.filter((e) => e.status === "ACCEPTABLE").map((e) => e.risk_score));
  const confidence = result.entries[0]?.trajectory_confidence ?? "approximate";

  return (
    <div className="bg-black border border-white/10 rounded-md overflow-hidden">
      <div className="px-4 py-3 border-b border-white/10">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold text-white">Best Launch Hour Scan</span>
          <div className="flex items-center gap-1.5">
            <span className={`text-xs px-1.5 py-0.5 rounded border ${confidenceBadgeClass(confidence)}`}>{confidenceLabel(confidence)}</span>
            <span className={mutedText}>{result.scanned_hours}h scanned</span>
          </div>
        </div>
        <p className="text-sm text-gray-300 mt-1.5">{result.summary}</p>
      </div>

      <div className="p-4">
        <div className="flex items-end gap-1 h-24">
          {result.entries.map((e) => {
            const isBest = result.best_entry?.hour_offset === e.hour_offset;
            const heightPct = e.status === "ACCEPTABLE" ? Math.max(6, (e.risk_score / maxScore) * 100) : 100;
            return (
              <button
                key={e.hour_offset}
                onClick={() => setExpandedHour(e.hour_offset)}
                className="flex-1 flex flex-col items-center justify-end h-full group"
                title={`T+${e.hour_offset}h: ${e.screening_outcome}`}
              >
                <div
                  className={`w-full rounded-t-sm transition-all ${
                    e.status === "REJECTED" ? "bg-red-500/60" : isBest ? "bg-white" : "bg-white/30 group-hover:bg-white/50"
                  }`}
                  style={{ height: `${e.status === "REJECTED" ? 100 : heightPct}%` }}
                />
              </button>
            );
          })}
        </div>
        <div className="flex justify-between text-xs text-gray-600 mt-1">
          <span>T+0h</span>
          <span>T+{result.scanned_hours - 1}h</span>
        </div>
      </div>

      {expandedHour !== null &&
        (() => {
          const e = result.entries.find((x) => x.hour_offset === expandedHour);
          if (!e) return null;
          return (
            <div className="border-t border-white/10 p-4">
              <div className="flex items-center justify-between mb-2">
                <span className={`${mono} text-sm text-white`}>
                  T+{e.hour_offset}h — {new Date(e.candidate_launch_time).toUTCString().replace("GMT", "UTC")}
                </span>
                <span className={`text-xs px-2 py-0.5 rounded border ${screeningOutcomeBadgeClass(e.screening_outcome)}`}>{e.screening_outcome}</span>
              </div>
              <p className="text-sm text-gray-300">{e.reasoning}</p>
              <div className="grid grid-cols-3 gap-3 mt-3 text-xs">
                <div>
                  <span className="text-gray-500 block">Risk Score</span>
                  <span className="text-gray-200">{e.risk_score.toFixed(1)}</span>
                </div>
                <div>
                  <span className="text-gray-500 block">Worst Miss</span>
                  <span className="text-gray-200">{e.worst_miss_distance_km === null ? "—" : `${e.worst_miss_distance_km.toFixed(1)} km`}</span>
                </div>
                <div>
                  <span className="text-gray-500 block">Conjunctions</span>
                  <span className="text-gray-200">
                    {e.total_conjunctions} ({e.high_risk_count}H / {e.medium_risk_count}M)
                  </span>
                </div>
              </div>
            </div>
          );
        })()}
    </div>
  );
}
