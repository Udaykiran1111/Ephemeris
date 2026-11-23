import { useEffect, useState } from "react";
import StubPage from "./StubPage";

const API_BASE = import.meta.env.VITE_API_URL || "/api";


export default function Status() {
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/health`)
      .then((r) => setApiHealthy(r.ok))
      .catch(() => setApiHealthy(false));
  }, []);

  return (
    <StubPage title="System Status">
      <div className="flex items-center gap-2">
        <span className={apiHealthy ? "text-white" : "text-danger"}>●</span>
        API: {apiHealthy === null ? "Checking..." : apiHealthy ? "Operational" : "Unreachable"}
      </div>
      <p className="text-xs">
        Full ingestion pipeline health (last successful TLE fetch, last
        anomaly check run) is available via the backend's audit log —
        exposed here as this page matures past its initial version.
      </p>
    </StubPage>
  );
}
