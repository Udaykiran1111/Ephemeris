import { useState, useEffect, useRef } from "react";
import { TrajectoryTimeline, ConjunctionMatch } from "../api";
import MissionTimeline from "./MissionTimeline";
import NearbyObjectWidget from "./NearbyObjectWidget";
import { mono, mutedText } from "../theme";

interface LaunchVisualizationProps {
  timeline: TrajectoryTimeline;
  planLabel: string;
  vehicleClass: string;
  siteLabel: string;
  conjunctions?: ConjunctionMatch[];
}

const ALTITUDE_REGIMES: { alt: number; label: string }[] = [
  { alt: 600, label: "EXOSPHERE" },
  { alt: 500, label: "UPPER LEO" },
  { alt: 400, label: "ISS / LEO LEVEL" },
  { alt: 100, label: "KÁRMÁN LINE" },
  { alt: 85, label: "MESOSPHERE" },
  { alt: 50, label: "STRATOSPHERE" },
  { alt: 12, label: "TROPOSPHERE" },
  { alt: 0, label: "GROUND" },
];

export default function LaunchVisualization({
  timeline,
  planLabel,
  vehicleClass,
  siteLabel,
  conjunctions = [],
}: LaunchVisualizationProps) {
  const [simulationTimeSec, setSimulationTimeSec] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speedMultiplier, setSpeedMultiplier] = useState(1);
  const [selectedConjunction, setSelectedConjunction] = useState<ConjunctionMatch | null>(null);

  const animationFrameRef = useRef<number | null>(null);
  const lastTickRef = useRef<number | null>(null);

  const duration = timeline.duration_sec || 1;
  const points = timeline.points;

  useEffect(() => {
    setSimulationTimeSec(0);
    setIsPlaying(false);
  }, [timeline]);

  useEffect(() => {
    if (!isPlaying) {
      if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
      lastTickRef.current = null;
      return;
    }
    const tick = (now: number) => {
      if (lastTickRef.current !== null) {
        const deltaSec = (now - lastTickRef.current) / 1000;
        setSimulationTimeSec((prev) => {
          const next = prev + deltaSec * speedMultiplier;
          if (next >= duration) {
            setIsPlaying(false);
            return duration;
          }
          return next;
        });
      }
      lastTickRef.current = now;
      animationFrameRef.current = requestAnimationFrame(tick);
    };
    animationFrameRef.current = requestAnimationFrame(tick);
    return () => {
      if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
    };
  }, [isPlaying, speedMultiplier, duration]);

  function getCurrentState() {
    if (points.length === 0) return { altKm: 0, velKmS: 0 };
    if (simulationTimeSec <= 0) {
      const first = points[0];
      return { altKm: first.alt_km, velKmS: Math.hypot(...first.vel_eci) };
    }
    if (simulationTimeSec >= duration) {
      const last = points[points.length - 1];
      return { altKm: last.alt_km, velKmS: Math.hypot(...last.vel_eci) };
    }
    let idx = points.findIndex((p) => p.t_sec >= simulationTimeSec);
    if (idx <= 0) idx = 1;
    const p0 = points[idx - 1];
    const p1 = points[idx];
    const dt = p1.t_sec - p0.t_sec;
    const factor = dt > 0 ? (simulationTimeSec - p0.t_sec) / dt : 0;
    const altKm = p0.alt_km + (p1.alt_km - p0.alt_km) * factor;
    const vel = [0, 1, 2].map((i) => p0.vel_eci[i] + (p1.vel_eci[i] - p0.vel_eci[i]) * factor);
    return { altKm, velKmS: Math.hypot(...vel) };
  }

  const { altKm, velKmS } = getCurrentState();
  const visiblePoints = points.filter((p) => p.t_sec <= simulationTimeSec);
  const maxAltScale = Math.max(600, ...points.map((p) => p.alt_km), 350);
  const altToPercent = (alt: number) => Math.min(95, Math.max(2, (alt / maxAltScale) * 90));
  const currentRocketYPercent = altToPercent(altKm);

  function formatClock(sec: number): string {
    const hrs = Math.floor(sec / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    const secs = Math.floor(sec % 60);
    return `${hrs.toString().padStart(2, "0")}:${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  }

  const isThrusting =
    visiblePoints.length > 0 && visiblePoints[visiblePoints.length - 1].stage_index !== undefined && simulationTimeSec < duration;

  return (
    <div className="flex flex-col h-full bg-black text-gray-200 border border-white/10 rounded-md overflow-hidden">
      {/* Header / HUD */}
      <div className="bg-black border-b border-white/10 px-4 py-3 flex justify-between items-center shrink-0">
        <div>
          <div className="text-sm font-semibold text-white">{planLabel}</div>
          <p className="text-xs text-gray-500 mt-0.5">
            {vehicleClass.toUpperCase()} · {siteLabel}
          </p>
        </div>
        <div className="flex items-center gap-6">
          <div className="text-right">
            <div className="text-xs text-gray-500 uppercase">Mission Clock</div>
            <div className={`${mono} text-base text-white`}>T+ {formatClock(simulationTimeSec)}</div>
          </div>
          <div className="text-right">
            <div className="text-xs text-gray-500 uppercase">Altitude</div>
            <div className={`${mono} text-base text-white`}>
              {altKm.toFixed(1)} <span className="text-xs text-gray-500">km</span>
            </div>
          </div>
          <div className="text-right">
            <div className="text-xs text-gray-500 uppercase">Velocity</div>
            <div className={`${mono} text-base text-white`}>
              {velKmS.toFixed(3)} <span className="text-xs text-gray-500">km/s</span>
            </div>
          </div>
        </div>
      </div>

      {/* Playback controls */}
      <div className="bg-black border-b border-white/10 px-4 py-2 flex justify-between items-center shrink-0 text-sm">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setIsPlaying(!isPlaying)}
            className="px-3 py-1 bg-white/10 hover:bg-white/20 border border-white/20 text-white font-medium rounded-md transition-colors"
          >
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button
            onClick={() => {
              setSimulationTimeSec(0);
              setIsPlaying(false);
            }}
            className="px-3 py-1 border border-white/15 hover:border-white/40 text-gray-400 hover:text-white font-medium rounded-md transition-colors"
          >
            Reset
          </button>
          <div className="flex items-center gap-1 ml-3 border-l border-white/10 pl-3">
            <span className="text-gray-500 text-xs mr-1">Speed</span>
            {[1, 2, 5, 10].map((spd) => (
              <button
                key={spd}
                onClick={() => setSpeedMultiplier(spd)}
                className={`px-2 py-0.5 border text-xs font-medium rounded-md transition-colors ${
                  speedMultiplier === spd ? "bg-white text-black border-white" : "border-white/15 text-gray-400 hover:text-white"
                }`}
              >
                {spd}×
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3 w-1/3">
          <span className={mutedText}>Progress</span>
          <input
            type="range"
            min={0}
            max={duration}
            step={0.5}
            value={simulationTimeSec}
            onChange={(e) => setSimulationTimeSec(parseFloat(e.target.value))}
            className="flex-grow accent-white cursor-pointer"
          />
          <span className="text-gray-400 text-xs">{Math.round((simulationTimeSec / duration) * 100)}%</span>
        </div>
      </div>

      {/* Main ascent area */}
      <div className="flex-grow relative flex overflow-hidden bg-black">
        <div className="w-44 border-r border-white/10 p-3 flex flex-col justify-between text-xs">
          <div className="text-xs text-gray-500 font-medium uppercase tracking-wide mb-2">Altitude Regimes</div>
          <div className="space-y-4">
            {ALTITUDE_REGIMES.map((r) => (
              <div key={r.label} className="flex justify-between items-center text-gray-400">
                <span className="font-medium">{r.alt} KM</span>
                <span className="text-xs text-gray-600">{r.label}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="flex-grow relative flex flex-col justify-end p-6 overflow-hidden">
          <div className="absolute inset-0 pointer-events-none flex flex-col justify-between py-6 opacity-20">
            {ALTITUDE_REGIMES.map((r) => (
              <div key={r.label} className="w-full h-px bg-white/20" />
            ))}
          </div>

          {points.length > 0 && (
            <div className="absolute inset-0 pointer-events-none">
              <svg className="w-full h-full">
                {visiblePoints.map((p, idx) => {
                  if (idx === 0) return null;
                  const prev = visiblePoints[idx - 1];
                  const y1 = 100 - altToPercent(prev.alt_km);
                  const y2 = 100 - altToPercent(p.alt_km);
                  const x1 = 20 + (prev.t_sec / duration) * 60;
                  const x2 = 20 + (p.t_sec / duration) * 60;
                  return <line key={idx} x1={`${x1}%`} y1={`${y1}%`} x2={`${x2}%`} y2={`${y2}%`} stroke="rgba(255,255,255,0.7)" strokeWidth="2.5" />;
                })}
              </svg>

              {conjunctions.map((c, idx) => {
                if (c.t_sec > simulationTimeSec) return null;
                const pointAtT = points.reduce((closest, p) => (Math.abs(p.t_sec - c.t_sec) < Math.abs(closest.t_sec - c.t_sec) ? p : closest), points[0]);
                const xPct = 20 + (c.t_sec / duration) * 60;
                const yPct = altToPercent(pointAtT.alt_km);
                return (
                  <div
                    key={idx}
                    onClick={() => setSelectedConjunction(c)}
                    className="absolute pointer-events-auto cursor-pointer flex items-center gap-2 -translate-x-1/2 -translate-y-1/2"
                    style={{ left: `${xPct}%`, top: `${100 - yPct}%` }}
                  >
                    <div className="w-2.5 h-2.5 bg-red-500 border border-white rounded-full" />
                    <div className="bg-black border border-red-500/50 px-2 py-1 rounded-sm text-xs text-white">
                      <span className="font-medium">{c.entity_name || `#${c.norad_id}`}</span>
                      <span className="text-red-400 ml-1">{c.miss_distance_km.toFixed(1)} km</span>
                    </div>
                  </div>
                );
              })}

              <div
                className="absolute flex items-center gap-3 -translate-x-1/2 -translate-y-1/2 transition-all duration-75"
                style={{ left: `${20 + (simulationTimeSec / duration) * 60}%`, top: `${100 - currentRocketYPercent}%` }}
              >
                <div className="bg-white text-black p-1.5 rounded-full shadow-2xl">
                  <svg className="w-4 h-4 transform rotate-45" fill="currentColor" viewBox="0 0 24 24">
                    <path d="M12 2.5s-4.5 4.5-4.5 10.5c0 2.2.8 4.2 2 5.7L8 21.5l3.5-1.5 3.5 1.5-1.5-2.8c1.2-1.5 2-3.5 2-5.7C15.5 7 12 2.5 12 2.5z" />
                  </svg>
                </div>
                <div className="bg-black border border-white/30 px-2.5 py-1 rounded-md text-xs text-white">
                  <div className="font-medium">{vehicleClass.toUpperCase()}</div>
                  <div className="text-gray-500">
                    {altKm.toFixed(1)} km · {velKmS.toFixed(2)} km/s
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="border-t-2 border-white/30 pt-2 flex justify-between items-center text-xs text-gray-400 font-medium bg-black/90 px-2">
            <span>GROUND // {siteLabel.toUpperCase()}</span>
            <span>{timeline.termination_reason.replace(/_/g, " ").toUpperCase()}</span>
          </div>
        </div>
      </div>

      <div className="p-3 bg-black border-t border-white/10 shrink-0">
        <MissionTimeline timeline={timeline} currentTimeSec={simulationTimeSec} />
      </div>

      <NearbyObjectWidget conjunction={selectedConjunction} onClose={() => setSelectedConjunction(null)} />
    </div>
  );
}
