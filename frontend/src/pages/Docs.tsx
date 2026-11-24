import StubPage from "./StubPage";

export default function Docs() {
  return (
    <StubPage title="Documentation">
      <div>
        <div className="text-white font-semibold mb-1">What's tracked</div>
        <p>Payloads, rocket bodies, and debris from CelesTrak's public element sets (OMM), loaded by a staged pipeline in
          manual, recorded runs (no automatic polling). Freshness is shown as one ingestion status.</p>
      </div>
      <div>
        <div className="text-white font-semibold mb-1">Alert rules</div>
        <ul className="list-disc list-inside space-y-1">
          <li><code>orbit_decay_anomaly</code> — perigee dropping faster than 5 km/day between element sets (ignored when a perigee is below 0 km: invalid elements)</li>
          <li><code>maneuver_detected</code> — <strong>experimental</strong>: inclination change of at least 0.1 deg/day between two element sets. Not a validated maneuver detector; RAAN is not used; alerts are capped at Medium severity.</li>
          <li><code>conjunction_risk</code> — TLE-based screening, not operational: sampled miss distance under 1 km (Critical) or 1–5 km (High); no probability of collision</li>
          <li><code>co_orbital_proximity</code> — a close approach coinciding with a recent (experimental) maneuver alert</li>
          <li>Catalogue staleness is reported as a single ingestion status, not per-object alerts.</li>
        </ul>
      </div>
      <div>
        <div className="text-white font-semibold mb-1">API</div>
        <p><code>POST /assistant/ask</code> — natural-language questions, answered only from real SQL query results and retrieved historical incidents.</p>
        <p><code>GET /entities/positions/bulk</code> — live positions for all tracked objects.</p>
        <p><code>GET /alerts</code> — flagged anomalies with literal trigger values.</p>
      </div>
    </StubPage>
  );
}
