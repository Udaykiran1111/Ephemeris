import { useEffect, useState } from "react";

function formatCountdown(target: Date): string {
  const diff = target.getTime() - Date.now();
  if (diff <= 0) return "Launched";

  const days = Math.floor(diff / 86400000);
  const hours = Math.floor((diff % 86400000) / 3600000);
  const minutes = Math.floor((diff % 3600000) / 60000);
  const seconds = Math.floor((diff % 60000) / 1000);

  if (days > 0) return `${days}d ${hours}h ${minutes}m`;
  if (hours > 0) return `${hours}h ${minutes}m ${seconds}s`;
  return `${minutes}m ${seconds}s`;
}

export default function Countdown({ net }: { net: string | null }) {
  const [label, setLabel] = useState("--");

  useEffect(() => {
    if (!net) {
      setLabel("TBD");
      return;
    }
    const target = new Date(net);
    const tick = () => setLabel(formatCountdown(target));
    tick();
    const interval = setInterval(tick, 1000);
    return () => clearInterval(interval);
  }, [net]);

  return <span className="font-mono text-white">{label}</span>;
}
