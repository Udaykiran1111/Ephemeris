const fs = require('fs');
const R_EARTH = 6371.0;
const MU = 398600.4418;
const G0_KMS2 = 0.00980665;

const STAGES_PSLV = [
  { m_wet_kg: 194100, m_dry_kg: 30200, thrust_n: 4800000, burn_time_s: 111.0, max_g: 4.5 },
  { m_wet_kg: 47301,  m_dry_kg: 5300,  thrust_n: 800000,  burn_time_s: 132.0, max_g: 4.0 },
  { m_wet_kg: 28517,  m_dry_kg: 1100,  thrust_n: 240000,  burn_time_s: 83.0,  max_g: 3.5 },
  { m_wet_kg: 13985,  m_dry_kg: 1000,  thrust_n: 65000,   burn_time_s: 380.0, max_g: 2.5 },
];

function latLonToEci(latDeg, lonDeg, altKm) {
  const lat = latDeg * Math.PI / 180;
  const lon = lonDeg * Math.PI / 180;
  const r = R_EARTH + altKm;
  const x = r * Math.cos(lat) * Math.cos(lon);
  const y = r * Math.cos(lat) * Math.sin(lon);
  const z = r * Math.sin(lat);
  const omegaE = 7.2921159e-5;
  const vx = -omegaE * y;
  const vy = omegaE * x;
  const vz = 0;
  return [[x, y, z], [vx, vy, vz]];
}

function computeLocalFrame(pos, azimuthRad) {
  const r = Math.hypot(...pos);
  const up = [pos[0]/r, pos[1]/r, pos[2]/r];
  const northRaw = [-up[2]*up[0], -up[2]*up[1], 1 - up[2]*up[2]];
  const nNorm = Math.hypot(...northRaw);
  const north = northRaw.map(v => v / (nNorm || 1));
  const east = [
    north[1]*up[2] - north[2]*up[1],
    north[2]*up[0] - north[0]*up[2],
    north[0]*up[1] - north[1]*up[0]
  ];
  const horiz = east.map((e, i) => Math.sin(azimuthRad)*e + Math.cos(azimuthRad)*north[i]);
  return { up, horiz };
}

function stateDerivatives(t, state, targetAltKm, isCoasting) {
  const pos = state.slice(0, 3);
  const vel = state.slice(3, 6);
  const mass = state[6];
  const r = Math.hypot(...pos);
  const v = Math.hypot(...vel);
  const altKm = Math.max(r - R_EARTH, 0);
  const vCirc = Math.sqrt(MU / Math.max(r, 1));
  const vR = (pos[0]*vel[0] + pos[1]*vel[1] + pos[2]*vel[2]) / Math.max(r, 1);

  // Gravity
  const aG = pos.map(x => -MU * x / (r**3));

  // Drag
  let aD = [0, 0, 0];
  if (altKm <= 100 && v > 1e-3) {
    const rho = 1.225 * Math.exp(-altKm / 8.5);
    const dragMag = 0.5 * rho * (v*v) * (10 * 1e-6) / Math.max(mass, 1);
    aD = vel.map(x => -dragMag * (x / v));
  }

  let stageIdx = 0;
  if (t < 111) stageIdx = 0;
  else if (t < 243) stageIdx = 1;
  else if (t < 326) stageIdx = 2;
  else stageIdx = 3;

  const stage = STAGES_PSLV[stageIdx];
  const remainingWet = STAGES_PSLV.slice(stageIdx + 1).reduce((acc, s) => acc + s.m_wet_kg, 0);
  const propRem = mass - (remainingWet + stage.m_dry_kg);

  let aT = [0, 0, 0];
  let dmdt = 0;

  if (!isCoasting && propRem > 0.1) {
    const rawThrust = (stage.thrust_n / 1000) / Math.max(mass, 1);
    const maxThrust = stage.max_g * G0_KMS2;
    let thrustMag = Math.min(rawThrust, maxThrust);
    const mdot = (stage.m_wet_kg - stage.m_dry_kg) / stage.burn_time_s;
    dmdt = -mdot;

    const { up, horiz } = computeLocalFrame(pos, 97.4 * Math.PI / 180);

    let elevAngleDeg = 0;
    if (stageIdx === 0) {
      if (t < 15) elevAngleDeg = 90;
      else if (t < 25) elevAngleDeg = 90 - 10 * ((t - 15) / 10);
      else {
        const prog = (t - 25) / (111 - 25);
        elevAngleDeg = 80 - 18 * Math.pow(prog, 0.5); // 80 -> 62 deg
      }
    } else if (stageIdx === 1) {
      const prog = (t - 111) / 132;
      elevAngleDeg = 62 - 20 * prog; // 62 -> 42 deg
    } else if (stageIdx === 2) {
      const prog = (t - 243) / 83;
      elevAngleDeg = 42 - 17 * prog; // 42 -> 25 deg
    } else {
      // Stage 4 PS4 upper stage guidance near apogee: Hold v_R = 0 while accelerating horizontally
      const altErrorKm = targetAltKm - altKm;
      const targetRCirc = R_EARTH + targetAltKm;
      const targetVCirc = Math.sqrt(MU / targetRCirc);

      const desiredVR = 0.02 * altErrorKm;
      const vRError = desiredVR - vR;
      
      const gainD = 35.0;
      let elevRad = Math.atan2(vRError * gainD, Math.max(v, 1.0));
      elevAngleDeg = Math.max(-25, Math.min(45, elevRad * 180 / Math.PI));

      if (altKm >= targetAltKm - 20 && v >= targetVCirc) {
        thrustMag = 0;
        dmdt = 0;
      }
    }

    const pitchFromUp = (90 - elevAngleDeg) * Math.PI / 180;
    const thrustDir = up.map((u, i) => Math.cos(pitchFromUp) * u + Math.sin(pitchFromUp) * horiz[i]);
    const tNorm = Math.hypot(...thrustDir);
    aT = thrustDir.map(u => thrustMag * (u / tNorm));
  }

  const aTotal = aG.map((g, i) => g + aD[i] + aT[i]);
  return [...vel, ...aTotal, dmdt];
}

