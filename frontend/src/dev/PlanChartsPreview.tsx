/**
 * Dev-only (import.meta.env.DEV): /dev/plan-charts?set=v1|v2 renders the Plan charts from git-ignored fixtures in
 * frontend/dev-fixtures/plancharts_<set>.json, so they can be screenshotted without a live screen. The fixtures come
 * from the real screening code on the scratch catalogue with the ingestion gate set to OK for the preview (labelled
 * on the page). Never part of a production build.
 */
import { useEffect, useState } from "react";
import { V1Charts, V2Charts } from "../components/plan/PlanCharts";
import type { ProvidedScreenResult, SweepSummary } from "../api";

const FIXTURES = import.meta.glob("../../dev-fixtures/plancharts_*.json");

export default function PlanChartsPreview() {
  const set = new URLSearchParams(window.location.search).get("set") === "v2" ? "v2" : "v1";
  const [data, setData] = useState<unknown>(null);
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    const load = FIXTURES[`../../dev-fixtures/plancharts_${set}.json`];
    if (!load) { setMissing(true); return; }
    load().then((m: any) => setData(m.default ?? m));
  }, [set]);
  return (
    <div className="min-h-screen bg-black text-white p-6">
      <div className="max-w-[760px] mx-auto space-y-3">
        <p className="text-[11px] text-gray-400">
          Dev preview ({set === "v1" ? "V1/OEM: NASA ISS ephemeris slice" : "V2 sweep: SYNTHETIC 550 km ascent"}); scratch
          catalogue of 2026-12-06 with the ingestion gate set to OK for this preview only.
        </p>
        {missing && <p className="text-[12px]">No fixture: run the chart fixture script first.</p>}
        {data != null && (set === "v1" ? <V1Charts result={data as ProvidedScreenResult} /> : <V2Charts summary={data as SweepSummary} />)}
        <div id="charts-ready" data-ready={data != null ? "1" : "0"} />
      </div>
    </div>
  );
}
