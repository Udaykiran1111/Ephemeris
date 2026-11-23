import { useEffect, useState } from "react";
import {
  MissionRequest,
  CustomVehicleStage,
  ProvidedTrajectory,
  createMachine,
  CreateMachineResponse,
  LaunchSite,
  listLaunchSites,
} from "../../api";
import { input, select, buttonPrimary, buttonGhost, buttonSecondary, subtleLabel, mutedText } from "../../theme";

// "validated" reflects backend/plan/trajectory.py's REFERENCE_VEHICLES - only
// falcon9_leo currently carries validated=True there. Everything else falls
// back to universal (approximate) guidance honestly, not silently.
const VEHICLES = [
  { id: "falcon9_leo", name: "Falcon 9 (LEO)", validated: true },
  { id: "falcon9_gto", name: "Falcon 9 (GTO)", validated: false },
  { id: "falcon_heavy", name: "Falcon Heavy", validated: false },
  { id: "electron", name: "Electron", validated: false },
  { id: "ariane62", name: "Ariane 62", validated: false },
  { id: "pslv_sso", name: "PSLV-SSO", validated: false },
  { id: "long_march_5", name: "Long March 5", validated: false },
  { id: "atlas_v_401", name: "Atlas V 401", validated: false },
];

type SourceTier = "reference" | "custom" | "provided";
const ENABLE_LEGACY_TRAJECTORY_TIERS = import.meta.env.VITE_ENABLE_LEGACY_TRAJECTORY_TIERS === "true";

const PROVIDED_TRAJECTORY_TEMPLATE = `{
  "reference_frame": "TEME",
  "reference_epoch_utc": "REPLACE_WITH_UTC_TIMESTAMP",
  "time_convention": "seconds_since_reference_epoch",
  "position_units": "km",
  "velocity_units": "km/s",
  "points": []
}`;

interface NewMachineModalProps {
  onClose: () => void;
  onCreated: (result: CreateMachineResponse) => void;
}

function defaultLaunchTime(): string {
  const now = new Date();
  now.setHours(now.getHours() + 2, 0, 0, 0);
  return now.toISOString().slice(0, 16);
}

function emptyCustomStage(): CustomVehicleStage {
  return { thrust_n: 1000000, m_wet_kg: 50000, m_dry_kg: 5000, burn_time_s: 150, max_g: 4.0 };
}

