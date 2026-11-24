import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { fetchBulkPositions, LivePosition } from "../api";
import { gmstRadians, eciToSceneUnits } from "../lib/gmst";
import { VOID_COLOR } from "../lib/constants";

const EARTH_RADIUS_KM = 6378.137;
const KM_PER_SCENE_UNIT = EARTH_RADIUS_KM / 2;
const EARTH_RADIUS_SCENE = 2;
const POSITION_REFRESH_MS = 8000;

// SpaceX / Palantir Terminal Color Scheme (Amber, Magenta, Crimson, Grey, Silver)
function getObjectColor(pos: LivePosition): number {
  if (pos.norad_id === 25544) return 0xff00ff; // ISS: Magenta (High-alert tracking)
  if (pos.name.toLowerCase().includes("starlink")) return 0xd3a123; // Starlink: Amber Gold
  if (pos.object_type === "payload") return 0xdddddd; // Payloads: Platinum Silver
  if (pos.object_type === "rocket_body") return 0x777777; // Rocket Bodies: Charcoal
  if (pos.object_type === "debris") return 0xa61c28; // Debris: Deep Crimson
  return 0x555555; // Unknown: neutral grey
}

const EARTH_TEXTURE_URL =
  "https://cdn.jsdelivr.net/gh/mrdoob/three.js@r150/examples/textures/planets/earth_atmos_2048.jpg";

// Stylized tactical Sci-Fi vector continent coordinates
const STYLIZED_CONTINENTS = [
  // North America
  [[-160, 70], [-100, 75], [-60, 60], [-50, 45], [-80, 25], [-99, 15], [-115, 30], [-125, 48], [-160, 70]],
  // South America
  [[-80, 10], [-40, -5], [-35, -10], [-60, -50], [-73, -53], [-70, -40], [-80, -20], [-80, 10]],
  // Africa
  [[-17, 32], [10, 35], [30, 31], [50, 10], [40, -30], [20, -34], [10, -5], [-17, 5], [-17, 32]],
  // Eurasia
  [[0, 50], [30, 70], [60, 75], [100, 75], [170, 65], [140, 35], [120, 10], [100, 10], [80, 5], [40, 15], [30, 35], [0, 50]],
  // Australia
  [[113, -20], [150, -20], [150, -35], [115, -35], [113, -20]],
  // Antarctica
  [[-180, -75], [180, -75], [180, -85], [-180, -85], [-180, -75]]
];

