import { useEffect, useState, useRef } from "react";
import * as THREE from "three";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
const EARTH_TEXTURE_URL = "https://cdn.jsdelivr.net/gh/mrdoob/three.js@r150/examples/textures/planets/earth_atmos_2048.jpg";

// High-quality, lightweight SVG GeoJSON coordinate boundaries (Natural Earth 110m representation)
const LAND_BOUNDARIES = [
  // North America
  [[-168, 65], [-150, 70], [-120, 70], [-100, 75], [-80, 75], [-60, 60], [-50, 50], [-60, 45], [-80, 25], [-90, 15], [-99, 8], [-100, 15], [-110, 22], [-115, 33], [-125, 48], [-140, 60], [-168, 65]],
  // Greenland
  [[-60, 83], [-50, 80], [-30, 75], [-40, 60], [-50, 60], [-60, 70], [-70, 76], [-60, 83]],
  // South America
  [[-80, 12], [-70, 10], [-50, -5], [-35, -5], [-40, -20], [-60, -45], [-70, -55], [-75, -50], [-73, -40], [-80, -20], [-80, 12]],
  // Africa
  [[-17, 32], [10, 35], [25, 32], [32, 30], [35, 10], [51, 11], [40, -20], [30, -34], [18, -34], [10, -10], [0, 5], [-17, 15], [-17, 32]],
  // Madagascar
  [[49, -12], [50, -25], [44, -25], [43, -15], [49, -12]],
  // Eurasia
  [[-10, 55], [0, 60], [10, 60], [30, 70], [60, 75], [100, 77], [140, 75], [170, 67], [180, 65], [170, 45], [140, 35], [120, 15], [108, 1], [96, 15], [80, 10], [70, 25], [50, 25], [48, 12], [30, 30], [25, 36], [15, 38], [5, 36], [0, 45], [-10, 55]],
  // Great Britain & Ireland
  [[-8, 55], [-2, 58], [2, 50], [-6, 50], [-8, 55]],
  // Japan
  [[130, 32], [140, 38], [145, 45], [142, 45], [135, 35], [130, 32]],
  // Australia
  [[113, -22], [130, -12], [145, -15], [153, -28], [140, -38], [115, -35], [113, -22]],
  // Tasmania
  [[145, -42], [148, -42], [148, -43], [145, -43], [145, -42]],
  // Iceland
  [[-24, 65], [-18, 66], [-14, 65], [-22, 63], [-24, 65]],
  // New Zealand North
  [[174, -35], [178, -38], [175, -41], [174, -35]],
  // New Zealand South
  [[168, -45], [173, -41], [170, -47], [168, -45]],
  // Antarctica
  [[-180, -75], [180, -75], [180, -85], [-180, -85], [-180, -75]]
];

interface Waypoint {
  lat: number;
  lon: number;
  time_offset_min: number;
}

/**
 * Densify a ground-track polyline by spherical-interpolating consecutive
 * points. With only ~61 backend samples per orbit, raw line segments can
 * show visible chords; subdividing makes the red path hug the sphere
 * smoothly in 3D and stay continuous on the flat map.
 */
function densifyTrack(pts: Waypoint[], subdivisions: number): Waypoint[] {
  if (pts.length < 2 || subdivisions < 1) return pts;
  const out: Waypoint[] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i];
    const b = pts[i + 1];
    let dLon = b.lon - a.lon;
    if (dLon > 180) dLon -= 360;
    if (dLon < -180) dLon += 360;
    for (let k = 0; k < subdivisions; k++) {
      const t = k / subdivisions;
      out.push({
        lat: a.lat + (b.lat - a.lat) * t,
        lon: a.lon + dLon * t,
        time_offset_min: a.time_offset_min,
      });
    }
  }
  out.push(pts[pts.length - 1]);
  return out;
}

