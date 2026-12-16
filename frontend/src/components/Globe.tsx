import { useEffect, useRef } from "react";
import * as THREE from "three";
import { fetchBulkPositions, LivePosition } from "../api";
import { gmstRadians } from "../lib/gmst";
import { OBJECT_COLORS, WHITE_DOT_OUTLINE, objectColor } from "../lib/objectColors";

/**
 * Full-bleed globe (Step 8b).
 *
 * Earth: NASA Blue Marble: Next Generation (day, Dec 2004) and NASA Black Marble
 * 2016 (night lights), blended across the day/night terminator computed from a
 * low-precision solar position; thin atmosphere glow; white dashed orbit ring for
 * the selected object. Texture source and credit: docs/internal/earth_textures.md.
 *
 * Frame: ECI (x, y, z) maps to scene (x, z, -y). This is a proper rotation, so the
 * textured Earth (rotated by GMST about scene +y) and the plotted ECI positions
 * share one handedness. The previous mapping (x, z, y) was a reflection, which
 * mirrored every object east-west relative to the map.
 *
 * Point colours: lib/objectColors.ts (the one shared source; UI Batch 1): payloads white, rocket bodies
 * blue, debris coral. White payload dots carry a faint dark ring (a slightly larger dark copy behind each
 * one) so they stay visible over clouds and ice on the day side.
 */

const EARTH_RADIUS_KM = 6378.137;
const KM_PER_SCENE_UNIT = EARTH_RADIUS_KM / 2;
const EARTH_RADIUS_SCENE = 2;
const DEFAULT_CAMERA_RADIUS = 8.6;
const FOCUS_CAMERA_RADIUS = 7.2;

// Re-exported for older imports; the values live only in lib/objectColors.ts.
export { OBJECT_COLORS };

// NASA Blue Marble NG (Dec 2004) / Black Marble 2016; sizes and credits: docs/image_credits.md.
export const EARTH_TEXTURES = {
  day: { 1024: "/textures/earth_day_1024.jpg", 4096: "/textures/earth_day_4096.jpg", 8192: "/textures/earth_day_8192.jpg" },
  night: { 1024: "/textures/earth_night_1024.jpg", 4096: "/textures/earth_night_4096.jpg", 8192: "/textures/earth_night_8192.jpg" },
} as const;
const DAY_TEXTURE = EARTH_TEXTURES.day[4096];
const NIGHT_TEXTURE = EARTH_TEXTURES.night[4096];

function colorFor(pos: LivePosition): string {
  return objectColor(pos.object_type);
}

/** ECI km -> scene units, as a proper rotation (see header). */
export function eciToScene(x: number, y: number, z: number): THREE.Vector3 {
  return new THREE.Vector3(x / KM_PER_SCENE_UNIT, z / KM_PER_SCENE_UNIT, -y / KM_PER_SCENE_UNIT);
}

function scenePos(p: LivePosition): THREE.Vector3 {
  return eciToScene(p.eci_x_km, p.eci_y_km, p.eci_z_km);
}

/** Unit vector to the Sun in ECI (Astronomical Almanac low-precision formula, ~0.01 deg). */
export function sunDirectionEci(date: Date): [number, number, number] {
  const n = date.getTime() / 86400000 + 2440587.5 - 2451545.0;
  const rad = Math.PI / 180;
  const L = 280.46 + 0.9856474 * n;
  const g = (357.528 + 0.9856003 * n) * rad;
  const lambda = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * rad;
  const eps = (23.439 - 0.0000004 * n) * rad;
  return [Math.cos(lambda), Math.cos(eps) * Math.sin(lambda), Math.sin(eps) * Math.sin(lambda)];
}

export const EARTH_VERTEX = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalW;
  varying vec3 vPosW;
  void main() {
    vUv = uv;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vec4 w = modelMatrix * vec4(position, 1.0);
    vPosW = w.xyz;
    gl_Position = projectionMatrix * viewMatrix * w;
  }
