import { useEffect, useState } from "react";
import { MissionRequest, BatchJobStatus } from "../../api";
import { mutedText, mono } from "../../theme";

interface BatchRunningOverlayProps {
  config: MissionRequest;
  jobStatus: BatchJobStatus | null; // real, polled progress — never fabricated
}

export default function BatchRunningOverlay({ config, jobStatus }: BatchRunningOverlayProps) {
  const [elapsedSec, setElapsedSec] = useState(0);
  const [sweepDeg, setSweepDeg] = useState(0);

  useEffect(() => {
    const t0 = Date.now();
    const timer = setInterval(() => setElapsedSec(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const timer = setInterval(() => setSweepDeg((d) => (d + 6) % 360), 40);
    return () => clearInterval(timer);
  }, []);

  const total = jobStatus?.total ?? config.num_candidates;
  const completed = jobStatus?.completed ?? 0;
  const pct = total > 0 ? Math.round((completed / total) * 100) : 0;
  const phase = jobStatus?.phase ?? "Starting…";

  return (
    <div className="flex-1 flex flex-col items-center justify-center bg-black border border-white/10 rounded-md p-10">
      {/* Radar sweep */}
      <div className="relative w-40 h-40 mb-8">
        <svg viewBox="0 0 200 200" className="w-full h-full">
          <circle cx="100" cy="100" r="95" stroke="rgba(255,255,255,0.12)" strokeWidth="1" fill="none" />
          <circle cx="100" cy="100" r="65" stroke="rgba(255,255,255,0.10)" strokeWidth="1" fill="none" />
          <circle cx="100" cy="100" r="35" stroke="rgba(255,255,255,0.08)" strokeWidth="1" fill="none" />
          <line x1="100" y1="5" x2="100" y2="195" stroke="rgba(255,255,255,0.06)" />
          <line x1="5" y1="100" x2="195" y2="100" stroke="rgba(255,255,255,0.06)" />
          <g transform={`rotate(${sweepDeg} 100 100)`}>
            <defs>
              <linearGradient id="sweepFade" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="white" stopOpacity="0" />
                <stop offset="100%" stopColor="white" stopOpacity="0.55" />
              </linearGradient>
            </defs>
            <path d="M100,100 L100,5 A95,95 0 0,1 165.2,34.8 Z" fill="url(#sweepFade)" />
          </g>
          <circle cx="100" cy="100" r="3" fill="white" />
        </svg>
        {/* Real progress ring overlaid on the sweep */}
        <svg viewBox="0 0 200 200" className="absolute inset-0 w-full h-full -rotate-90">
          <circle
            cx="100"
            cy="100"
            r="95"
            stroke="white"
            strokeWidth="3"
            fill="none"
            strokeDasharray={2 * Math.PI * 95}
            strokeDashoffset={2 * Math.PI * 95 * (1 - pct / 100)}
            strokeLinecap="round"
            style={{ transition: "stroke-dashoffset 0.3s ease" }}
          />
        </svg>
      </div>

      <div className={`${mono} text-3xl text-white mb-1`}>{pct}%</div>
      <div className={`${mutedText} mb-1`}>
        {completed} / {total} evaluated · {elapsedSec}s elapsed
      </div>
      {jobStatus?.status === "FAILED" && (
        <div className="text-sm text-red-400 mt-2 text-center max-w-sm">Run failed: {jobStatus.error}</div>
      )}

      <div className="text-sm text-white text-center max-w-sm mt-4">{phase}</div>
      <div className={`${mutedText} text-center max-w-sm mt-1`}>
        {config.mission_name} · {config.vehicle_class} · {config.window_duration_hours}h window
      </div>
    </div>
  );
}