export default function IssOrbitWidget() {
  const [data, setData] = useState<{
    name: string;
    norad_id: number;
    altitude_km: number;
    period_min: number;
    ground_track: Waypoint[];
  } | null>(null);

  const [currentPos, setCurrentPos] = useState<{ lat: number; lon: number } | null>(null);
  const [fetchTime, setFetchTime] = useState<number>(0);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<"map" | "globe">("globe");
  const currentPosRef = useRef<{ lat: number; lon: number } | null>(null);

  const mountRef = useRef<HTMLDivElement>(null);
  const touchStartX = useRef(0);

  const loadIssData = () => {
    fetch(`${API_BASE}/entities/norad/25544/orbit_details`)
      .then((res) => {
        if (!res.ok) throw new Error("ISS TLE Unavailable");
        return res.json();
      })
      .then((details) => {
        setData({
          name: details.name,
          norad_id: details.norad_id,
          altitude_km: details.dynamic_state?.altitude_km || 420.0,
          period_min: details.period_min || 92.8,
          ground_track: details.ground_track || [],
        });
        setFetchTime(Date.now());
        setLoading(false);
      })
      .catch((err) => {
        console.error("Local Flight trajectory error: ", err);
      });
  };

  useEffect(() => {
    loadIssData();
    const interval = setInterval(loadIssData, 20000);
    return () => clearInterval(interval);
  }, []);

  // Continuous SGP4 track interpolator
  useEffect(() => {
    if (!data || data.ground_track.length === 0) return;

    const updateTimer = () => {
      const elapsedMin = (Date.now() - fetchTime) / 60000;
      const track = data.ground_track;

      let p1 = track[0];
      let p2 = track[track.length - 1];

      for (let i = 0; i < track.length - 1; i++) {
        if (track[i].time_offset_min <= elapsedMin && track[i + 1].time_offset_min >= elapsedMin) {
          p1 = track[i];
          p2 = track[i + 1];
          break;
        }
      }

      const denom = p2.time_offset_min - p1.time_offset_min;
      const t = denom !== 0 ? (elapsedMin - p1.time_offset_min) / denom : 0;

      let diff = p2.lon - p1.lon;
      if (diff > 180) diff -= 360;
      if (diff < -180) diff += 360;
      let lon = p1.lon + t * diff;
      if (lon > 180) lon -= 360;
      if (lon < -180) lon += 360;

      const lat = p1.lat + t * (p2.lat - p1.lat);
      setCurrentPos({ lat, lon });
    };

    updateTimer();
    const subsec = setInterval(updateTimer, 1000);
    return () => clearInterval(subsec);
  }, [data, fetchTime]);

  useEffect(() => { currentPosRef.current = currentPos; }, [currentPos]);

  // Touch Swipe Handlers for carousel navigation
  const handleTouchStart = (e: React.TouchEvent) => {
    touchStartX.current = e.touches[0].clientX;
  };

  const handleHorizontalWheel = (e: React.WheelEvent) => {
    if (Math.abs(e.deltaX) < 25 || Math.abs(e.deltaX) < Math.abs(e.deltaY)) return;
    setActiveTab(e.deltaX > 0 ? "globe" : "map");
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    const diffX = e.changedTouches[0].clientX - touchStartX.current;
    if (Math.abs(diffX) > 50) {
      if (diffX > 0) {
        setActiveTab("map");
      } else {
        setActiveTab("globe");
      }
    }
  };

  // 3D Globe Render Lifecycles
  useEffect(() => {
    if (activeTab !== "globe" || !mountRef.current || !data) return;

    const container = mountRef.current;
    const width = container.clientWidth || 360;
    const height = container.clientHeight || 170;

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x020205, 0.15);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    camera.position.set(0, 0, 4.25);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(renderer.domElement);

    const earthGroup = new THREE.Group();
    scene.add(earthGroup);

    const earthRadius = 1.22;
    const earthGeom = new THREE.SphereGeometry(earthRadius, 32, 32);

    // Procedural tactical landmass canvas (brighter continents, lighter ocean bed)
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 256;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#0a1420";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
    ctx.lineWidth = 0.5;
    for (let x = 0; x < canvas.width; x += 16) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, canvas.height); ctx.stroke();
    }
    for (let y = 0; y < canvas.height; y += 16) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(canvas.width, y); ctx.stroke();
    }

    ctx.fillStyle = "#3a4a5a";
    ctx.strokeStyle = "#95a5b3";
    ctx.lineWidth = 1.2;

    for (const c of LAND_BOUNDARIES) {
      ctx.beginPath();
      c.forEach(([lon, lat], i) => {
        const x = ((lon + 180) / 360) * canvas.width;
        const y = ((90 - lat) / 180) * canvas.height;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    const canvasTexture = new THREE.CanvasTexture(canvas);
    const earthMat = new THREE.MeshLambertMaterial({ map: canvasTexture, color: 0x9db4c5 });
    const earthMesh = new THREE.Mesh(earthGeom, earthMat);
    earthGroup.add(earthMesh);
    new THREE.TextureLoader().load(EARTH_TEXTURE_URL, (texture) => {
      texture.colorSpace = THREE.SRGBColorSpace;
      earthMat.map = texture;
      earthMat.color.setHex(0xfffffa);
      earthMat.needsUpdate = true;
    });

    const gridGeometry = new THREE.SphereGeometry(earthRadius * 1.002, 24, 12);
    const gridMaterial = new THREE.MeshBasicMaterial({
      color: 0x6b7280,
      wireframe: true,
      transparent: true,
      opacity: 0.08
    });
    const gridMesh = new THREE.Mesh(gridGeometry, gridMaterial);
    earthGroup.add(gridMesh);

    // Densify the ground track so the red path wraps the sphere smoothly
    // (no straight segments chording through the Earth).
    const smoothTrack = densifyTrack(data.ground_track, 8);
    const trackPoints: THREE.Vector3[] = [];
    smoothTrack.forEach((pt) => {
      const phi = (pt.lat * Math.PI) / 180;
      const theta = ((pt.lon - 180) * Math.PI) / 180;
      const x = -earthRadius * 1.01 * Math.cos(phi) * Math.sin(theta);
      const y = earthRadius * 1.01 * Math.sin(phi);
      const z = earthRadius * 1.01 * Math.cos(phi) * Math.cos(theta);
      trackPoints.push(new THREE.Vector3(x, y, z));
    });

    if (trackPoints.length > 1) {
      const trackGeom = new THREE.BufferGeometry().setFromPoints(trackPoints);
      const trackMat = new THREE.LineBasicMaterial({
        color: 0xef4444,
        transparent: true,
        opacity: 0.85
      });
      const trackLoop = new THREE.Line(trackGeom, trackMat);
      earthGroup.add(trackLoop);
    }

    const markerGeom = new THREE.SphereGeometry(0.045, 8, 8);
    const markerMat = new THREE.MeshBasicMaterial({ color: 0xa855f7 });
    const markerMesh = new THREE.Mesh(markerGeom, markerMat);

    const ringGeom = new THREE.RingGeometry(0.07, 0.10, 16);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xa855f7,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.8
    });
    const ringMesh = new THREE.Mesh(ringGeom, ringMat);
    markerMesh.add(ringMesh);
    earthGroup.add(markerMesh);

    scene.add(new THREE.AmbientLight(0xffffff, 2.2));
    const dirLight = new THREE.DirectionalLight(0xffffff, 2.4);
    dirLight.position.set(5, 3, 5);
    scene.add(dirLight);
    const fillLight = new THREE.DirectionalLight(0xffffff, 1.4);
    fillLight.position.set(-5, -3, -5);
    scene.add(fillLight);

    let isDragging = false;
    let prevX = 0;
    let prevY = 0;
    let lastInteractionAt = 0;

    // Wide 3/4 view: the full globe, the ISS dot and the complete red orbit
    // path are all visible at once. The earthGroup yaws smoothly below the
    // camera to keep the ISS on the facing side, so the globe rotates and the
    // ISS moves around it simultaneously.
    camera.position.set(0, 1.5, 4.25);
    camera.lookAt(0, 0, 0);

    const onMouseDown = (e: MouseEvent) => {
      isDragging = true;
      prevX = e.clientX;
      prevY = e.clientY;
    };

    const onMouseMove = (e: MouseEvent) => {
      if (!isDragging) return;
      const deltaX = e.clientX - prevX;
      const deltaY = e.clientY - prevY;
      earthGroup.rotation.y += deltaX * 0.01;
      earthGroup.rotation.x += deltaY * 0.01;
      lastInteractionAt = Date.now();
      earthGroup.rotation.x = Math.max(-Math.PI / 3, Math.min(Math.PI / 3, earthGroup.rotation.x));
      prevX = e.clientX;
      prevY = e.clientY;
      camera.lookAt(0, 0, 0);
    };

    const onMouseUp = () => { isDragging = false; };

    container.addEventListener("mousedown", onMouseDown);
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);

    let animationId: number;

    const animate = () => {
      animationId = requestAnimationFrame(animate);

      const livePosition = currentPosRef.current;
      if (livePosition) {
        const phi = (livePosition.lat * Math.PI) / 180;
        const theta = ((livePosition.lon - 180) * Math.PI) / 180;
        const issRadius = earthRadius * 1.08;
        const x = -issRadius * Math.cos(phi) * Math.sin(theta);
        const y = issRadius * Math.sin(phi);
        const z = issRadius * Math.cos(phi) * Math.cos(theta);
        markerMesh.position.set(x, y, z);
        ringMesh.lookAt(camera.position);
        const scale = 1.0 + 0.3 * Math.sin(Date.now() * 0.01);
        ringMesh.scale.set(scale, scale, scale);

        if (!isDragging && Date.now() - lastInteractionAt > 2600) {
          // Follow the ISS: yaw the globe so the station stays on the
          // camera-facing side. The red path painted on the Earth rotates
          // beneath the marker, so rotation + motion happen together.
          const desiredYaw = ((livePosition.lon - 180) * Math.PI) / 180;
          let yawDelta = desiredYaw - earthGroup.rotation.y;
          while (yawDelta > Math.PI) yawDelta -= Math.PI * 2;
          while (yawDelta < -Math.PI) yawDelta += Math.PI * 2;
          earthGroup.rotation.y += yawDelta * 0.018;
          earthGroup.rotation.x += (0 - earthGroup.rotation.x) * 0.018;
        }
      }

      renderer.render(scene, camera);
    };

    animate();

    const onResize = () => {
      const w = container.clientWidth;
      const h = container.clientHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", onResize);

    return () => {
      cancelAnimationFrame(animationId);
      window.removeEventListener("resize", onResize);
      container.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
      if (container.contains(renderer.domElement)) {
        container.removeChild(renderer.domElement);
      }
      renderer.dispose();
      canvasTexture.dispose();
      earthGeom.dispose();
      earthMat.dispose();
      gridGeometry.dispose();
      gridMaterial.dispose();
      markerGeom.dispose();
      markerMat.dispose();
      ringGeom.dispose();
      ringMat.dispose();
    };
  }, [activeTab, data]);

  if (loading || !data) {
    return (
      <div className="border border-white/10 bg-black/60 rounded-sm p-4 font-mono text-[10px] text-gray-500 text-center select-none">
        <div className="animate-pulse">SYNCHRONIZING ISS LATEST ORBIT PATH...</div>
      </div>
    );
  }

  const getXY = (lat: number, lon: number) => {
    const x = lon + 180;
    const y = 90 - lat;
    return { x, y };
  };

  const elapsedMin = (Date.now() - fetchTime) / 60000;
  const track = data.ground_track;
  const trailPoints: Waypoint[] = [];
  const predictPoints: Waypoint[] = [];

  track.forEach((pt) => {
    if (pt.time_offset_min < elapsedMin) {
      trailPoints.push(pt);
    } else {
      predictPoints.push(pt);
    }
  });

  if (currentPos) {
    const currentPt = { lat: currentPos.lat, lon: currentPos.lon, time_offset_min: elapsedMin };
    trailPoints.push(currentPt);
    predictPoints.unshift(currentPt);
  }

  const buildPathString = (pts: Waypoint[]) => {
    if (pts.length < 2) return "";
    let str = "";
    for (let i = 0; i < pts.length; i++) {
      const coord = getXY(pts[i].lat, pts[i].lon);
      if (i > 0) {
        const prevCoord = getXY(pts[i - 1].lat, pts[i - 1].lon);
        if (Math.abs(prevCoord.x - coord.x) > 150) {
          str += ` M ${coord.x} ${coord.y}`;
          continue;
        }
      }
      str += `${i === 0 ? "M" : "L"} ${coord.x} ${coord.y}`;
    }
    return str;
  };

  // Densify both arcs so the flat-map path renders smooth and continuous;
  // the >150px jump split inside buildPathString already breaks the polyline
  // cleanly at the International Date Line.
  const trailPath = buildPathString(densifyTrack(trailPoints, 4));
  const predictPath = buildPathString(densifyTrack(predictPoints, 4));
  const currentCoord = currentPos ? getXY(currentPos.lat, currentPos.lon) : null;

  return (
    <div
      className="border border-white/10 bg-black/60 rounded-sm overflow-hidden mb-4 font-mono select-none shrink-0 relative"
      style={{ height: "240px" }}
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
    >
      {/* Title bar with toggle tabs */}
      <div
        className="bg-[#121721] px-3 py-1.5 border-b border-white/5 text-[9px] uppercase tracking-wider text-white font-bold flex justify-between items-center z-20 relative"
        style={{ height: "30px", boxSizing: "border-box" }}
      >
        <span>ISS Flight Tracker</span>
        <div className="flex items-center gap-2">
          <div className="flex border border-white/10 rounded overflow-hidden mr-1">
            <button
              onClick={() => setActiveTab("map")}
              className={`px-1.5 py-0.5 text-[7.5px] uppercase tracking-wider font-bold transition ${
                activeTab === "map" ? "bg-cyan-500/20 text-cyan-400" : "text-gray-500 hover:text-gray-300"
              }`}
            >
              2D
            </button>
            <button
              onClick={() => setActiveTab("globe")}
              className={`px-1.5 py-0.5 text-[7.5px] uppercase tracking-wider font-bold transition border-l border-white/10 ${
                activeTab === "globe" ? "bg-cyan-500/20 text-cyan-400" : "text-gray-500 hover:text-gray-300"
              }`}
            >
              3D
            </button>
          </div>
          <span className="text-[#00ffff] text-[8px] tracking-widest animate-pulse border border-[#00ffff]/20 px-1 py-0.5 rounded">
            ALT: {currentPos ? Math.round(data.altitude_km) : "---"} KM
          </span>
        </div>
      </div>

      {/* Main Content Area */}
      <div className="relative w-full h-[210px]">
        {activeTab === "map" ? (
          <div className="relative w-full h-full bg-black/90">
            <img src="/world.png" alt="" className="absolute inset-0 w-full h-full object-fill opacity-70 brightness-75 contrast-125" />
            <svg viewBox="0 0 360 180" className="absolute inset-0 w-full h-full select-none pointer-events-none" style={{ display: "block" }}>
              {/* Latitude & Longitude grid lines */}
              <line x1="0" y1="90" x2="360" y2="90" stroke="#64748b" strokeWidth="0.35" strokeDasharray="2,2" opacity="0.4" />
              <line x1="180" y1="0" x2="180" y2="180" stroke="#64748b" strokeWidth="0.35" strokeDasharray="2,2" opacity="0.4" />

              <line x1="60" y1="0" x2="60" y2="180" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />
              <line x1="120" y1="0" x2="120" y2="180" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />
              <line x1="240" y1="0" x2="240" y2="180" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />
              <line x1="300" y1="0" x2="300" y2="180" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />

              <line x1="0" y1="45" x2="360" y2="45" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />
              <line x1="0" y1="135" x2="360" y2="135" stroke="#64748b" strokeWidth="0.2" opacity="0.25" />
              {/* Completed Trail Path (tactical red, solid) */}
              {trailPath && <path d={trailPath} fill="none" stroke="#ef4444" strokeWidth="1.6" opacity="0.95" />}

              {/* Future Prediction Path (red, dashed) */}
              {predictPath && (
                <path d={predictPath} fill="none" stroke="#ef4444" strokeWidth="1.6" strokeDasharray="3,3" opacity="0.75" />
              )}

              {/* Blinking Live ISS marker */}
              {currentCoord && (
                <g className="animate-pulse">
                  <circle cx={currentCoord.x} cy={currentCoord.y} r="4" fill="#a855f7" />
                  <circle cx={currentCoord.x} cy={currentCoord.y} r="8" fill="none" stroke="#ef4444" strokeWidth="0.7" opacity="0.8" />
                </g>
              )}
            </svg>
          </div>
        ) : (
          <div ref={mountRef} className="w-full h-full bg-black/90 cursor-grab active:cursor-grabbing" />
        )}

        {/* Carousel indicators */}
        <div className="absolute bottom-1.5 left-1/2 transform -translate-x-1/2 flex items-center gap-1.5 z-10 pointer-events-auto">
          <button
            onClick={() => setActiveTab("map")}
            className={`w-1.5 h-1.5 rounded-full transition-all ${activeTab === "map" ? "bg-cyan-400 w-3" : "bg-white/20"}`}
          />
          <button
            onClick={() => setActiveTab("globe")}
            className={`w-1.5 h-1.5 rounded-full transition-all ${activeTab === "globe" ? "bg-cyan-400 w-3" : "bg-white/20"}`}
          />
        </div>

        {/* HUD coordinates */}
        {currentPos && (
          <div className="absolute bottom-1 bg-black/80 border border-white/5 rounded px-1.5 py-0.5 font-mono text-[7.5px] text-gray-500 select-none left-2 z-10 pointer-events-none">
            LAT: {currentPos.lat.toFixed(2)} | LON: {currentPos.lon.toFixed(2)}
          </div>
        )}
      </div>
    </div>
  );
}
