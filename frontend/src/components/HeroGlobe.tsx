import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { fetchCompactPositions } from "../api";
import { gmstRadians } from "../lib/gmst";
import {
  ATMOSPHERE_FRAGMENT,
  ATMOSPHERE_VERTEX,
  EARTH_FRAGMENT,
  EARTH_TEXTURES,
  EARTH_VERTEX,
  eciToScene,
  sunDirectionEci,
} from "./Globe";
import { OBJECT_COLORS, WHITE_DOT_OUTLINE } from "../lib/objectColors";

/**
 * Landing-page hero globe (Step 12): our own live globe, real positions from the API.
 *
 * Performance budget (docs/internal/perf_budget.md):
 *  - positions: one /entities/positions/compact request per POLL_MS (30 s), only while the hero is on
 *    screen AND the tab is visible (~113 KB gzip for 16.6k objects); it reads the server-warmed cache
 *    key (active, 20 000) — 5 000 on narrow screens;
 *  - textures: 1k pair first (~106 KB), then 4k (~1.3 MB); 8k (~4.2 MB) only on large high-DPI screens
 *    without Save-Data;
 *  - rendering: requestAnimationFrame only while visible; prefers-reduced-motion → no auto-rotation,
 *    frames rendered only when something changes.
 */
export const POLL_MS = 30_000;
export const ROTATION_RAD_PER_S = 0.025;
const HERO_LIMIT_WIDE = 20000;
const HERO_LIMIT_NARROW = 5000;
const TYPE_BY_LETTER: Record<string, keyof typeof OBJECT_COLORS> = { p: "payload", r: "rocket_body", d: "debris", u: "unknown" };
const CAMERA_RADIUS = 7.4;

export type HeroStatus = { objects: number; positionsAt: string | null; texture: "none" | "1k" | "4k" | "8k" };

export function pickTextureTier(): 4096 | 8192 {
  const nav = navigator as Navigator & { connection?: { saveData?: boolean }; deviceMemory?: number };
  if (nav.connection?.saveData) return 4096;
  if (typeof nav.deviceMemory === "number" && nav.deviceMemory < 4) return 4096;
  const longest = Math.max(window.screen.width, window.screen.height) * (window.devicePixelRatio || 1);
  return longest >= 3000 ? 8192 : 4096;
}