function buildProceduralEarthTexture(): THREE.Texture {
  const canvas = document.createElement("canvas");
  canvas.width = 1024;
  canvas.height = 512;
  const ctx = canvas.getContext("2d")!;

  // Deep space pure-black ocean base
  ctx.fillStyle = "#030307";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Neon teal grid coordinate matrix lines
  ctx.strokeStyle = "rgba(20, 184, 166, 0.15)";
  ctx.lineWidth = 0.5;
  const gridStep = 32;
  for (let x = 0; x < canvas.width; x += gridStep) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, canvas.height);
    ctx.stroke();
  }
  for (let y = 0; y < canvas.height; y += gridStep) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(canvas.width, y);
    ctx.stroke();
  }

  // Draw outline/glow for stylized shoreline vectors
  ctx.fillStyle = "#0c172e"; // Dark slate blue neon core continents
  ctx.strokeStyle = "#14b8a6"; // Bright neon teal borders
  ctx.lineWidth = 1.5;

  for (const c of STYLIZED_CONTINENTS) {
    ctx.beginPath();
    c.forEach(([lon, lat], i) => {
      // Map spherical degrees to 2D projection
      const x = ((lon + 180) / 360) * canvas.width;
      const y = ((90 - lat) / 180) * canvas.height;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  return texture;
}

interface GlobeProps {
  selectedEntity?: LivePosition | null;
  selectedEntityId?: number | null;
  onSelectEntity?: (pos: LivePosition | null) => void;
  onStatsLoaded?: (stats: { total: number; payloads: number; debris: number; rockets: number }) => void;
  orbitEllipse?: { x: number; y: number; z: number }[];
  positions?: LivePosition[];
  trajectoryPoints?: { t_sec: number; pos_eci: [number, number, number]; alt_km: number }[];
}

export default function Globe({ selectedEntity, selectedEntityId, onSelectEntity, onStatsLoaded, orbitEllipse, positions, trajectoryPoints }: GlobeProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [objectCount, setObjectCount] = useState(0);
  const [loading, setLoading] = useState(true);

  // Keep references to access inside dynamic effects
  const sceneRef = useRef<THREE.Scene | null>(null);
  const instancedMeshRef = useRef<THREE.InstancedMesh | null>(null);
  const instancedPositionsRef = useRef<LivePosition[]>([]);
  const markerDataRef = useRef<Map<number, LivePosition>>(new Map());
  
  // Custom overlays (orbit line, ground track line, ascent trajectory)
  const orbitLineRef = useRef<THREE.LineLoop | null>(null);
  const groundTrackLineRef = useRef<THREE.LineLoop | null>(null);
  const ascentGroupRef = useRef<THREE.Group | null>(null);

  // Camera state triggers
  const setCameraSphericalRef = useRef<((theta: number, phi: number, radius?: number) => void) | null>(null);
  const altitudePointerRef = useRef<HTMLDivElement>(null);

  // Keep refs for callback functions to avoid re-triggering the main useEffect
  const onSelectEntityRef = useRef(onSelectEntity);
  const onStatsLoadedRef = useRef(onStatsLoaded);
  
  useEffect(() => {
    onSelectEntityRef.current = onSelectEntity;
  }, [onSelectEntity]);

  useEffect(() => {
    onStatsLoadedRef.current = onStatsLoaded;
  }, [onStatsLoaded]);

  const rebuildMarkersRef = useRef<((positions: LivePosition[]) => void) | null>(null);

  useEffect(() => {
    if (rebuildMarkersRef.current && positions !== undefined) {
      rebuildMarkersRef.current(positions);
      setLoading(false);
    }
  }, [positions]);

  // Sync statistics back to parent dashboard on stats loading
  const triggerStatsCallback = (positions: LivePosition[]) => {
    if (!onStatsLoadedRef.current) return;
    const total = positions.length;
    let payloads = 0;
    let debris = 0;
    let rockets = 0;
    positions.forEach(p => {
      if (p.object_type === "payload") payloads++;
      else if (p.object_type === "debris") debris++;
      else if (p.object_type === "rocket_body") rockets++;
    });
    onStatsLoadedRef.current({ total, payloads, debris, rockets });
  };

  // Camera target fly-to controller
  useEffect(() => {
    if (!selectedEntityId || !setCameraSphericalRef.current) return;
    const match = instancedPositionsRef.current.find(p => p.entity_id === selectedEntityId);
    if (!match) return;

    // Retrieve scene position coordinates
    const sx = eciToSceneUnits(match.eci_x_km, KM_PER_SCENE_UNIT);
    const sy = eciToSceneUnits(match.eci_z_km, KM_PER_SCENE_UNIT);
    const sz = eciToSceneUnits(match.eci_y_km, KM_PER_SCENE_UNIT);
    const posRadius = Math.sqrt(sx * sx + sy * sy + sz * sz);

    if (posRadius > 0) {
      // Convert to spherical coords
      const phi = Math.acos(sy / posRadius);
      const theta = Math.atan2(sz, sx);
      
      // Move camera slightly outward to look at it
      setCameraSphericalRef.current(theta, phi, 5.0);
    }
  }, [selectedEntityId]);

  // Dynamic Orbit & Ground-track Line Renderer
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;

    // 1. Clear previous drawings
    if (orbitLineRef.current) {
      scene.remove(orbitLineRef.current);
      orbitLineRef.current.geometry.dispose();
      (orbitLineRef.current.material as THREE.Material).dispose();
      orbitLineRef.current = null;
    }
    if (groundTrackLineRef.current) {
      scene.remove(groundTrackLineRef.current);
      groundTrackLineRef.current.geometry.dispose();
      (groundTrackLineRef.current.material as THREE.Material).dispose();
      groundTrackLineRef.current = null;
    }

    if (!orbitEllipse || orbitEllipse.length === 0) return;

    // 2. Draw Orbit Ellipse Line
    const orbitPoints = orbitEllipse.map(p => new THREE.Vector3(
      eciToSceneUnits(p.x, KM_PER_SCENE_UNIT),
      eciToSceneUnits(p.z, KM_PER_SCENE_UNIT), // z-axis mapping
      eciToSceneUnits(p.y, KM_PER_SCENE_UNIT)
    ));
    const orbitGeom = new THREE.BufferGeometry().setFromPoints(orbitPoints);
    const orbitMat = new THREE.LineBasicMaterial({
      color: 0xf59e0b, // Amber yellow
      transparent: true,
      opacity: 0.85,
    });
    const orbitLoop = new THREE.LineLoop(orbitGeom, orbitMat);
    scene.add(orbitLoop);
    orbitLineRef.current = orbitLoop;

    // 3. Draw Projected Ground Track Line (Projected to radius ~1.008 mapped above Earth surface)
    const trackPoints = orbitPoints.map(p => {
      const norm = p.clone().normalize();
      return norm.multiplyScalar(EARTH_RADIUS_SCENE * 1.008);
    });
    const trackGeom = new THREE.BufferGeometry().setFromPoints(trackPoints);
    const trackMat = new THREE.LineBasicMaterial({
      color: 0xef4444, // Tactical Red
      transparent: true,
      opacity: 0.6,
    });
    const trackLoop = new THREE.LineLoop(trackGeom, trackMat);
    scene.add(trackLoop);
    groundTrackLineRef.current = trackLoop;

  }, [orbitEllipse]);

  // Dynamic Ascent Trajectory & Stage Markers Renderer
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;

    if (ascentGroupRef.current) {
      scene.remove(ascentGroupRef.current);
      ascentGroupRef.current.children.forEach(child => {
        if ("geometry" in child && child.geometry) (child as any).geometry.dispose();
        if ("material" in child && child.material) (child as any).material.dispose();
      });
      ascentGroupRef.current = null;
    }

    if (!trajectoryPoints || trajectoryPoints.length === 0) return;

    const group = new THREE.Group();

    // 1. Ascent Arc Line
    const pts = trajectoryPoints.map(p => new THREE.Vector3(
      eciToSceneUnits(p.pos_eci[0], KM_PER_SCENE_UNIT),
      eciToSceneUnits(p.pos_eci[2], KM_PER_SCENE_UNIT),
      eciToSceneUnits(p.pos_eci[1], KM_PER_SCENE_UNIT)
    ));
    const geom = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineBasicMaterial({
      color: 0x38bdf8, // Sky blue glowing trajectory arc
      linewidth: 2,
      transparent: true,
      opacity: 0.95,
    });
    const line = new THREE.Line(geom, mat);
    group.add(line);

    // Helper for stage markers
    const addStageMarker = (pos: THREE.Vector3, colorHex: number, scale: number) => {
      const markerGeom = new THREE.SphereGeometry(scale, 12, 12);
      const markerMat = new THREE.MeshBasicMaterial({ color: colorHex });
      const markerMesh = new THREE.Mesh(markerGeom, markerMat);
      markerMesh.position.copy(pos);
      group.add(markerMesh);
    };

    // 2. Launch Origin (t=0) - Green
    if (pts.length > 0) addStageMarker(pts[0], 0x10b981, 0.04);

    // 3. MECO Marker (approx t=154) - Amber
    const mecoIdx = trajectoryPoints.findIndex(p => p.t_sec >= 150);
    if (mecoIdx !== -1 && mecoIdx < pts.length) {
      addStageMarker(pts[mecoIdx], 0xf59e0b, 0.045);
    }

    // 4. SECO Marker (approx t=494) - Crimson
    const secoIdx = trajectoryPoints.findIndex(p => p.t_sec >= 480);
    if (secoIdx !== -1 && secoIdx < pts.length) {
      addStageMarker(pts[secoIdx], 0xef4444, 0.045);
    }

    // 5. Final Orbital Insertion Point - Bright White Ring
    if (pts.length > 1) {
      const endPt = pts[pts.length - 1];
      addStageMarker(endPt, 0xffffff, 0.05);
    }

    scene.add(group);
    ascentGroupRef.current = group;

    // Move camera to look at launch trajectory origin
    if (pts.length > 0 && setCameraSphericalRef.current) {
      const p0 = pts[0];
      const radius = p0.length();
      if (radius > 0) {
        const phi = Math.acos(p0.y / radius);
        const theta = Math.atan2(p0.z, p0.x);
        setCameraSphericalRef.current(theta, phi, 5.0);
      }
    }
  }, [trajectoryPoints]);

  // Main canvas initialization
  useEffect(() => {
    if (!containerRef.current) return;
    const container = containerRef.current;

    const scene = new THREE.Scene();
    sceneRef.current = scene;
    scene.fog = new THREE.FogExp2(new THREE.Color(VOID_COLOR), 0.05); // space-fog blending far objects into deep space background

    const camera = new THREE.PerspectiveCamera(
      50,
      container.clientWidth / container.clientHeight,
      0.1,
      1000
    );

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setPixelRatio(window.devicePixelRatio);
    container.appendChild(renderer.domElement);

    // Starfield outer orbits
    const starGeometry = new THREE.BufferGeometry();
    const starCount = 3000;
    const starPositions = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      const r = 180 + Math.random() * 155;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      starPositions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      starPositions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      starPositions[i * 3 + 2] = r * Math.cos(phi);
    }
    starGeometry.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
    scene.add(new THREE.Points(starGeometry, new THREE.PointsMaterial({ color: 0x64748b, size: 0.05 })));

    // Earth Sphere
    const earthGeometry = new THREE.SphereGeometry(EARTH_RADIUS_SCENE, 64, 64);
    const fallbackTexture = buildProceduralEarthTexture();
    const earthMaterial = new THREE.MeshLambertMaterial({
      map: fallbackTexture,
    });
    const earthMesh = new THREE.Mesh(earthGeometry, earthMaterial);
    scene.add(earthMesh);

    // Gorgeous holographic wireframe grid overlay
    const gridGeometry = new THREE.SphereGeometry(EARTH_RADIUS_SCENE * 1.002, 36, 18);
    const gridMaterial = new THREE.MeshBasicMaterial({
      color: 0x14b8a6, // teal grid wireframe
      wireframe: true,
      transparent: true,
      opacity: 0.12
    });
    const gridMesh = new THREE.Mesh(gridGeometry, gridMaterial);
    scene.add(gridMesh);

    // Load the original full-color Earth texture, retaining the procedural map as a fallback.
    new THREE.TextureLoader().load(
      EARTH_TEXTURE_URL,
      (tex) => {
        earthMaterial.map = tex;
        earthMaterial.needsUpdate = true;
      },
      undefined,
      () => { /* Procedural texture remains as a no-network fallback. */ }
    );

    // Realistic atmosphere glow (thin teal rim)
    const atmosphereGeometry = new THREE.SphereGeometry(EARTH_RADIUS_SCENE * 1.015, 64, 64);
    const atmosphereMaterial = new THREE.MeshBasicMaterial({
      color: 0x14b8a6, transparent: true, opacity: 0.1, side: THREE.BackSide,
    });
    scene.add(new THREE.Mesh(atmosphereGeometry, atmosphereMaterial));

    // Glowing selected target spark ring
    const selectionRingGeometry = new THREE.RingGeometry(0.06, 0.09, 16);
    const selectionRingMaterial = new THREE.MeshBasicMaterial({
      color: 0xf59e0b, // glowing amber selected ping
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85
    });
    const selectionRing = new THREE.Mesh(selectionRingGeometry, selectionRingMaterial);
    selectionRing.visible = false;
    scene.add(selectionRing);

    // Uniform, bright SSA space intelligence lighting scheme
    scene.add(new THREE.AmbientLight(0xffffff, 1.2)); // bright uniform ambient light so Earth is visible all side
    const sunLight = new THREE.DirectionalLight(0xffffff, 1.6); // strong primary daylight key
    sunLight.position.set(8, 2, 8);
    scene.add(sunLight);
    const backSunLight = new THREE.DirectionalLight(0xffffff, 1.2); // fill light for opposite side to eliminate black shadows
    backSunLight.position.set(-8, -2, -8);
    scene.add(backSunLight);

    // 3D Visual Orbital Shell Overlays (LEO, MEO, GEO boundaries)
    const shellsGroup = new THREE.Group();
    scene.add(shellsGroup);

    const createBoundaryRing = (radius: number, colorHex: number, opacity: number, dashed: boolean) => {
      const points = [];
      const steps = 120;
      for (let i = 0; i <= steps; i++) {
        const theta = (i / steps) * Math.PI * 2;
        points.push(new THREE.Vector3(Math.cos(theta) * radius, 0, Math.sin(theta) * radius));
      }
      const geometry = new THREE.BufferGeometry().setFromPoints(points);
      let material;
      if (dashed) {
        material = new THREE.LineDashedMaterial({
          color: colorHex,
          transparent: true,
          opacity,
          dashSize: 0.15,
          gapSize: 0.10,
          scale: 1
        });
      } else {
        material = new THREE.LineBasicMaterial({
          color: colorHex,
          transparent: true,
          opacity
        });
      }
      const line = new THREE.Line(geometry, material);
      if (dashed) line.computeLineDistances();
      return line;
    };

    shellsGroup.add(createBoundaryRing(2.62, 0x14b8a6, 0.40, false)); // LEO boundary equatorial ring
    shellsGroup.add(createBoundaryRing(8.33, 0xf59e0b, 0.30, true));  // MEO boundary equatorial ring
    shellsGroup.add(createBoundaryRing(13.22, 0xa21caf, 0.30, true)); // GEO boundary equatorial ring

    let instancedMesh: THREE.InstancedMesh | null = null;

    function rebuildMarkers(positions: LivePosition[]) {
      if (instancedMesh) {
        scene.remove(instancedMesh);
        instancedMesh.geometry.dispose();
        (instancedMesh.material as THREE.Material).dispose();
        instancedMesh = null;
      }

      const count = positions.length;
      if (count === 0) {
        instancedMeshRef.current = null;
        instancedPositionsRef.current = [];
        setObjectCount(0);
        triggerStatsCallback([]);
        return;
      }

      const geometry = new THREE.SphereGeometry(0.012, 6, 6);
      const material = new THREE.MeshBasicMaterial({
        transparent: true,
        opacity: 0.95
      });
      
      instancedMesh = new THREE.InstancedMesh(geometry, material, count);
      instancedMeshRef.current = instancedMesh;
      
      const tempMatrix = new THREE.Matrix4();
      const tempColor = new THREE.Color();
      const tempPosition = new THREE.Vector3();
      const tempScale = new THREE.Vector3();
      const tempRotation = new THREE.Quaternion();

      const currentSelectedId = selectedEntityIdRef.current;
      // A catalogue selection can survive even when its current position is
      // unavailable. Do not dim the complete scene in that case.
      const hasSelection = currentSelectedId !== undefined
        && currentSelectedId !== null
        && positions.some((position) => position.entity_id === currentSelectedId);

      positions.forEach((pos, idx) => {
        const sx = eciToSceneUnits(pos.eci_x_km, KM_PER_SCENE_UNIT);
        const sy = eciToSceneUnits(pos.eci_z_km, KM_PER_SCENE_UNIT);
        const sz = eciToSceneUnits(pos.eci_y_km, KM_PER_SCENE_UNIT);
        tempPosition.set(sx, sy, sz);

        const isSelected = pos.entity_id === currentSelectedId;
        
        if (hasSelection) {
          if (isSelected) {
            tempScale.set(2.5, 2.5, 2.5);
          } else {
            tempScale.set(0.6, 0.6, 0.6);
          }
        } else {
          tempScale.set(1.0, 1.0, 1.0);
        }

        tempMatrix.compose(tempPosition, tempRotation, tempScale);
        instancedMesh!.setMatrixAt(idx, tempMatrix);

        const colorHex = getObjectColor(pos);
        tempColor.setHex(colorHex);

        if (hasSelection && !isSelected) {
          tempColor.multiplyScalar(0.18);
        }

        instancedMesh!.setColorAt(idx, tempColor);
      });

      instancedMesh.instanceMatrix.needsUpdate = true;
      if (instancedMesh.instanceColor) {
        instancedMesh.instanceColor.needsUpdate = true;
      }

      scene.add(instancedMesh);
      instancedPositionsRef.current = positions;

      setObjectCount(count);
      triggerStatsCallback(positions);

      // Perform camera fly-to on rebuild if selected entity is present
      if (currentSelectedId && setCameraSphericalRef.current) {
        const match = positions.find(p => p.entity_id === currentSelectedId);
        if (match) {
          const sx = eciToSceneUnits(match.eci_x_km, KM_PER_SCENE_UNIT);
          const sy = eciToSceneUnits(match.eci_z_km, KM_PER_SCENE_UNIT);
          const sz = eciToSceneUnits(match.eci_y_km, KM_PER_SCENE_UNIT);
          const posRadius = Math.sqrt(sx * sx + sy * sy + sz * sz);
          if (posRadius > 0) {
            const phi = Math.acos(sy / posRadius);
            const theta = Math.atan2(sz, sx);
            setCameraSphericalRef.current(theta, phi, 5.0);
          }
        }
      }
    }

    rebuildMarkersRef.current = rebuildMarkers;

    if (positions !== undefined) {
      rebuildMarkers(positions);
      setLoading(false);
    } else {
      fetchBulkPositions(undefined, 20000)
        .then((p) => {
          rebuildMarkers(p);
          setLoading(false);
        })
        .catch((err) => console.error("Initial orbit load failed", err));
    }

    // Raycast hit handler
    const raycaster = new THREE.Raycaster();
    const mouse = new THREE.Vector2();

    function pickAt(clientX: number, clientY: number): LivePosition | null {
      if (!instancedMesh) return null;
      const rect = renderer.domElement.getBoundingClientRect();
      mouse.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      mouse.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(mouse, camera);
      const intersects = raycaster.intersectObject(instancedMesh);
      if (intersects.length === 0) return null;
      const instanceId = intersects[0].instanceId;
      if (instanceId === undefined) return null;
      return instancedPositionsRef.current[instanceId] ?? null;
    }

    function onClick(event: MouseEvent) {
      const hit = pickAt(event.clientX, event.clientY);
      if (hit && onSelectEntityRef.current) {
        onSelectEntityRef.current(hit);
      }
    }
    renderer.domElement.addEventListener("click", onClick);

    // Camera variables
    let isDragging = false;
    let lastX = 0, lastY = 0;
    let cameraTheta = Math.PI / 2, cameraPhi = 1.2, cameraRadius = 5.1;
    let targetTheta = cameraTheta, targetPhi = cameraPhi, targetRadius = cameraRadius;
    let isInterpolating = false;

    function updateCameraFromSpherical() {
      camera.position.set(
        cameraRadius * Math.sin(cameraPhi) * Math.cos(cameraTheta),
        cameraRadius * Math.cos(cameraPhi),
        cameraRadius * Math.sin(cameraPhi) * Math.sin(cameraTheta)
      );
      camera.lookAt(0, 0, 0);
    }
    updateCameraFromSpherical();

    // Camera spherical updater
    setCameraSphericalRef.current = (theta: number, phi: number, radius = 5.0) => {
      targetTheta = theta;
      targetPhi = phi;
      targetRadius = radius;
      isInterpolating = true;
    };

    const onMouseDown = (e: MouseEvent) => {
      isDragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onMouseUp = () => { isDragging = false; };
    const onMouseMove = (e: MouseEvent) => {
      if (!isDragging) return;
      cameraTheta += (e.clientX - lastX) * 0.005;
      cameraPhi = Math.max(0.2, Math.min(Math.PI - 0.2, cameraPhi - (e.clientY - lastY) * 0.005));
      lastX = e.clientX;
      lastY = e.clientY;
      
      targetTheta = cameraTheta;
      targetPhi = cameraPhi;
      isInterpolating = false;
      
      updateCameraFromSpherical();
    };
    const onWheel = (e: WheelEvent) => {
      cameraRadius = Math.max(2.5, Math.min(15.0, cameraRadius + e.deltaY * 0.005));
      
      targetRadius = cameraRadius;
      isInterpolating = false;
      
      updateCameraFromSpherical();
    };

    renderer.domElement.addEventListener("mousedown", onMouseDown);
    window.addEventListener("mouseup", onMouseUp);
    window.addEventListener("mousemove", onMouseMove);
    renderer.domElement.addEventListener("wheel", onWheel, { passive: false });

    // Dynamic rotation & sparking animation loop
    let rafId: number;
    function animate() {
      rafId = requestAnimationFrame(animate);
      
      if (isInterpolating) {
        let thetaDiff = targetTheta - cameraTheta;
        while (thetaDiff < -Math.PI) thetaDiff += Math.PI * 2;
        while (thetaDiff > Math.PI) thetaDiff -= Math.PI * 2;

        cameraTheta += thetaDiff * 0.08;
        cameraPhi += (targetPhi - cameraPhi) * 0.08;
        cameraRadius += (targetRadius - cameraRadius) * 0.08;

        if (Math.abs(thetaDiff) < 0.001 && Math.abs(targetPhi - cameraPhi) < 0.001 && Math.abs(targetRadius - cameraRadius) < 0.001) {
          cameraTheta = targetTheta;
          cameraPhi = targetPhi;
          cameraRadius = targetRadius;
          isInterpolating = false;
        }
        updateCameraFromSpherical();
      }

      // Update altitude HUD overlay cursor position and label dynamically
      if (altitudePointerRef.current) {
        const maxR = 15.0;
        const minR = 2.5;
        const pct = Math.max(0, Math.min(100, ((maxR - cameraRadius) / (maxR - minR)) * 100));
        altitudePointerRef.current.style.top = `${15 + pct * 0.7}%`;
        
        const altKm = Math.round((cameraRadius * (6378.137 / 2)) - 6378.137);
        const pVal = altitudePointerRef.current.querySelector("span");
        if (pVal) {
          pVal.textContent = `${altKm.toLocaleString()} KM`;
        }
      }

      const angle = gmstRadians(new Date());
      earthMesh.rotation.y = angle;
      gridMesh.rotation.y = angle;

      // Pulse and orient selected target ring
      const currentSelectedId = selectedEntityIdRef.current;
      if (currentSelectedId && instancedMesh) {
        const idx = instancedPositionsRef.current.findIndex(p => p.entity_id === currentSelectedId);
        if (idx !== -1) {
          const tempMatrix = new THREE.Matrix4();
          instancedMesh.getMatrixAt(idx, tempMatrix);
          const position = new THREE.Vector3();
          position.setFromMatrixPosition(tempMatrix);
          
          selectionRing.position.copy(position);
          selectionRing.lookAt(camera.position);
          
          const pulse = 1.0 + 0.45 * Math.sin(Date.now() * 0.009);
          selectionRing.scale.set(pulse, pulse, pulse);
          selectionRing.visible = true;
        } else {
          selectionRing.visible = false;
        }
      } else {
        selectionRing.visible = false;
      }

      renderer.render(scene, camera);
    }
    animate();

    function onResize() {
      camera.aspect = container.clientWidth / container.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(container.clientWidth, container.clientHeight);
    }
    window.addEventListener("resize", onResize);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("mouseup", onMouseUp);
      window.removeEventListener("mousemove", onMouseMove);
      renderer.domElement.removeEventListener("mousedown", onMouseDown);
      renderer.domElement.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("click", onClick);
      container.removeChild(renderer.domElement);
      
      // Dispose materials & geometries to prevent GPU memory leak on double mount
      earthGeometry.dispose();
      earthMaterial.dispose();
      fallbackTexture.dispose();
      gridGeometry.dispose();
      gridMaterial.dispose();
      atmosphereGeometry.dispose();
      atmosphereMaterial.dispose();
      selectionRingGeometry.dispose();
      selectionRingMaterial.dispose();
      starGeometry.dispose();
      if (instancedMesh) {
        instancedMesh.geometry.dispose();
        (instancedMesh.material as THREE.Material).dispose();
      }
      
      renderer.dispose();
    };
  }, []);

  const selectedEntityIdRef = useRef(selectedEntityId);

  // In-place Selected Entity mesh matrix and zoom controller to prevent canvas re-mounts
  useEffect(() => {
    selectedEntityIdRef.current = selectedEntityId;

    const instancedMesh = instancedMeshRef.current;
    if (!instancedMesh) return;

    const positions = instancedPositionsRef.current;
    const count = positions.length;
    if (count === 0) return;

    const tempMatrix = new THREE.Matrix4();
    const tempColor = new THREE.Color();
    const tempPosition = new THREE.Vector3();
    const tempScale = new THREE.Vector3();
    const tempRotation = new THREE.Quaternion();

    const hasSelection = selectedEntityId !== undefined
      && selectedEntityId !== null
      && positions.some((position) => position.entity_id === selectedEntityId);

    positions.forEach((pos, idx) => {
      const sx = eciToSceneUnits(pos.eci_x_km, KM_PER_SCENE_UNIT);
      const sy = eciToSceneUnits(pos.eci_z_km, KM_PER_SCENE_UNIT);
      const sz = eciToSceneUnits(pos.eci_y_km, KM_PER_SCENE_UNIT);
      tempPosition.set(sx, sy, sz);

      const isSelected = pos.entity_id === selectedEntityId;
      if (hasSelection) {
        if (isSelected) {
          tempScale.set(2.5, 2.5, 2.5);
        } else {
          tempScale.set(0.6, 0.6, 0.6);
        }
      } else {
        tempScale.set(1.0, 1.0, 1.0);
      }

      tempMatrix.compose(tempPosition, tempRotation, tempScale);
      instancedMesh.setMatrixAt(idx, tempMatrix);

      const colorHex = getObjectColor(pos);
      tempColor.setHex(colorHex);
      if (hasSelection && !isSelected) {
        tempColor.multiplyScalar(0.18);
      }
      instancedMesh.setColorAt(idx, tempColor);
    });

    instancedMesh.instanceMatrix.needsUpdate = true;
    if (instancedMesh.instanceColor) {
      instancedMesh.instanceColor.needsUpdate = true;
    }

    // Camera zoom fly-to
    const targetEntity = selectedEntity || positions.find(p => p.entity_id === selectedEntityId);
    if (targetEntity && setCameraSphericalRef.current) {
      const sx = eciToSceneUnits(targetEntity.eci_x_km, KM_PER_SCENE_UNIT);
      const sy = eciToSceneUnits(targetEntity.eci_z_km, KM_PER_SCENE_UNIT);
      const sz = eciToSceneUnits(targetEntity.eci_y_km, KM_PER_SCENE_UNIT);
      const posRadius = Math.sqrt(sx * sx + sy * sy + sz * sz);
      if (posRadius > 0) {
        const phi = Math.acos(sy / posRadius);
        const theta = Math.atan2(sz, sx);
        setCameraSphericalRef.current(theta, phi, 5.0);
      }
    }
  }, [selectedEntity, selectedEntityId]);

  return (
    <div className="relative w-full h-full bg-black">
      <div ref={containerRef} className="w-full h-full cursor-grab active:cursor-grabbing" />
      
      <div className="absolute top-4 left-4 bg-black/60 border border-white/10 rounded px-3 py-1 font-mono text-[10px] text-gray-400 select-none">
        {loading ? "PARSING INGESTION REGISTRIES..." : `PLOTTED: ${objectCount.toLocaleString()} OBJECTS IN THIS VIEW`}
      </div>

      {/* ALTITUDE HUDS MEASURE OVERLAY */}
      <div className="absolute left-6 top-1/4 bottom-1/4 w-12 border-l border-white/10 flex flex-col justify-between font-mono text-[8px] text-gray-500 pl-2.5 pointer-events-none select-none">
        <div className="flex flex-col">
          <span className="text-teal-400 font-bold uppercase tracking-wider text-[7.5px]">ALT SCALE</span>
          <span className="h-px bg-white/20 my-1 w-6" />
        </div>
        <div className="text-left flex flex-col">
          <span className="text-white font-semibold">GEO</span>
          <span>35k km</span>
        </div>
        <div className="text-left flex flex-col">
          <span className="text-white font-semibold">MEO</span>
          <span>20k km</span>
        </div>
        <div className="text-left flex flex-col pt-4">
          <span className="text-white font-semibold">LEO</span>
          <span>2k km</span>
        </div>
        <div ref={altitudePointerRef} className="absolute left-0 w-3 h-px bg-teal-400 shadow-[0_0_8px_#14b8a6]" style={{ left: 0 }}>
          <span className="absolute left-4 -top-1.5 bg-teal-950/80 border border-teal-500/30 px-1 py-0.5 rounded text-[8px] text-teal-300 font-bold whitespace-nowrap">
            0 KM
          </span>
        </div>
      </div>

      {/* FLOATING TEXTURE & DESIGNATION COLOR LEGEND */}
      <div className="absolute bottom-4 right-4 bg-black/75 border border-white/10 rounded-sm p-3 font-mono text-[9px] text-gray-400 space-y-1.5 min-w-[125px] select-none pointer-events-none">
        <div className="text-white font-bold mb-1 border-b border-white/10 pb-1 text-[8px] tracking-wider">TRACKING LEGEND</div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#ff00ff]" />
          <span>ISS CORE VECTORS</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#d3a123]" />
          <span>STARLINK CONSTELL</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#dddddd]" />
          <span>ACTIVE PAYLOADS</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#777777]" />
          <span>ROCKET BODIES</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#a61c28]" />
          <span>DEBRIS FIELDS</span>
        </div>
      </div>
    </div>
  );
}
