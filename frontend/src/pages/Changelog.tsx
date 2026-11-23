import StubPage from "./StubPage";

const PHASES = [
  { phase: "Phase 1", title: "Data Pipeline", body: "CelesTrak TLE ingestion, SGP4 orbital propagation." },
  { phase: "Phase 2", title: "3D Application Core", body: "Rotating Earth (true sidereal rate), live object plotting, fly-to camera, click-to-inspect." },
  { phase: "Phase 3", title: "Anomaly Detection", body: "Orbit decay, maneuver, and catalog-gap rules, each with a literal trigger value and threshold." },
  { phase: "Phase 4", title: "Conjunction & Shadowing", body: "Forward-propagated close-approach detection, including co-orbital proximity flagging." },
  { phase: "Phase 5", title: "ISS Feed & Launches", body: "Live NASA ISS camera embed, Launch Library integration with auto-promotion to tracked entities." },
  { phase: "Phase 6", title: "Region Look-Angle", body: "Ground-location overhead-pass calculation, computed independently via SGP4." },
  { phase: "Phase 7", title: "Cases, RBAC, Audit Log", body: "Investigation workflow with three access roles and a full audit trail." },
  { phase: "Phase 8", title: "Situation Reports", body: "On-demand PDF summaries of tracked objects, alerts, and open cases." },
  { phase: "Phase 9", title: "RAG", body: "Retrieval over a curated corpus of real historical orbital incidents." },
  { phase: "Phase 10", title: "AI Assistant", body: "Natural-language queries, grounded only in real SQL results and retrieved incidents." },
  { phase: "Phase 11", title: "Launch Alerts", body: "Double opt-in email subscriptions for upcoming launches." },
  { phase: "Phase 0 / 12", title: "Public Front & Polish", body: "Marketing homepage, live space news, launch ticker, status page, this page." },
];

export default function Changelog() {
  return (
    <StubPage title="Changelog">
      <div className="space-y-5">
        {PHASES.map((p) => (
          <div key={p.phase}>
            <div className="text-white text-xs font-mono">{p.phase}</div>
            <div className="text-white font-semibold">{p.title}</div>
            <div className="text-sm">{p.body}</div>
          </div>
        ))}
      </div>
    </StubPage>
  );
}
