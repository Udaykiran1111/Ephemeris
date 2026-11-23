import { TrajectoryTimeline } from "../api";

interface MissionTimelineProps {
  timeline: TrajectoryTimeline | null;
  currentTimeSec: number;
}

function formatSec(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
}

export default function MissionTimeline({ timeline, currentTimeSec }: MissionTimelineProps) {
  if (!timeline || timeline.events.length === 0) {
    return (
      <div className="bg-black border border-white/10 rounded-md p-4 text-gray-500 text-sm text-center">
        Awaiting trajectory data
      </div>
    );
  }

  const totalDuration = timeline.duration_sec;

  return (
    <div className="bg-black border border-white/10 rounded-md p-4">
      <div className="flex justify-between items-center text-xs font-medium text-gray-500 uppercase tracking-wide mb-3">
        <span>Mission Event Track</span>
        <span className="font-mono tabular-nums">T+ {formatSec(currentTimeSec)}</span>
      </div>

      <div className="relative pt-2 pb-1">
        <div className="absolute top-1/2 left-2 right-2 h-px bg-white/15 -translate-y-1/2" />
        <div
          className="absolute top-1/2 left-2 h-px bg-white -translate-y-1/2 transition-all duration-150"
          style={{ width: `${Math.min(100, Math.max(0, (currentTimeSec / totalDuration) * 100))}%` }}
        />

        <div className="relative flex justify-between items-center z-10 px-1">
          {timeline.events.map((ev, idx) => {
            const isCompleted = currentTimeSec >= ev.t_sec + 2;
            const isActive = currentTimeSec >= ev.t_sec - 2 && currentTimeSec <= ev.t_sec + 2;

            return (
              <div key={idx} className="flex flex-col items-center">
                <div
                  className={`w-3.5 h-3.5 rounded-full border flex items-center justify-center text-[10px] font-semibold transition-all ${
                    isActive
                      ? "bg-white border-white text-black"
                      : isCompleted
                      ? "bg-white/70 border-white/70 text-black"
                      : "bg-black border-white/30 text-gray-500"
                  }`}
                >
                  {isCompleted ? "✓" : idx + 1}
                </div>
                <span className={`text-xs font-medium mt-1.5 text-center max-w-[90px] ${isActive || isCompleted ? "text-white" : "text-gray-500"}`}>
                  {ev.label}
                </span>
                <span className="text-xs text-gray-600 font-mono mt-0.5">T+{formatSec(ev.t_sec)}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