function runSim(targetAltKm) {
  const [[x, y, z], [vx, vy, vz]] = latLonToEci(13.720, 80.230, 0);
  const totalMass = STAGES_PSLV.reduce((acc, s) => acc + s.m_wet_kg, 0) + 150;
  let state = [x, y, z, vx, vy, vz, totalMass];
  let t = 0;
  const dt = 1.0;

  const points = [];
  let currentStageIdx = 0;
  const stageStarts = [0, 111, 243, 326];
  const stagesSeparated = [false, false, false, false];

  let s4Ignited = false;

  while (t <= 1400) {
    if (currentStageIdx < STAGES_PSLV.length - 1) {
      const nextStart = stageStarts[currentStageIdx + 1];
      const remainingWet = STAGES_PSLV.slice(currentStageIdx + 1).reduce((acc, s) => acc + s.m_wet_kg, 0);
      const currDry = STAGES_PSLV[currentStageIdx].m_dry_kg;
      const propLeft = state[6] - (remainingWet + currDry);
      if ((propLeft <= 1.0 || t >= nextStart) && !stagesSeparated[currentStageIdx]) {
        state[6] -= currDry;
        stagesSeparated[currentStageIdx] = true;
        currentStageIdx++;
      }
    }

    const pos = state.slice(0, 3);
    const vel = state.slice(3, 6);
    const r = Math.hypot(...pos);
    const v = Math.hypot(...vel);
    const altKm = Math.max(r - R_EARTH, 0);
    const vR = (pos[0]*vel[0] + pos[1]*vel[1] + pos[2]*vel[2]) / Math.max(r, 1);

    if (currentStageIdx === 3 && !s4Ignited) {
      if (vR <= 0.05 && altKm >= targetAltKm - 120.0) {
        s4Ignited = true;
      }
    }

    const isCoasting = (currentStageIdx === 3 && !s4Ignited);

    points.push({ t, altKm, v, vR, mass: state[6], stage: currentStageIdx + 1, coasting: isCoasting });

    const targetRCirc = R_EARTH + targetAltKm;
    const targetVCirc = Math.sqrt(MU / targetRCirc);

    const secoTargetMatch = (s4Ignited) && (v >= targetVCirc && altKm >= targetAltKm - 30.0 && Math.abs(vR) < 0.15);
    const propExhausted = (s4Ignited) && (state[6] <= 1000 + 150 + 0.5);

    if (secoTargetMatch || propExhausted) break;

    // RK4
    const k1 = stateDerivatives(t, state, targetAltKm, isCoasting);
    const s2 = state.map((v, i) => v + 0.5 * dt * k1[i]);
    const k2 = stateDerivatives(t + 0.5 * dt, s2, targetAltKm, isCoasting);
    const s3 = state.map((v, i) => v + 0.5 * dt * k2[i]);
    const k3 = stateDerivatives(t + 0.5 * dt, s3, targetAltKm, isCoasting);
    const s4 = state.map((v, i) => v + dt * k3[i]);
    const k4 = stateDerivatives(t + dt, s4, targetAltKm, isCoasting);

    state = state.map((v, i) => v + (dt / 6) * (k1[i] + 2*k2[i] + 2*k3[i] + k4[i]));
    t += dt;
  }

  // Calculate perigee and apogee
  const pos = state.slice(0, 3);
  const vel = state.slice(3, 6);
  const r = Math.hypot(...pos);
  const v = Math.hypot(...vel);
  const hVec = [
    pos[1]*vel[2] - pos[2]*vel[1],
    pos[2]*vel[0] - pos[0]*vel[2],
    pos[0]*vel[1] - pos[1]*vel[0]
  ];
  const h = Math.hypot(...hVec);
  const energy = 0.5 * v * v - MU / r;
  const sma = -MU / (2 * energy);
  const ecc = Math.sqrt(Math.max(0, 1 + (2 * energy * h * h) / (MU * MU)));
  const perigeeKm = sma * (1 - ecc) - R_EARTH;
  const apogeeKm = sma * (1 + ecc) - R_EARTH;

  return { points, perigeeKm, apogeeKm, ecc, finalAlt: points[points.length-1].altKm, duration: points[points.length-1].t };
}

const res = runSim(600);
let out = "=== PSLV SSO TARGETED LOFTED ASCENT (Target 600km) ===\n";
out += `Duration: ${res.duration}s | Final Alt: ${res.finalAlt.toFixed(2)}km | Perigee: ${res.perigeeKm.toFixed(2)}km | Apogee: ${res.apogeeKm.toFixed(2)}km | Ecc: ${res.ecc.toFixed(4)}\n\n`;
out += "Altitude vs Time Telemetry Profile:\n";
out += "Time(s) | Alt (km) | Vel (km/s) | Radial Vel (km/s) | Phase\n";
out += "-".repeat(65) + "\n";
res.points.forEach((p, i) => {
  if (i % 20 === 0 || i === res.points.length - 1) {
    const phase = p.coasting ? "COAST" : `BURN S${p.stage}`;
    out += `${p.t.toString().padStart(6)} | ${p.altKm.toFixed(2).padStart(8)} | ${p.v.toFixed(3).padStart(10)} | ${p.vR.toFixed(3).padStart(17)} | ${phase}\n`;
  }
});

fs.writeFileSync('sim_result.txt', out);
console.log('Wrote updated sim_result.txt successfully');
