import StubPage from "./StubPage";

export default function Docs() {
  return (
    <StubPage title="Documentation">
      <div>
        <div className="text-white font-semibold mb-1">What's tracked</div>
        <p>Payloads, rocket bodies, and debris from CelesTrak's public TLE catalog, refreshed hourly.</p>
      </div>
      <div>
        <div className="text-white font-semibold mb-1">Alert rules</div>
        <ul className="list-disc list-inside space-y-1">
          <li><code>orbit_decay_anomaly</code> — perigee dropping faster than 5 km/day between TLEs</li>
          <li><code>maneuver_detected</code> — inclination or RAAN change beyond natural perturbation</li>
          <li><code>catalog_gap</code> — no new TLE for 3+ days on a previously active object</li>
          <li><code>conjunction_risk</code> — two objects' propagated orbits closer than 5km</li>
          <li><code>co_orbital_proximity</code> — a close approach coinciding with a recent maneuver</li>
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