`;

export const EARTH_FRAGMENT = /* glsl */ `
  uniform sampler2D dayMap;
  uniform sampler2D nightMap;
  uniform vec3 sunDir;
  uniform float hasTextures;
  varying vec2 vUv;
  varying vec3 vNormalW;
  varying vec3 vPosW;
  void main() {
    vec3 n = normalize(vNormalW);
    float d = dot(n, normalize(sunDir));
    float dayMix = smoothstep(-0.10, 0.14, d);
    vec3 day = mix(vec3(0.05, 0.09, 0.16), texture2D(dayMap, vUv).rgb, hasTextures);
    vec3 night = texture2D(nightMap, vUv).rgb * hasTextures;
    vec3 lit = day * (0.22 + 0.95 * max(d, 0.0));
    vec3 dark = day * 0.11 + night * vec3(1.25, 1.1, 0.85);
    vec3 color = mix(dark, lit, dayMix);
    vec3 viewDir = normalize(cameraPosition - vPosW);
    float rim = pow(1.0 - max(dot(n, viewDir), 0.0), 3.0);
    color += vec3(0.32, 0.56, 1.0) * rim * (0.12 + 0.45 * dayMix);
    gl_FragColor = vec4(color, 1.0);
  }
`;

export const ATMOSPHERE_VERTEX = /* glsl */ `
  varying vec3 vNormalV;
  varying vec3 vNormalW;
  void main() {
    vNormalV = normalize(normalMatrix * normal);
    vNormalW = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const ATMOSPHERE_FRAGMENT = /* glsl */ `
  uniform vec3 sunDir;
  varying vec3 vNormalV;
  varying vec3 vNormalW;
  void main() {
    float i = pow(max(0.62 - dot(vNormalV, vec3(0.0, 0.0, 1.0)), 0.0), 3.0);
    float day = smoothstep(-0.35, 0.4, dot(-normalize(vNormalW), normalize(sunDir)));
    gl_FragColor = vec4(vec3(0.35, 0.62, 1.0), 1.0) * i * (0.35 + 0.95 * day);
  }
`;

interface GlobeProps {
  selectedEntity?: LivePosition | null;
  selectedEntityId?: number | null;
  onSelectEntity?: (pos: LivePosition | null) => void;
  onStatsLoaded?: (stats: { total: number; payloads: number; debris: number; rockets: number }) => void;
  orbitEllipse?: { x: number; y: number; z: number }[];
  positions?: LivePosition[];
  trajectoryPoints?: { t_sec: number; pos_eci: [number, number, number]; alt_km: number }[];
  /** Time the scene represents (ms UTC); null = now. Drives Earth rotation and the Sun (time scrubber). */
  displayTimeMs?: number | null;
}

export default function Globe({ selectedEntity, selectedEntityId, onSelectEntity, onStatsLoaded, orbitEllipse, positions, trajectoryPoints, displayTimeMs = null }: GlobeProps) {
  const displayTimeRef = useRef<number | null>(displayTimeMs);
  displayTimeRef.current = displayTimeMs;
  const containerRef = useRef<HTMLDivElement>(null);

  const sceneRef = useRef<THREE.Scene | null>(null);
  const instancedMeshRef = useRef<THREE.InstancedMesh | null>(null);
  const instancedPositionsRef = useRef<LivePosition[]>([]);
  const orbitLineRef = useRef<THREE.LineLoop | null>(null);
  const ascentGroupRef = useRef<THREE.Group | null>(null);
  const setCameraSphericalRef = useRef<((theta: number, phi: number, radius?: number) => void) | null>(null);
  const rebuildMarkersRef = useRef<((positions: LivePosition[]) => void) | null>(null);
  const selectedEntityIdRef = useRef(selectedEntityId);
  const paintMarkersRef = useRef<((mesh: THREE.InstancedMesh, list: LivePosition[], id: number | null | undefined) => void) | null>(null);

  const onSelectEntityRef = useRef(onSelectEntity);
  const onStatsLoadedRef = useRef(onStatsLoaded);
  useEffect(() => { onSelectEntityRef.current = onSelectEntity; }, [onSelectEntity]);
  useEffect(() => { onStatsLoadedRef.current = onStatsLoaded; }, [onStatsLoaded]);

  useEffect(() => {
    if (rebuildMarkersRef.current && positions !== undefined) rebuildMarkersRef.current(positions);
  }, [positions]);

  const triggerStatsCallback = (list: LivePosition[]) => {
    if (!onStatsLoadedRef.current) return;
    let payloads = 0, debris = 0, rockets = 0;
    list.forEach((p) => {
      if (p.object_type === "payload") payloads++;
      else if (p.object_type === "debris") debris++;
      else if (p.object_type === "rocket_body") rockets++;
    });
    onStatsLoadedRef.current({ total: list.length, payloads, debris, rockets });
  };

  const focusOn = (v: THREE.Vector3) => {
    const r = v.length();
    if (r > 0 && setCameraSphericalRef.current) {
      // Stay outside the object's own shell (GEO is ~13 scene units), so it is never behind the camera.
      setCameraSphericalRef.current(Math.atan2(v.z, v.x), Math.acos(v.y / r), Math.min(24, Math.max(FOCUS_CAMERA_RADIUS, r * 1.7)));
    }
  };

  // Selected object's orbit: one white dashed ring (no projected "ground track":
  // an inertial orbit projected onto the sphere is not a ground track).
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    if (orbitLineRef.current) {
      scene.remove(orbitLineRef.current);
      orbitLineRef.current.geometry.dispose();
      (orbitLineRef.current.material as THREE.Material).dispose();
      orbitLineRef.current = null;
    }
    if (!orbitEllipse || orbitEllipse.length === 0) return;
    const geom = new THREE.BufferGeometry().setFromPoints(orbitEllipse.map((p) => eciToScene(p.x, p.y, p.z)));
    const mat = new THREE.LineDashedMaterial({ color: 0xffffff, transparent: true, opacity: 0.8, dashSize: 0.06, gapSize: 0.04 });
    const loop = new THREE.LineLoop(geom, mat);
    loop.computeLineDistances();
    scene.add(loop);
    orbitLineRef.current = loop;
  }, [orbitEllipse]);

  // Ascent trajectory overlay (used by the Plan tab in later steps).
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    if (ascentGroupRef.current) {
      scene.remove(ascentGroupRef.current);
      ascentGroupRef.current.children.forEach((child: any) => {
        child.geometry?.dispose();
        child.material?.dispose();
      });
      ascentGroupRef.current = null;
    }
    if (!trajectoryPoints || trajectoryPoints.length === 0) return;
    const group = new THREE.Group();
    const pts = trajectoryPoints.map((p) => eciToScene(p.pos_eci[0], p.pos_eci[1], p.pos_eci[2]));
    group.add(new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9 }),
    ));
    [pts[0], pts[pts.length - 1]].forEach((pt) => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(0.04, 12, 12), new THREE.MeshBasicMaterial({ color: 0xffffff }));
      m.position.copy(pt);
      group.add(m);
    });
    scene.add(group);
    ascentGroupRef.current = group;
    if (pts.length > 0) focusOn(pts[0]);
  }, [trajectoryPoints]);

  // Scene set-up
  useEffect(() => {
    if (!containerRef.current) return;
    const container = containerRef.current;

    const scene = new THREE.Scene();
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(45, container.clientWidth / container.clientHeight, 0.1, 1000);
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    container.appendChild(renderer.domElement);

    // Star field (procedural points; no image assets)
    const starCount = 2600;
    const starPositions = new Float32Array(starCount * 3);
    const starColors = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      const r = 300 + Math.random() * 200;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      starPositions.set([r * Math.sin(phi) * Math.cos(theta), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(theta)], i * 3);
      const b = 0.35 + Math.random() * 0.55;
      starColors.set([b, b, b * (0.95 + Math.random() * 0.1)], i * 3);
    }
    const starGeometry = new THREE.BufferGeometry();
    starGeometry.setAttribute("position", new THREE.BufferAttribute(starPositions, 3));
    starGeometry.setAttribute("color", new THREE.BufferAttribute(starColors, 3));
    const starMaterial = new THREE.PointsMaterial({ size: 1.1, sizeAttenuation: false, vertexColors: true });
    scene.add(new THREE.Points(starGeometry, starMaterial));

    // Earth (day/night shader)
    const sun = new THREE.Vector3();
    const updateSun = (whenMs: number = Date.now()) => {
      const [sx, sy, sz] = sunDirectionEci(new Date(whenMs));
      sun.copy(eciToScene(sx, sy, sz)).normalize();
    };
    updateSun();
    const placeholder = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
    placeholder.needsUpdate = true;
    const earthUniforms = {
      dayMap: { value: placeholder as THREE.Texture },
      nightMap: { value: placeholder as THREE.Texture },
      sunDir: { value: sun },
      hasTextures: { value: 0 },
    };
    const earthGeometry = new THREE.SphereGeometry(EARTH_RADIUS_SCENE, 96, 96);
    const earthMaterial = new THREE.ShaderMaterial({ uniforms: earthUniforms, vertexShader: EARTH_VERTEX, fragmentShader: EARTH_FRAGMENT });
    const earthMesh = new THREE.Mesh(earthGeometry, earthMaterial);
    scene.add(earthMesh);

    const loader = new THREE.TextureLoader();
    const loaded: THREE.Texture[] = [];
    let pending = 2;
    const onTexture = (key: "dayMap" | "nightMap") => (tex: THREE.Texture) => {
      tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      earthUniforms[key].value = tex;
      loaded.push(tex);
      if (--pending === 0) earthUniforms.hasTextures.value = 1;
    };
    loader.load(DAY_TEXTURE, onTexture("dayMap"));
    loader.load(NIGHT_TEXTURE, onTexture("nightMap"));

    // Atmosphere glow
    const atmosphereGeometry = new THREE.SphereGeometry(EARTH_RADIUS_SCENE * 1.06, 64, 64);
    const atmosphereMaterial = new THREE.ShaderMaterial({
      uniforms: { sunDir: { value: sun } },
      vertexShader: ATMOSPHERE_VERTEX,
      fragmentShader: ATMOSPHERE_FRAGMENT,
      side: THREE.BackSide,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
    });
    scene.add(new THREE.Mesh(atmosphereGeometry, atmosphereMaterial));

    // Selection ring (camera-facing)
    const selectionRingGeometry = new THREE.RingGeometry(0.07, 0.095, 32);
    const selectionRingMaterial = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide, transparent: true, opacity: 0.9 });
    const selectionRing = new THREE.Mesh(selectionRingGeometry, selectionRingMaterial);
    selectionRing.visible = false;
    scene.add(selectionRing);

    let instancedMesh: THREE.InstancedMesh | null = null;
    const markerGeometry = new THREE.SphereGeometry(0.0072, 6, 6);
    // Dark ring behind white payload dots: back faces of a slightly larger sphere, never picked by the raycaster.
    let outlineMesh: THREE.InstancedMesh | null = null;
    let outlineIndex: number[] = [];               // marker index for each outline instance
    const outlineMaterial = new THREE.MeshBasicMaterial({
      color: WHITE_DOT_OUTLINE.color, transparent: true, opacity: WHITE_DOT_OUTLINE.opacity,
      side: THREE.BackSide, depthWrite: false,
    });

    function paintMarkers(mesh: THREE.InstancedMesh, list: LivePosition[], selectedId: number | null | undefined) {
      const m = new THREE.Matrix4();
      const c = new THREE.Color();
      const q = new THREE.Quaternion();
      const s = new THREE.Vector3();
      const hasSelection = selectedId != null && list.some((p) => p.entity_id === selectedId);
      list.forEach((pos, idx) => {
        const isSelected = pos.entity_id === selectedId;
        const k = hasSelection ? (isSelected ? 3.2 : 0.85) : 1;
        s.set(k, k, k);
        m.compose(scenePos(pos), q, s);
        mesh.setMatrixAt(idx, m);
        c.set(isSelected ? "#ffffff" : colorFor(pos));
        if (hasSelection && !isSelected) c.multiplyScalar(0.45);
        mesh.setColorAt(idx, c);
      });
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      if (outlineMesh) {
        const o = new THREE.Matrix4();
        outlineIndex.forEach((idx, j) => {
          mesh.getMatrixAt(idx, o);
          o.multiply(new THREE.Matrix4().makeScale(WHITE_DOT_OUTLINE.scale, WHITE_DOT_OUTLINE.scale, WHITE_DOT_OUTLINE.scale));
          outlineMesh!.setMatrixAt(j, o);
        });
        outlineMesh.instanceMatrix.needsUpdate = true;
      }
    }

    function rebuildMarkers(list: LivePosition[]) {
      if (instancedMesh) {
        scene.remove(instancedMesh);
        (instancedMesh.material as THREE.Material).dispose();
        instancedMesh.dispose();
        instancedMesh = null;
      }
      if (outlineMesh) {
        scene.remove(outlineMesh);
        outlineMesh.dispose();
        outlineMesh = null;
      }
      instancedPositionsRef.current = list;
      triggerStatsCallback(list);
      if (list.length === 0) {
        instancedMeshRef.current = null;
        return;
      }
      instancedMesh = new THREE.InstancedMesh(markerGeometry, new THREE.MeshBasicMaterial(), list.length);
      instancedMeshRef.current = instancedMesh;
      outlineIndex = [];
      list.forEach((pos, idx) => { if (colorFor(pos) === OBJECT_COLORS.payload) outlineIndex.push(idx); });
      if (outlineIndex.length) {
        outlineMesh = new THREE.InstancedMesh(markerGeometry, outlineMaterial, outlineIndex.length);
        outlineMesh.renderOrder = -1;              // drawn before the dots
        scene.add(outlineMesh);
      }
      paintMarkers(instancedMesh, list, selectedEntityIdRef.current);
      scene.add(instancedMesh);
    }
    rebuildMarkersRef.current = rebuildMarkers;
    paintMarkersRef.current = paintMarkers;

    if (positions !== undefined) rebuildMarkers(positions);
    else fetchBulkPositions(undefined, 20000).then(rebuildMarkers).catch((err) => console.error("Initial orbit load failed", err));

    // Picking
    const raycaster = new THREE.Raycaster();
    const mouse = new THREE.Vector2();
    let downX = 0, downY = 0;
    function onClick(event: MouseEvent) {
      if (!instancedMesh || Math.hypot(event.clientX - downX, event.clientY - downY) > 4) return;
      const rect = renderer.domElement.getBoundingClientRect();
      mouse.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
      raycaster.setFromCamera(mouse, camera);
      const hit = raycaster.intersectObject(instancedMesh)[0];
      const p = hit?.instanceId !== undefined ? instancedPositionsRef.current[hit.instanceId] : null;
      if (p && onSelectEntityRef.current) onSelectEntityRef.current(p);
    }
    renderer.domElement.addEventListener("click", onClick);

    // Camera (orbit around origin)
    let isDragging = false;
    let lastX = 0, lastY = 0;
    let cameraTheta = Math.PI / 2, cameraPhi = 1.25, cameraRadius = DEFAULT_CAMERA_RADIUS;
    let targetTheta = cameraTheta, targetPhi = cameraPhi, targetRadius = cameraRadius;
    let isInterpolating = false;
    function updateCamera() {
      camera.position.set(
        cameraRadius * Math.sin(cameraPhi) * Math.cos(cameraTheta),
        cameraRadius * Math.cos(cameraPhi),
        cameraRadius * Math.sin(cameraPhi) * Math.sin(cameraTheta),
      );
      camera.lookAt(0, 0, 0);
    }
    updateCamera();
    setCameraSphericalRef.current = (theta, phi, radius = FOCUS_CAMERA_RADIUS) => {
      targetTheta = theta;
      targetPhi = Math.max(0.2, Math.min(Math.PI - 0.2, phi));
      targetRadius = radius;
      isInterpolating = true;
    };
    const onMouseDown = (e: MouseEvent) => { isDragging = true; lastX = downX = e.clientX; lastY = downY = e.clientY; };
    const onMouseUp = () => { isDragging = false; };
    const onMouseMove = (e: MouseEvent) => {
      if (!isDragging) return;
      cameraTheta += (e.clientX - lastX) * 0.005;
      cameraPhi = Math.max(0.2, Math.min(Math.PI - 0.2, cameraPhi - (e.clientY - lastY) * 0.005));
      lastX = e.clientX;
      lastY = e.clientY;
      isInterpolating = false;
      updateCamera();
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      cameraRadius = Math.max(2.6, Math.min(24, cameraRadius + e.deltaY * 0.006));
      isInterpolating = false;
      updateCamera();
    };
    renderer.domElement.addEventListener("mousedown", onMouseDown);
    window.addEventListener("mouseup", onMouseUp);
    window.addEventListener("mousemove", onMouseMove);
    renderer.domElement.addEventListener("wheel", onWheel, { passive: false });

    let rafId = 0;
    let lastSunUpdate = 0;
    let lastSunTime = -1;
    const ringPos = new THREE.Vector3();
    const ringMatrix = new THREE.Matrix4();
    function animate() {
      rafId = requestAnimationFrame(animate);
      if (isInterpolating) {
        let dTheta = targetTheta - cameraTheta;
        while (dTheta < -Math.PI) dTheta += Math.PI * 2;
        while (dTheta > Math.PI) dTheta -= Math.PI * 2;
        cameraTheta += dTheta * 0.08;
        cameraPhi += (targetPhi - cameraPhi) * 0.08;
        cameraRadius += (targetRadius - cameraRadius) * 0.08;
        if (Math.abs(dTheta) < 0.001 && Math.abs(targetPhi - cameraPhi) < 0.001 && Math.abs(targetRadius - cameraRadius) < 0.001) {
          isInterpolating = false;
        }
        updateCamera();
      }
      const now = Date.now();
      const sceneTime = displayTimeRef.current ?? now;
      if (sceneTime !== lastSunTime && (displayTimeRef.current !== null || now - lastSunUpdate > 10_000)) {
        updateSun(sceneTime);
        lastSunUpdate = now;
        lastSunTime = sceneTime;
      }
      earthMesh.rotation.y = gmstRadians(new Date(sceneTime));

      const selId = selectedEntityIdRef.current;
      const idx = selId != null && instancedMesh ? instancedPositionsRef.current.findIndex((p) => p.entity_id === selId) : -1;
      if (idx !== -1 && instancedMesh) {
        instancedMesh.getMatrixAt(idx, ringMatrix);
        ringPos.setFromMatrixPosition(ringMatrix);
        selectionRing.position.copy(ringPos);
        selectionRing.lookAt(camera.position);
        const pulse = 1 + 0.25 * Math.sin(now * 0.004);
        selectionRing.scale.set(pulse, pulse, pulse);
        selectionRing.visible = true;
      } else {
        selectionRing.visible = false;
      }
      renderer.render(scene, camera);
    }
    animate();

    const resizeObserver = new ResizeObserver(() => {
      if (!container.clientWidth || !container.clientHeight) return;
      camera.aspect = container.clientWidth / container.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(container.clientWidth, container.clientHeight);
    });
    resizeObserver.observe(container);

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      window.removeEventListener("mouseup", onMouseUp);
      window.removeEventListener("mousemove", onMouseMove);
      renderer.domElement.removeEventListener("mousedown", onMouseDown);
      renderer.domElement.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("click", onClick);
      container.removeChild(renderer.domElement);
      earthGeometry.dispose();
      earthMaterial.dispose();
      placeholder.dispose();
      loaded.forEach((t) => t.dispose());
      atmosphereGeometry.dispose();
      atmosphereMaterial.dispose();
      selectionRingGeometry.dispose();
      selectionRingMaterial.dispose();
      starGeometry.dispose();
      starMaterial.dispose();
      markerGeometry.dispose();
      if (outlineMesh) outlineMesh.dispose();
      outlineMaterial.dispose();
      if (instancedMesh) {
        (instancedMesh.material as THREE.Material).dispose();
        instancedMesh.dispose();
      }
      renderer.dispose();
    };
  }, []);


  // Selection: repaint in place and fly to the object.
  useEffect(() => {
    selectedEntityIdRef.current = selectedEntityId;
    const mesh = instancedMeshRef.current;
    if (mesh && paintMarkersRef.current) paintMarkersRef.current(mesh, instancedPositionsRef.current, selectedEntityId);
    const target = selectedEntity || instancedPositionsRef.current.find((p) => p.entity_id === selectedEntityId);
    if (target) focusOn(scenePos(target));
  }, [selectedEntity, selectedEntityId]);

  return <div ref={containerRef} className="absolute inset-0 cursor-grab active:cursor-grabbing" aria-label="Globe" />;
}
