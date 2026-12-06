import { useEffect, useState } from "react";
import { fetchPlanWording, type PlanWording } from "../../api";

let cached: PlanWording | null = null;

/** Fixed result wording from the server (one source: backend/plan/wording.py). Fetched once per page load. */
export function usePlanWording(): PlanWording | null {
  const [wording, setWording] = useState<PlanWording | null>(cached);
  useEffect(() => {
    if (cached) return;
    fetchPlanWording().then((w) => { cached = w; setWording(w); }).catch(() => undefined);
  }, []);
  return wording;
}