export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export default function HeroGlobe({ onStatus }: { onStatus?: (s: HeroStatus) => void }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<HeroStatus>({ objects: 0, positionsAt: null, texture: "none" });
  const statusRef = useRef(status);
  const onStatusRef = useRef(onStatus);
  onStatusRef.current = onStatus;

  const update = (patch: Partial<HeroStatus>) => {
    statusRef.current = { ...statusRef.current, ...patch };
    setStatus(statusRef.current);
    onStatusRef.current?.(statusRef.current);
  };

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const reduced = prefersReducedMotion();

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, host.clientWidth / host.clientHeight, 0.1, 1000);
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(host.clientWidth, host.clientHeight);
    renderer.domElement.setAttribute("aria-hidden", "true");
    host.appendChild(renderer.domElement);

    // Stars (generated; no image asset)
    const starCount = 1800;
    const stars = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      const r = 300 + Math.random() * 200, t = Math.random() * Math.PI * 2, p = Math.acos(2 * Math.random() - 1);
      stars.set([r * Math.sin(p) * Math.cos(t), r * Math.cos(p), r * Math.sin(p) * Math.sin(t)], i * 3);
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(stars, 3));
    const starMat = new THREE.PointsMaterial({ size: 1, sizeAttenuation: false, color: 0x8a93a6 });
    scene.add(new THREE.Points(starGeo, starMat));

    // Earth
    const sun = new THREE.Vector3();
    const setSun = () => {
      const [x, y, z] = sunDirectionEci(new Date());
      sun.copy(eciToScene(x, y, z)).normalize();
    };
    setSun();
    const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
    blank.needsUpdate = true;
    const uniforms = { dayMap: { value: blank as THREE.Texture }, nightMap: { value: blank as THREE.Texture }, sunDir: { value: sun }, hasTextures: { value: 0 } };
    const earthGeo = new THREE.SphereGeometry(2, 96, 96);
    const earthMat = new THREE.ShaderMaterial({ uniforms, vertexShader: EARTH_VERTEX, fragmentShader: EARTH_FRAGMENT });
    const earth = new THREE.Mesh(earthGeo, earthMat);
    scene.add(earth);
    const atmoGeo = new THREE.SphereGeometry(2 * 1.06, 64, 64);
    const atmoMat = new THREE.ShaderMaterial({
      uniforms: { sunDir: { value: sun } }, vertexShader: ATMOSPHERE_VERTEX, fragmentShader: ATMOSPHERE_FRAGMENT,
      side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
    });
    scene.add(new THREE.Mesh(atmoGeo, atmoMat));

    // Objects: one point cloud (cheap), colours from lib/objectColors.ts (shared with the workspace globe).
    // White payload points get a faint dark ring: a second, larger dark cloud of the same points, drawn first.
    const POINT_PX = 1.6;
    const outlineGeo = new THREE.BufferGeometry();
    const outlineMat = new THREE.PointsMaterial({
      size: POINT_PX * WHITE_DOT_OUTLINE.scale + 1, sizeAttenuation: false, color: WHITE_DOT_OUTLINE.color,
      transparent: true, opacity: WHITE_DOT_OUTLINE.opacity, depthWrite: false,
    });
    const outline = new THREE.Points(outlineGeo, outlineMat);
    outline.renderOrder = -1;
    scene.add(outline);
    const pointGeo = new THREE.BufferGeometry();
    const pointMat = new THREE.PointsMaterial({ size: POINT_PX, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.9 });
    const cloud = new THREE.Points(pointGeo, pointMat);
    scene.add(cloud);

    let dirty = true;
    let disposed = false;
    let visible = true;
    let theta = 0.9;
    const owned: THREE.Texture[] = [];

    // Progressive textures: 1k pair, then 4k (or 8k on large high-DPI screens)
    const loader = new THREE.TextureLoader();
    const loadPair = (size: 1024 | 4096 | 8192) =>
      Promise.all([loader.loadAsync(EARTH_TEXTURES.day[size]), loader.loadAsync(EARTH_TEXTURES.night[size])]).then(([d, n]) => {
        if (disposed) { d.dispose(); n.dispose(); return; }
        [d, n].forEach((t) => { t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy()); owned.push(t); });
        const old = [uniforms.dayMap.value, uniforms.nightMap.value];
        uniforms.dayMap.value = d;
        uniforms.nightMap.value = n;
        uniforms.hasTextures.value = 1;
        old.forEach((t) => { if (t !== blank) t.dispose(); });
        update({ texture: size === 1024 ? "1k" : size === 4096 ? "4k" : "8k" });
        dirty = true;
      });
    loadPair(1024).then(() => loadPair(pickTextureTier())).catch(() => { /* keep whatever loaded; the globe still renders */ });

    // Positions: every POLL_MS while visible; never overlapping
    const limit = window.innerWidth < 768 ? HERO_LIMIT_NARROW : HERO_LIMIT_WIDE;
    let inFlight = false;
    let lastFetch = 0;
    const refresh = async () => {
      if (inFlight || !visible || document.hidden) return;
      inFlight = true;
      lastFetch = Date.now();
      try {
        const data = await fetchCompactPositions("active", limit);
        if (disposed) return;
        const n = data.count;
        const pos = new Float32Array(n * 3);
        const col = new Float32Array(n * 3);
        const c = new THREE.Color();
        const ring: number[] = [];
        for (let i = 0; i < n; i++) {
          const v = eciToScene(data.xyz[i * 3], data.xyz[i * 3 + 1], data.xyz[i * 3 + 2]);
          pos.set([v.x, v.y, v.z], i * 3);
          const hex = OBJECT_COLORS[TYPE_BY_LETTER[data.types[i]] ?? "unknown"];
          c.set(hex);
          col.set([c.r, c.g, c.b], i * 3);
          if (hex === OBJECT_COLORS.payload) ring.push(v.x, v.y, v.z);
        }
        outlineGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(ring), 3));
        outlineGeo.computeBoundingSphere();
        pointGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
        pointGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
        pointGeo.computeBoundingSphere();
        update({ objects: n, positionsAt: data.computed_at ?? new Date().toISOString() });
        setSun();
        dirty = true;
      } catch {
        /* keep the previous positions; next attempt at the next interval */
      } finally {
        inFlight = false;
      }
    };
    refresh();
    const poll = window.setInterval(() => { if (Date.now() - lastFetch >= POLL_MS - 500) refresh(); }, 5_000);

    // Visibility: only render/poll while the hero is on screen and the tab is visible
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      if (visible) { dirty = true; if (Date.now() - lastFetch >= POLL_MS) refresh(); }
    }, { threshold: 0.05 });
    io.observe(host);
    const onVis = () => { if (!document.hidden && Date.now() - lastFetch >= POLL_MS) refresh(); dirty = true; };
    document.addEventListener("visibilitychange", onVis);

    const place = () => {
      const w = host.clientWidth, h = host.clientHeight;
      camera.aspect = w / h;
      // Wide screens: globe sits right of centre, leaving room for the headline.
      if (w >= 1024) camera.setViewOffset(w, h, -w * 0.18, 0, w, h);
      else camera.clearViewOffset();
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
      dirty = true;
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(host);

    let raf = 0;
    let last = performance.now();
    const frame = (t: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(0.1, (t - last) / 1000);
      last = t;
      if (!visible || document.hidden) return;
      if (!reduced) { theta += ROTATION_RAD_PER_S * dt; dirty = true; }
      if (!dirty) return;
      camera.position.set(CAMERA_RADIUS * Math.cos(theta) * Math.cos(0.32), CAMERA_RADIUS * Math.sin(0.32), CAMERA_RADIUS * Math.sin(theta) * Math.cos(0.32));
      camera.lookAt(0, 0, 0);
      earth.rotation.y = gmstRadians(new Date());
      renderer.render(scene, camera);
      dirty = false;
    };
    raf = requestAnimationFrame(frame);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      window.clearInterval(poll);
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      host.removeChild(renderer.domElement);
      [starGeo, earthGeo, atmoGeo, pointGeo, outlineGeo].forEach((g) => g.dispose());
      [starMat, earthMat, atmoMat, pointMat, outlineMat].forEach((m) => m.dispose());
      owned.forEach((t) => t.dispose());
      blank.dispose();
      renderer.dispose();
    };
  }, []);

  return (
    <div
      ref={hostRef}
      className="lp-hero__globe"
      data-hero-globe=""
      data-texture={status.texture}
      data-objects={status.objects}
      data-positions-at={status.positionsAt ?? ""}
    />
  );
}
