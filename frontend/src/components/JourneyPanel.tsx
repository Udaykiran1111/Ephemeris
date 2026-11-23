import { useEffect, useState } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { fetchEntityHistory, fetchOrbitDetails, TleHistoryPoint, EntityOrbitDetails } from "../api";

export default function JourneyPanel({ entityId }: { entityId: number }) {
  const [history, setHistory] = useState<TleHistoryPoint[]>([]);
  const [details, setDetails] = useState<EntityOrbitDetails | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeSubTab, setActiveSubTab] = useState<"kepler" | "state" | "neighborhood" | "intel">("kepler");

  useEffect(() => {
    setLoading(true);
    setError(null);
    
    Promise.all([
      fetchEntityHistory(entityId, 30)
        .then((data) =>
          data.map((d) => ({
            ...d,
            epoch: new Date(d.epoch).toLocaleDateString(),
          }))
        )
        .catch(() => [] as TleHistoryPoint[]),
      fetchOrbitDetails(entityId)
        .catch((err) => {
          console.error(err);
          return null;
        })
    ])
      .then(([historyData, detailsData]) => {
        setHistory(historyData);
        setDetails(detailsData);
      })
      .catch((err) => {
        setError(err.message || "Failed to load telemetry");
      })
      .finally(() => setLoading(false));
  }, [entityId]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-8 space-y-2">
        <div className="w-5 h-5 border-2 border-amber-500 border-t-transparent rounded-full animate-spin"></div>
        <div className="text-gray-500 text-[10px] uppercase font-mono tracking-wider">Processing Keplerian Elements...</div>
      </div>
    );
  }

  if (error || !details) {
    return <div className="text-red-500 text-xs mt-2 font-mono">Error load telemetry: {error || "Empty response"}</div>;
  }

  return (
    <div className="space-y-4 font-mono text-[11px]">
      
      {/* Dynamic Classification / SSO banner */}
      <div className="flex justify-between items-center text-[10px] bg-white/5 border border-white/10 px-2 py-1 select-none">
        <span className="text-gray-500">ORBIT CLASS:</span>
        <span className="text-white font-bold">{details.orbit_class} {details.is_sso && "(SUN-SYNCHRONOUS)"}</span>
      </div>

      {/* METADATA METRICS */}
      <div className="grid grid-cols-2 gap-2 border border-white/5 bg-black/40 p-2.5">
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">COSPAR ID</span>
          <span className="text-white font-bold text-[10px]">{details.cospar_id}</span>
        </div>
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">COUNTRY / OWNER</span>
          <span className="text-white font-bold text-[10px] truncate block">{details.country}</span>
        </div>
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">LAUNCH DATE</span>
          <span className="text-white font-bold text-[10px]">{details.launch_date}</span>
        </div>
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">LAUNCH SITE</span>
          <span className="text-white font-bold text-[10px] truncate block">{details.launch_site}</span>
        </div>
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">RCS SIZE CLASS</span>
          <span className="text-white font-bold text-[10px]">{details.rcs_size_class}</span>
        </div>
        <div>
          <span className="text-gray-500 block uppercase text-[9px]">DECAY DATE</span>
          <span className="text-white font-bold text-[10px]">{details.decay_date}</span>
        </div>
      </div>

      {/* INNER TABS */}
      <div className="flex border-b border-white/10 text-[9px] uppercase tracking-wider font-bold">
        <button
          onClick={() => setActiveSubTab("kepler")}
          className={`flex-1 pb-1.5 text-center ${
            activeSubTab === "kepler" ? "text-amber-500 border-b border-amber-500" : "text-gray-500 hover:text-gray-300"
          }`}
        >
          Keplerian
        </button>
        <button
          onClick={() => setActiveSubTab("state")}
          className={`flex-1 pb-1.5 text-center ${
            activeSubTab === "state" ? "text-amber-500 border-b border-amber-500" : "text-gray-500 hover:text-gray-300"
          }`}
        >
          State
        </button>
        <button
          onClick={() => setActiveSubTab("neighborhood")}
          className={`flex-1 pb-1.5 text-center ${
            activeSubTab === "neighborhood" ? "text-amber-500 border-b border-amber-500" : "text-gray-500 hover:text-gray-300"
          }`}
        >
          Proximity
        </button>
        <button
          onClick={() => setActiveSubTab("intel")}
          className={`flex-1 pb-1.5 text-center ${
            activeSubTab === "intel" ? "text-amber-500 border-b border-amber-500" : "text-gray-500 hover:text-gray-300"
          }`}
        >
          Intel
        </button>
      </div>

      {/* TAB CONTENT SUMMARY */}
      <div className="min-h-[170px] bg-black/20">
        {activeSubTab === "kepler" && (
          <table className="w-full text-left leading-tight border-collapse">
            <tbody>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">INCLINATION</td>
                <td className="py-1.5 text-white text-right font-bold">{details.inclination_deg.toFixed(4)}°</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">RAAN</td>
                <td className="py-1.5 text-white text-right font-bold">{details.raan_deg.toFixed(4)}°</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">ECCENTRICITY</td>
                <td className="py-1.5 text-white text-right font-bold">{details.eccentricity.toFixed(7)}</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">ARGUM OF PERIGEE</td>
                <td className="py-1.5 text-white text-right font-bold">{details.arg_perigee_deg.toFixed(4)}°</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">MEAN ANOMALY</td>
                <td className="py-1.5 text-white text-right font-bold">{details.mean_anomaly_deg.toFixed(4)}°</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">MEAN MOTION</td>
                <td className="py-1.5 text-white text-right font-bold">{details.mean_motion_rev_day.toFixed(6)} rev/d</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">SEMI-MAJOR AXIS</td>
                <td className="py-1.5 text-white text-right font-bold">{details.semi_major_axis_km.toFixed(1)} km</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">ORBITAL PERIOD</td>
                <td className="py-1.5 text-white text-right font-bold">{details.period_min.toFixed(2)} min</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">BSTAR DRAG TERM</td>
                <td className="py-1.5 text-white text-right font-bold">{details.bstar.toExponential(4)}</td>
              </tr>
              <tr className="border-b border-white/5">
                <td className="py-1.5 text-gray-500">REV AT EPOCH</td>
                <td className="py-1.5 text-white text-right font-bold">#{details.rev_at_epoch}</td>
              </tr>
            </tbody>
          </table>
        )}

        {activeSubTab === "state" && details.dynamic_state && (
          <div className="space-y-3">
            <table className="w-full text-left leading-tight border-collapse">
              <tbody>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">VELOCITY MOD</td>
                  <td className="py-1.5 text-white text-right font-bold">{(details.dynamic_state.velocity_km_s * 3600.0).toFixed(0)} km/h</td>
                </tr>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">VEL VAL (m/s)</td>
                  <td className="py-1.5 text-white text-right font-bold">{(details.dynamic_state.velocity_km_s * 1000.0).toFixed(1)} m/s</td>
                </tr>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">VEL VECTOR [ECI]</td>
                  <td className="py-1.5 text-gray-400 text-right text-[10px]">
                    [{details.dynamic_state.velocity_vector[0].toFixed(2)}, {details.dynamic_state.velocity_vector[1].toFixed(2)}, {details.dynamic_state.velocity_vector[2].toFixed(2)}]
                  </td>
                </tr>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">POSITION [ECI]</td>
                  <td className="py-1.5 text-gray-400 text-right text-[10px]">
                    [{details.dynamic_state.eci_position[0].toFixed(1)}, {details.dynamic_state.eci_position[1].toFixed(1)}, {details.dynamic_state.eci_position[2].toFixed(1)}]
                  </td>
                </tr>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">POSITION [ECEF]</td>
                  <td className="py-1.5 text-gray-400 text-right text-[10px]">
                    [{details.dynamic_state.ecef_position[0].toFixed(1)}, {details.dynamic_state.ecef_position[1].toFixed(1)}, {details.dynamic_state.ecef_position[2].toFixed(1)}]
                  </td>
                </tr>
                <tr className="border-b border-white/5">
                  <td className="py-1.5 text-gray-500">TLE EPOCH AGE</td>
                  <td className="py-1.5 text-amber-500 text-right font-bold">{details.tle_age_hours.toFixed(1)} h ago</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        {activeSubTab === "neighborhood" && (
          <div className="space-y-3">
            <div className="flex justify-between items-center text-[10px] text-gray-500 mb-1 border-b border-white/5 pb-1">
              <span>PROXIMITY (1500KM CELL)</span>
              <span className="text-red-500 font-bold">ALERTS: {details.open_alert_count}</span>
            </div>
            
            {details.nearby_entities.length === 0 ? (
              <div className="text-gray-600 text-center py-8 text-[10px] uppercase">No active objects in 1500km shell.</div>
            ) : (
              <div className="space-y-2">
                {details.nearby_entities.map((nb) => (
                  <div key={nb.entity_id} className="border border-white/5 bg-white/5 p-2 rounded-sm flex justify-between items-center text-[10px]">
                    <div>
                      <div className="text-white font-bold truncate max-w-[170px]">{nb.name}</div>
                      <div className="text-gray-500 mt-0.5 uppercase text-[9px] flex gap-2">
                        <span>NORAD #{nb.norad_id}</span>
                        <span>{nb.object_type}</span>
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-amber-500 font-bold font-mono">
                        {nb.is_docked ? "DOCKED" : `${nb.distance_km.toFixed(1)} km`}
                      </div>
                      <div className="text-gray-500 text-[9px] mt-0.5">
                        {nb.is_docked ? "N/A" : `Rel: ${nb.relative_velocity_km_s.toFixed(2)} km/s`}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeSubTab === "intel" && (
          <div className="space-y-3">
            <div className="text-[#f2ab3b] text-[10px] font-bold tracking-widest uppercase mb-1">Historical Trends & Incidents</div>
            
            {/* Trends sub-table */}
            <div className="grid grid-cols-2 gap-2 text-[10px] bg-white/5 p-2 border border-white/5 mb-2.5">
              <div>
                <span className="text-gray-500 block uppercase text-[8px]">Mean Motion Drift</span>
                <span className="text-white font-bold">{details.trends.mean_motion_drift_rev_day2.toExponential(3)} rev/d²</span>
              </div>
              <div>
                <span className="text-gray-500 block uppercase text-[8px]">Inclination Drift</span>
                <span className="text-white font-bold">{details.trends.inclination_drift_deg_day.toFixed(5)}°/d</span>
              </div>
              <div className="col-span-2">
                <span className="text-gray-500 block uppercase text-[8px]">Altitude Decay Rate (Mean)</span>
                <span className="text-white font-bold">{details.trends.decay_rate_km_day.toFixed(4)} km/day</span>
              </div>
            </div>

            {/* RAG content */}
            {details.rag_incident ? (
              <div className="bg-red-950/40 border border-red-900/60 p-2.5 text-red-300 leading-normal text-[10.5px]">
                <div className="text-red-500 font-bold uppercase text-[9px] mb-1 tracking-wider font-sans">WARNING - INTELLIGENCE RECORD CONJUNCTION:</div>
                <p className="font-sans font-light leading-relaxed">{details.rag_incident}</p>
              </div>
            ) : (
              <div className="bg-white/5 border border-white/10 p-2.5 text-gray-500 leading-normal text-[10px]">
                No historical incidents or weapon tests cataloged for this entity in the RAG intelligence index.
              </div>
            )}
          </div>
        )}
      </div>

      {/* HISTORIC PATH CHART */}
      {history.length >= 2 && (
        <div className="border-t border-white/10 pt-3 space-y-3">
          <div>
            <div className="text-[10px] text-gray-500 uppercase tracking-widest mb-1.5 select-none">Altitude (perigee/apogee, km) — last 30 days</div>
            <ResponsiveContainer width="100%" height={80}>
              <LineChart data={history}>
                <XAxis dataKey="epoch" hide />
                <YAxis width={30} tick={{ fontSize: 8, fill: "#666" }} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ background: "var(--bg-panel-raised)", border: "1px solid #262626", fontSize: 10, fontFamily: "monospace" }} />
                <Line type="monotone" dataKey="apogee_km" stroke="#fafafa" dot={false} strokeWidth={1} />
                <Line type="monotone" dataKey="perigee_km" stroke="#d97706" dot={false} strokeWidth={1} />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <div>
            <div className="text-[10px] text-gray-500 uppercase tracking-widest mb-1.5 select-none">Inclination (°) — last 30 days</div>
            <ResponsiveContainer width="100%" height={70}>
              <LineChart data={history}>
                <XAxis dataKey="epoch" hide />
                <YAxis width={30} tick={{ fontSize: 8, fill: "#666" }} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ background: "var(--bg-panel-raised)", border: "1px solid #262626", fontSize: 10, fontFamily: "monospace" }} />
                <Line type="monotone" dataKey="inclination_deg" stroke="#b91c1c" dot={false} strokeWidth={1} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* PROVENANCE DISPLAY */}
      <div className="text-[8.5px] text-gray-600 border-t border-white/5 pt-2 text-right uppercase select-none">
        Source: {details.provenance_data_source}
      </div>

    </div>
  );
}
