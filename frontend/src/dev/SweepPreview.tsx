import { useEffect, useState } from "react";
import type { SweepSummary } from "../api";
import SweepResults from "../components/plan/SweepResults";
import { SweepEmpty } from "../components/plan/SweepPanel";

/**
 * DEV ONLY (not in production builds): renders the Plan V2 sweep results from a saved summary so the
 * window strip can be screenshotted. /dev/sweep-preview?state=close|cannot|empty loads
 * frontend/dev-fixtures/sweep_<state>.json (git-ignored output of a read-only sweep of a SYNTHETIC
 * trajectory, written by tools/plan_v2/ui_fixtures.py). The fixtures are NOT under public/, so they are
 * never copied into a production build.
 */
const FIXTURES = import.meta.glob("../../dev-fixtures/*.json");

export default function SweepPreview() {
  const state = new URLSearchParams(window.location.search).get("state") ?? "close";
  const [summary, setSummary] = useState<SweepSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (state === "empty") return;
    const load = FIXTURES[`../../dev-fixtures/sweep_${state}.json`];
    if (!load) {
      setError(`No fixture for "${state}" (run tools/plan_v2/ui_fixtures.py).`);
      return;
    }
    load().then((m: any) => setSummary(m.default as SweepSummary)).catch((e) => setError(String(e)));
  }, [state]);
  return (
    <div style={{ background: "#000", minHeight: "100vh" }} className="text-gray-300 p-6">
      <div style={{ width: 1060 }} className="mx-auto">
        {state === "empty" ? <SweepEmpty /> : summary ? <SweepResults summary={summary} /> : <p>{error ?? "Loading…"}</p>}
      </div>
    </div>
  );
}
