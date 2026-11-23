import React from "react";
import { TrajectoryTimeline } from "../api";

interface LaunchTelemetryProps {
  timeline: TrajectoryTimeline | null;
  currentTimeSec: number;
  currentAltKm: number;
  currentVelKmS: number;
}

export default function LaunchTelemetry({
  timeline,
  currentTimeSec,
  currentAltKm,
  currentVelKmS,
}: LaunchTelemetryProps) {
  // In V2, meco/seco are in the `events` array, not top-level fields.
  // Fall back to reasonable defaults for vehicles without explicit events.
  const mecoEvent = timeline?.events?.find((e: any) => e.label === "MECO");
  const secoEvent = timeline?.events?.find((e: any) => e.label === "SECO" || e.label === "SECO / ORBIT INSERTION");
  const mecoTime = mecoEvent?.t_sec ?? (timeline as any)?.meco_time_sec ?? 154;
  const secoTime = secoEvent?.t_sec ?? (timeline as any)?.seco_time_sec ?? 494;
  const totalDuration = timeline?.duration_sec || 500;

  // Determine current flight phase
  let phase = "STANDBY";
  let stage = "STAGE 1";
  if (currentTimeSec > 0) {
    if (currentTimeSec < mecoTime) {
      phase = "STAGE 1 ASCENT / POWERED FLIGHT";
      stage = "STAGE 1";
    } else if (currentTimeSec >= mecoTime && currentTimeSec < mecoTime + 10) {
      phase = "MECO / STAGE SEPARATION";
      stage = "COAST / SEPARATION";
    } else if (currentTimeSec >= mecoTime + 10 && currentTimeSec < secoTime) {
      phase = "STAGE 2 ASCENT / VACUUM IGNITION";
      stage = "STAGE 2";
    } else if (currentTimeSec >= secoTime && currentTimeSec < totalDuration) {
      phase = "SECO / ORBITAL COAST";
      stage = "COAST";
    } else {
      phase = "TARGET ORBIT INSERTION COMPLETE";
      stage = "ORBITAL INSERTION";
    }
  }

  const formatClock = (sec: number) => {
    const hrs = Math.floor(sec / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    const secs = Math.floor(sec % 60);
    return `${hrs.toString().padStart(2, "0")}:${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  };

  return (
    <div className="bg-[#080808] border border-white/10 p-3 rounded-sm font-mono space-y-2 select-none">
      <div className="flex justify-between items-center border-b border-white/10 pb-1.5 text-[10px]">
        <span className="text-gray-400 font-bold uppercase tracking-wider">LIVE ASCENT TELEMETRY</span>
        <span className="text-emerald-400 font-bold tracking-widest">T+ {formatClock(currentTimeSec)}</span>
      </div>

      <div className="grid grid-cols-2 gap-2 text-[10px]">
        <div className="bg-black/60 p-2 border border-white/10 rounded-sm">
          <div className="text-gray-500 uppercase font-bold text-[8.5px]">ALTITUDE</div>
          <div className="text-white text-base font-bold mt-0.5 font-mono">
            {currentAltKm.toFixed(2)} <span className="text-xs font-normal text-gray-400">KM</span>
          </div>
        </div>

        <div className="bg-black/60 p-2 border border-white/10 rounded-sm">
          <div className="text-gray-500 uppercase font-bold text-[8.5px]">VELOCITY</div>
          <div className="text-white text-base font-bold mt-0.5 font-mono">
            {currentVelKmS.toFixed(3)} <span className="text-xs font-normal text-gray-400">KM/S</span>
          </div>
        </div>
      </div>

      <div className="bg-black/40 p-2 border border-white/10 rounded-sm space-y-1 text-[9.5px]">
        <div className="flex justify-between text-gray-400">
          <span className="uppercase text-gray-500">FLIGHT PHASE:</span>
          <span className="text-white font-bold">{phase}</span>
        </div>
        <div className="flex justify-between text-gray-400">
          <span className="uppercase text-gray-500">VEHICLE STAGE:</span>
          <span className="text-gray-200 font-bold">{stage}</span>
        </div>
        <div className="flex justify-between text-gray-400 text-[8.5px] pt-1 border-t border-white/5">
          <span>MECO: {currentTimeSec >= mecoTime ? "COMPLETE" : "PENDING"}</span>
          <span>SECO: {currentTimeSec >= secoTime ? "COMPLETE" : "PENDING"}</span>
          <span>INSERTION: {currentTimeSec >= totalDuration ? "COMPLETE" : "PENDING"}</span>
        </div>
      </div>
    </div>
  );
}
