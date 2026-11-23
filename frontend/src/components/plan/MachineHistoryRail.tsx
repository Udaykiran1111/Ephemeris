import { MachineSummary } from "../../api";
import { mutedText } from "../../theme";

interface MachineHistoryRailProps {
  machines: MachineSummary[];
  selectedMachineId: string | null;
  loading: boolean;
  onSelect: (machineId: string) => void;
  onNewMachine: () => void;
}

function relativeTime(iso: string | null): string {
  if (!iso) return "No runs yet";
  const diffMs = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export default function MachineHistoryRail({
  machines,
  selectedMachineId,
  loading,
  onSelect,
  onNewMachine,
}: MachineHistoryRailProps) {
  return (
    <div className="w-64 shrink-0 bg-black border border-white/10 rounded-md flex flex-col overflow-hidden">
      <div className="px-4 py-3 border-b border-white/10 flex items-center justify-between">
        <span className="text-sm font-semibold text-white">Machines</span>
        <button
          onClick={onNewMachine}
          className="w-7 h-7 flex items-center justify-center rounded-md bg-white text-black text-base font-semibold hover:bg-gray-200 transition-colors"
          title="New Machine"
        >
          +
        </button>
      </div>

      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className={`${mutedText} px-4 py-6 text-center`}>Loading history…</div>
        ) : machines.length === 0 ? (
          <div className={`${mutedText} px-4 py-6 text-center leading-relaxed`}>
            No machines yet.
            <br />
            Create one to begin.
          </div>
        ) : (
          <ul>
            {machines.map((m) => {
              const isSelected = m.machine_id === selectedMachineId;
              return (
                <li key={m.machine_id}>
                  <button
                    onClick={() => onSelect(m.machine_id)}
                    className={`w-full text-left px-4 py-3 border-b border-white/5 transition-colors ${
                      isSelected ? "bg-white/10" : "hover:bg-white/5"
                    }`}
                  >
                    <div className="text-sm font-medium text-white truncate">{m.mission_name}</div>
                    <div className="text-xs text-gray-500 mt-0.5 truncate">{m.vehicle_class}</div>
                    <div className="flex items-center justify-between mt-1.5">
                      <span className="text-xs text-gray-500">
                        {m.batch_run_count + m.best_hour_run_count} run{m.batch_run_count + m.best_hour_run_count === 1 ? "" : "s"}
                      </span>
                      <span className="text-xs text-gray-600">{relativeTime(m.last_run_at)}</span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