export default function NewMachineModal({ onClose, onCreated }: NewMachineModalProps) {
  const [sourceTier, setSourceTier] = useState<SourceTier>("provided");

  // Shared fields
  const [missionName, setMissionName] = useState("EO-SAT Deployment");
  const [payloadName, setPayloadName] = useState("Sentinel Earth Observer");
  const [payloadMassKg, setPayloadMassKg] = useState(1200);
  const [siteLat, setSiteLat] = useState(28.562);
  const [siteLon, setSiteLon] = useState(-80.577);
  const [siteName, setSiteName] = useState("Cape Canaveral SLC-40");
  const [launchSites, setLaunchSites] = useState<LaunchSite[]>([]);
  const [selectedSiteId, setSelectedSiteId] = useState<string>("ccafs_slc40");
  const [targetAltitudeKm, setTargetAltitudeKm] = useState(500);
  const [targetInclinationDeg, setTargetInclinationDeg] = useState(51.6);
  const [launchTime, setLaunchTime] = useState(defaultLaunchTime());
  const [windowHours, setWindowHours] = useState(4);
  const [numCandidates, setNumCandidates] = useState(20);

  // Tier 1 - Reference Vehicle
  const [vehicleClass, setVehicleClass] = useState("falcon9_leo");

  // Tier 3 - Custom Vehicle
  const [customStages, setCustomStages] = useState<CustomVehicleStage[]>([emptyCustomStage()]);
  const [customCdArea, setCustomCdArea] = useState(10.0);
  const [customVehicleName, setCustomVehicleName] = useState("My Custom Vehicle");

  // Tier 2 - Provided Trajectory
  const [providedTrajectoryText, setProvidedTrajectoryText] = useState(
    PROVIDED_TRAJECTORY_TEMPLATE
  );
  const [providedVehicleName, setProvidedVehicleName] = useState("Customer-Supplied Vehicle");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listLaunchSites()
      .then(setLaunchSites)
      .catch(() => setLaunchSites([])); // fall back to manual entry silently if the catalog can't be reached
  }, []);

  function handleSiteSelect(siteId: string) {
    setSelectedSiteId(siteId);
    if (siteId === "custom") return; // keep current manual values, just unlock the fields
    const site = launchSites.find((s) => s.site_id === siteId);
    if (site) {
      setSiteName(site.name);
      setSiteLat(site.lat);
      setSiteLon(site.lon);
    }
  }

  function updateCustomStage(index: number, patch: Partial<CustomVehicleStage>) {
    setCustomStages((prev) => prev.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }

  function addCustomStage() {
    if (customStages.length >= 6) return;
    setCustomStages((prev) => [...prev, emptyCustomStage()]);
  }

  function removeCustomStage(index: number) {
    if (customStages.length <= 1) return;
    setCustomStages((prev) => prev.filter((_, i) => i !== index));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const config: MissionRequest = {
        mission_name: missionName,
        payload_name: payloadName,
        payload_mass_kg: payloadMassKg,
        target_altitude_km: targetAltitudeKm,
        target_inclination_deg: targetInclinationDeg,
        vehicle_class: vehicleClass,
        launch_site_lat: siteLat,
        launch_site_lon: siteLon,
        launch_site_name: siteName,
        candidate_launch_time: new Date(launchTime).toISOString(),
        window_duration_hours: windowHours,
        num_candidates: numCandidates,
      };

      if (sourceTier === "custom") {
        config.vehicle_class = customVehicleName;
        config.custom_stages = customStages;
        config.custom_cd_area_m2 = customCdArea;
      } else if (sourceTier === "provided") {
        let parsed: ProvidedTrajectory;
        try {
          parsed = JSON.parse(providedTrajectoryText);
          if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error("must be an object with frame, epoch, units, and points");
          if (parsed.reference_frame !== "TEME") throw new Error('reference_frame must be "TEME" for the SGP4 catalogue screen');
          if (parsed.time_convention !== "seconds_since_reference_epoch") throw new Error('time_convention must be "seconds_since_reference_epoch"');
          if (parsed.position_units !== "km" || parsed.velocity_units !== "km/s") throw new Error('position_units must be "km" and velocity_units must be "km/s"');
          if (!Array.isArray(parsed.points) || parsed.points.length < 2) throw new Error("points must contain at least two ordered state vectors");
        } catch (parseErr: any) {
          throw new Error(`Provided trajectory JSON is invalid: ${parseErr.message}`);
        }
        config.vehicle_class = providedVehicleName;
        config.provided_trajectory = parsed;
      }

      const result = await createMachine(config);
      onCreated(result);
    } catch (err: any) {
      setError(err.message ?? "Failed to create machine");
    } finally {
      setSubmitting(false);
    }
  }

  const tierTabClass = (tier: SourceTier) =>
    `flex-1 py-2 text-sm font-medium rounded-md border transition-colors ${
      sourceTier === tier ? "bg-white text-black border-white" : "bg-black text-gray-400 border-white/15 hover:text-white hover:border-white/30"
    }`;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
      <div className="bg-black border border-white/15 rounded-lg w-full max-w-xl max-h-[92vh] overflow-y-auto">
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/10">
          <div>
            <h2 className="text-base font-semibold text-white">New Machine</h2>
            <p className="text-xs text-gray-500 mt-0.5">Mission configuration and trajectory source for this simulation set</p>
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-white text-sm">
            Close
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className={subtleLabel}>Mission Name</label>
            <input className={`${input} mt-1`} value={missionName} onChange={(e) => setMissionName(e.target.value)} required />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={subtleLabel}>Payload Name</label>
              <input className={`${input} mt-1`} value={payloadName} onChange={(e) => setPayloadName(e.target.value)} />
            </div>
            <div>
              <label className={subtleLabel}>Payload Mass (kg)</label>
              <input
                type="number"
                className={`${input} mt-1`}
                value={payloadMassKg}
                onChange={(e) => setPayloadMassKg(parseFloat(e.target.value) || 0)}
              />
            </div>
          </div>

          {/* Trajectory source tier picker */}
          <div>
            <label className={subtleLabel}>Trajectory Source</label>
            <div className="flex gap-2 mt-1">
              <button type="button" className={tierTabClass("provided")} onClick={() => setSourceTier("provided")}>
                Provided Trajectory (V1)
              </button>
              {ENABLE_LEGACY_TRAJECTORY_TIERS && (
                <>
                  <button type="button" className={tierTabClass("reference")} onClick={() => setSourceTier("reference")}>
                    Reference Vehicle
                  </button>
                  <button type="button" className={tierTabClass("custom")} onClick={() => setSourceTier("custom")}>
                    Custom Vehicle
                  </button>
                </>
              )}
            </div>
            <p className={`${mutedText} mt-1.5`}>
              {!ENABLE_LEGACY_TRAJECTORY_TIERS && "Provided Trajectory is the V1 workflow. Reference and Custom Vehicle remain available behind VITE_ENABLE_LEGACY_TRAJECTORY_TIERS=true."}
              {sourceTier === "reference" && "A vehicle we've hand-verified reaches real orbit reliably shows as Validated; others fall back to honest, approximate physics."}
              {sourceTier === "custom" && "Describe your own vehicle's stages. Simulated with general-purpose, approximate guidance — no per-vehicle tuning available."}
              {sourceTier === "provided" && " Paste TEME state vectors you already have. No vehicle simulation or frame conversion is applied; screening timestamps vary by candidate launch time."}
            </p>
          </div>

          {sourceTier === "reference" && (
            <div>
              <label className={subtleLabel}>Vehicle</label>
              <select className={`${select} mt-1`} value={vehicleClass} onChange={(e) => setVehicleClass(e.target.value)}>
                {VEHICLES.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} — {v.validated ? "Validated" : "Approximate"}
                  </option>
                ))}
              </select>
            </div>
          )}

          {sourceTier === "custom" && (
            <div className="space-y-3 border border-white/10 rounded-md p-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={subtleLabel}>Vehicle Name</label>
                  <input className={`${input} mt-1`} value={customVehicleName} onChange={(e) => setCustomVehicleName(e.target.value)} />
                </div>
                <div>
                  <label className={subtleLabel}>Cross-section Area (m²)</label>
                  <input
                    type="number"
                    step="0.1"
                    className={`${input} mt-1`}
                    value={customCdArea}
                    onChange={(e) => setCustomCdArea(parseFloat(e.target.value) || 1)}
                  />
                </div>
              </div>

              {customStages.map((stage, i) => (
                <div key={i} className="border border-white/10 rounded-md p-3">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-xs font-semibold text-white uppercase tracking-wide">Stage {i + 1}</span>
                    {customStages.length > 1 && (
                      <button type="button" onClick={() => removeCustomStage(i)} className="text-xs text-gray-500 hover:text-red-400">
                        Remove
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className={subtleLabel}>Thrust (N)</label>
                      <input
                        type="number"
                        className={`${input} mt-1`}
                        value={stage.thrust_n}
                        onChange={(e) => updateCustomStage(i, { thrust_n: parseFloat(e.target.value) || 0 })}
                      />
                    </div>
                    <div>
                      <label className={subtleLabel}>Max G</label>
                      <input
                        type="number"
                        step="0.1"
                        className={`${input} mt-1`}
                        value={stage.max_g}
                        onChange={(e) => updateCustomStage(i, { max_g: parseFloat(e.target.value) || 1 })}
                      />
                    </div>
                    <div>
                      <label className={subtleLabel}>Wet Mass (kg)</label>
                      <input
                        type="number"
                        className={`${input} mt-1`}
                        value={stage.m_wet_kg}
                        onChange={(e) => updateCustomStage(i, { m_wet_kg: parseFloat(e.target.value) || 0 })}
                      />
                    </div>
                    <div>
                      <label className={subtleLabel}>Dry Mass (kg)</label>
                      <input
                        type="number"
                        className={`${input} mt-1`}
                        value={stage.m_dry_kg}
                        onChange={(e) => updateCustomStage(i, { m_dry_kg: parseFloat(e.target.value) || 0 })}
                      />
                    </div>
                    <div className="col-span-2">
                      <label className={subtleLabel}>Burn Time (s)</label>
                      <input
                        type="number"
                        className={`${input} mt-1`}
                        value={stage.burn_time_s}
                        onChange={(e) => updateCustomStage(i, { burn_time_s: parseFloat(e.target.value) || 1 })}
                      />
                    </div>
                  </div>
                </div>
              ))}

              <button type="button" onClick={addCustomStage} disabled={customStages.length >= 6} className={`${buttonSecondary} w-full`}>
                + Add Stage
              </button>
            </div>
          )}

          {sourceTier === "provided" && (
            <div className="space-y-3 border border-white/10 rounded-md p-3">
              <div>
                <label className={subtleLabel}>Vehicle / Source Name</label>
                <input className={`${input} mt-1`} value={providedVehicleName} onChange={(e) => setProvidedVehicleName(e.target.value)} />
              </div>
              <div>
                <label className={subtleLabel}>Trajectory (JSON)</label>
                <textarea
                  className={`${input} mt-1 font-mono text-xs`}
                  rows={8}
                  value={providedTrajectoryText}
                  onChange={(e) => setProvidedTrajectoryText(e.target.value)}
                  spellCheck={false}
                />
                <p className={`${mutedText} mt-1`}>
                  Required: TEME frame, UTC reference epoch, seconds_since_reference_epoch, km / km/s, and strictly increasing points starting at t_sec 0. Samples may be no more than 15 seconds apart. The legacy vector names do not imply ECI.
                </p>
              </div>
            </div>
          )}

          {sourceTier !== "provided" && <div className="grid grid-cols-3 gap-3">
            <div className="col-span-3">
              <label className={subtleLabel}>Launch Site</label>
              <select className={`${select} mt-1`} value={selectedSiteId} onChange={(e) => handleSiteSelect(e.target.value)}>
                {launchSites.map((s) => (
                  <option key={s.site_id} value={s.site_id}>
                    {s.name} ({s.country})
                  </option>
                ))}
                <option value="custom">Custom (enter manually)</option>
              </select>
            </div>
            <div>
              <label className={subtleLabel}>Site Name</label>
              <input
                className={`${input} mt-1`}
                value={siteName}
                onChange={(e) => setSiteName(e.target.value)}
                disabled={selectedSiteId !== "custom"}
              />
            </div>
            <div>
              <label className={subtleLabel}>Latitude</label>
              <input
                type="number"
                step="0.0001"
                className={`${input} mt-1`}
                value={siteLat}
                onChange={(e) => setSiteLat(parseFloat(e.target.value) || 0)}
                disabled={selectedSiteId !== "custom"}
              />
            </div>
            <div>
              <label className={subtleLabel}>Longitude</label>
              <input
                type="number"
                step="0.0001"
                className={`${input} mt-1`}
                value={siteLon}
                onChange={(e) => setSiteLon(parseFloat(e.target.value) || 0)}
                disabled={selectedSiteId !== "custom"}
              />
            </div>
          </div>}
          {sourceTier === "provided" && (
            <p className={mutedText}>
              Launch-site and target-orbit fields are retained only as Machine metadata for this V1 path; they do not alter the supplied state vectors.
            </p>
          )}

          {sourceTier !== "provided" && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className={subtleLabel}>Target Altitude (km)</label>
                <input
                  type="number"
                  className={`${input} mt-1`}
                  value={targetAltitudeKm}
                  onChange={(e) => setTargetAltitudeKm(parseFloat(e.target.value) || 0)}
                />
              </div>
              <div>
                <label className={subtleLabel}>Target Inclination (°)</label>
                <input
                  type="number"
                  step="0.1"
                  className={`${input} mt-1`}
                  value={targetInclinationDeg}
                  onChange={(e) => setTargetInclinationDeg(parseFloat(e.target.value) || 0)}
                />
              </div>
            </div>
          )}

          <div>
            <label className={subtleLabel}>Base Liftoff (UTC)</label>
            <input
              type="datetime-local"
              className={`${input} mt-1`}
              value={launchTime}
              onChange={(e) => setLaunchTime(e.target.value)}
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={subtleLabel}>Window Duration (hours)</label>
              <input
                type="number"
                step="0.5"
                className={`${input} mt-1`}
                value={windowHours}
                onChange={(e) => setWindowHours(parseFloat(e.target.value) || 1)}
              />
            </div>
            {sourceTier !== "provided" && <div>
              <label className={subtleLabel}>Candidates (8–32)</label>
              <input
                type="number"
                min={8}
                max={32}
                className={`${input} mt-1`}
                value={numCandidates}
                onChange={(e) => setNumCandidates(Math.max(8, Math.min(32, parseInt(e.target.value) || 8)))}
              />
            </div>}
            {sourceTier === "provided" && (
              <div className="flex items-end text-xs text-gray-500 pb-2">
                V1 screens only the candidate matching reference_epoch_utc. Other window times are labelled CANNOT_SCREEN until a launch-time-parameterized trajectory model is supplied.
              </div>
            )}
          </div>

          {error && <div className="text-xs text-red-400">{error}</div>}

          <div className="flex gap-2 pt-2">
            <button type="button" onClick={onClose} className={`${buttonGhost} flex-1 py-2.5`}>
              Cancel
            </button>
            <button type="submit" disabled={submitting} className={`${buttonPrimary} flex-1`}>
              {submitting ? "Creating…" : "Create Machine"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
