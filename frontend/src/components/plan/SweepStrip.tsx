import { useEffect, useMemo, useRef, useState } from "react";
import type { SweepSummary } from "../../api";
import {
  Bin, CANNOT_COLOUR, CANNOT_TEXT, CLEAR_TEXT, LEGEND_TITLE, LOW_CONF_COLOUR, LOW_CONF_TEXT, NEUTRAL_COLOUR,
  TIER_COLOUR, TIER_TEXT, Tier, binSeconds, describeBin, expandRuns, formatIst, formatUtc, secondToIso, tierOf,
} from "./sweepStripModel";

/**
 * Plan V2 window strip (design: docs/internal/plan_v2_design.md section 6.1).
 * Row 1: closest approach per liftoff second by resolved objects, tiers by hatch density + text.
 * Row 2: closest approach by unresolved objects (stale, manoeuvring or drag-affected): low confidence.
 * Colour is a secondary cue only; no green; the words are never "safe" or "cleared".
 */

type PatternKind = "cross" | "diag4" | "diag8" | "dots";

function makePattern(ctx: CanvasRenderingContext2D, kind: PatternKind, colour: string, dpr: number): CanvasPattern | null {
  const size = Math.round((kind === "diag8" ? 8 : 4) * dpr);
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const g = c.getContext("2d");
  if (!g) return null;
  g.strokeStyle = colour;
  g.fillStyle = colour;
  g.lineWidth = Math.max(1, dpr);
  if (kind === "dots") {
    g.fillRect(size / 2 - dpr / 2, size / 2 - dpr / 2, Math.max(1, dpr), Math.max(1, dpr));
  } else {
    g.beginPath();
    g.moveTo(0, size);
    g.lineTo(size, 0);
    if (kind === "cross") {
      g.moveTo(0, 0);
      g.lineTo(size, size);
    }
    g.stroke();
  }
  return ctx.createPattern(c, "repeat");
}

const TIER_PATTERN: Record<Tier, PatternKind> = { A: "cross", B: "diag4", C: "diag8" };

function Swatch({ kind, colour, outline }: { kind: PatternKind | "plain"; colour: string; outline?: boolean }) {
  const id = `sw-${kind}-${colour.replace("#", "")}${outline ? "-o" : ""}`;
  const step = kind === "diag8" ? 8 : 4;
  return (
    <svg width="22" height="12" aria-hidden="true" className="shrink-0">
      <defs>
        <pattern id={id} width={step} height={step} patternUnits="userSpaceOnUse">
          {kind === "dots" && <rect x={step / 2 - 0.5} y={step / 2 - 0.5} width="1" height="1" fill={colour} />}
          {(kind === "diag4" || kind === "diag8" || kind === "cross") && <path d={`M0 ${step} L${step} 0`} stroke={colour} strokeWidth="1" />}
          {kind === "cross" && <path d={`M0 0 L${step} ${step}`} stroke={colour} strokeWidth="1" />}
        </pattern>
      </defs>
      <rect x="0.5" y="0.5" width="21" height="11" fill={kind === "plain" ? colour : `url(#${id})`}
            stroke={outline ? colour : "none"} strokeDasharray={outline ? "2 2" : undefined} />
    </svg>
  );
}

export default function SweepStrip({ summary, onSelect }: { summary: SweepSummary; onSelect?: (k: number) => void }) {
  const total = summary.liftoff_times;
  const km = summary.closest_approach_per_second.km;
  const norads = summary.closest_approach_per_second.norad_id;
  const lowKm = summary.low_confidence_closest_per_second.km;
  const lowNorads = summary.low_confidence_closest_per_second.norad_id;
  const verdicts = useMemo(() => expandRuns(summary.verdict_runs), [summary]);
  const start = summary.window_utc.start;

  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(800);
  const [range, setRange] = useState<[number, number]>([0, total - 1]);
  const [cursor, setCursor] = useState<number | null>(null);
  const [drag, setDrag] = useState<number | null>(null);

  useEffect(() => setRange([0, total - 1]), [total]);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(Math.max(200, Math.floor(el.clientWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const bins: Bin[] = useMemo(() => binSeconds(km, lowKm, verdicts, range[0], range[1], width), [km, lowKm, verdicts, range, width]);
  const nameOf = (n: number | null) => {
    if (n === null || n === undefined) return "unknown object";
    const o = summary.objects_lookup[String(n)];
    return `${o?.name ?? "NORAD " + n} (NORAD ${n})`;
  };

  const ROW1 = 30, GAP = 6, ROW2 = 16, H = ROW1 + GAP + ROW2;
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(width * dpr);
    c.height = Math.round(H * dpr);
    c.style.width = `${width}px`;
    c.style.height = `${H}px`;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#000000";
    ctx.fillRect(0, 0, c.width, c.height);
    const pats: Record<string, CanvasPattern | null> = {};
    const pat = (kind: PatternKind, colour: string) => (pats[kind + colour] ??= makePattern(ctx, kind, colour, dpr));
    const colW = c.width / bins.length;
    bins.forEach((b, p) => {
      const x = Math.floor(p * colW), w = Math.max(1, Math.ceil((p + 1) * colW) - x);
      const tier = tierOf(b.minKm);
      if (tier) {
        ctx.fillStyle = pat(TIER_PATTERN[tier], TIER_COLOUR[tier]) ?? TIER_COLOUR[tier];
        ctx.fillRect(x, 0, w, ROW1 * dpr);
      } else if (b.verdict === "CANNOT_SCREEN") {
        ctx.fillStyle = pat("dots", CANNOT_COLOUR) ?? CANNOT_COLOUR;
        ctx.fillRect(x, 0, w, ROW1 * dpr);
      } else {
        ctx.fillStyle = NEUTRAL_COLOUR;
        ctx.fillRect(x, 0, w, ROW1 * dpr);
      }
      const lt = tierOf(b.lowMinKm);
      if (lt) {
        ctx.fillStyle = pat(TIER_PATTERN[lt], LOW_CONF_COLOUR) ?? LOW_CONF_COLOUR;
        ctx.fillRect(x, (ROW1 + GAP) * dpr, w, ROW2 * dpr);
      }
    });
    if (cursor !== null && cursor < bins.length) {
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = Math.max(1, dpr);
      const x = Math.floor(cursor * colW) + 0.5;
      ctx.strokeRect(x, 0.5, Math.max(1, colW), H * dpr - 1);
    }
  }, [bins, width, cursor]);

  const binAt = (clientX: number) => {
    const rect = canvas.current?.getBoundingClientRect();
    if (!rect) return null;
    const p = Math.floor(((clientX - rect.left) / rect.width) * bins.length);
    return Math.max(0, Math.min(bins.length - 1, p));
  };
  const current = cursor !== null ? bins[cursor] : null;
  const currentText = current ? describeBin(current, start, nameOf, norads, lowNorads) : null;

  const ticks = 6;
  const tickSeconds = Array.from({ length: ticks + 1 }, (_, i) => range[0] + Math.round(((range[1] - range[0]) * i) / ticks));

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-3">
        <h4 className="text-[11px] uppercase tracking-[0.14em] text-gray-400">{LEGEND_TITLE}</h4>
        <div className="flex items-center gap-2 text-[10.5px] text-gray-400">
          <span className="tabular-nums">
            {range[0] === 0 && range[1] === total - 1 ? `whole window · ${total.toLocaleString()} s` : `zoomed · ${(range[1] - range[0] + 1).toLocaleString()} s`}
          </span>
          {(range[0] !== 0 || range[1] !== total - 1) && (
            <button className="underline underline-offset-2 hover:text-white" onClick={() => { setRange([0, total - 1]); setCursor(null); }}>
              Show whole window
            </button>
          )}
        </div>
      </div>

      <div ref={wrap} className="w-full">
        <canvas
          ref={canvas}
          role="img"
          tabIndex={0}
          aria-label={`${LEGEND_TITLE}. Use the arrow keys to move, Enter to open a liftoff second.`}
          className="block cursor-crosshair outline-none focus-visible:ring-1 focus-visible:ring-white/60 rounded-sm"
          onMouseMove={(e) => setCursor(binAt(e.clientX))}
          onMouseLeave={() => setDrag(null)}
          onMouseDown={(e) => setDrag(binAt(e.clientX))}
          onMouseUp={(e) => {
            const end = binAt(e.clientX);
            if (drag !== null && end !== null && Math.abs(end - drag) >= 3) {
              const a = bins[Math.min(drag, end)], b = bins[Math.max(drag, end)];
              setRange([a.first, b.last]);
              setCursor(null);
            } else if (end !== null) {
              const b = bins[end];
              onSelect?.(b.minIndex ?? b.lowMinIndex ?? b.first);
            }
            setDrag(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setCursor((c) => Math.min(bins.length - 1, (c ?? -1) + 1));
            else if (e.key === "ArrowLeft") setCursor((c) => Math.max(0, (c ?? bins.length) - 1));
            else if (e.key === "Enter" && current) onSelect?.(current.minIndex ?? current.lowMinIndex ?? current.first);
            else return;
            e.preventDefault();
          }}
        />
      </div>

      <div className="flex justify-between text-[10px] text-gray-400 font-mono tabular-nums" aria-hidden="true">
        {tickSeconds.map((s, i) => {
          const iso = secondToIso(start, s);
          return (
            <span key={i} className={i === 0 ? "text-left" : i === ticks ? "text-right" : "text-center"}>
              {formatUtc(iso).slice(11, 16)} UTC<br />
              <span className="text-gray-500">{formatIst(iso).slice(11, 16)} IST</span>
            </span>
          );
        })}
      </div>

      <p className="text-[11px] text-gray-200 min-h-[1.5em] font-mono tabular-nums" aria-live="polite">
        {currentText ?? "Point at the strip (or focus it and use the arrow keys) to read a liftoff second; click to open it; drag to zoom."}
      </p>

      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[10.5px] text-gray-300">
        {(["A", "B", "C"] as Tier[]).map((t) => (
          <li key={t} className="flex items-center gap-1.5"><Swatch kind={TIER_PATTERN[t]} colour={TIER_COLOUR[t]} />{TIER_TEXT[t]}</li>
        ))}
        <li className="flex items-center gap-1.5"><Swatch kind="dots" colour={CANNOT_COLOUR} />{CANNOT_TEXT}</li>
        <li className="flex items-center gap-1.5"><Swatch kind="plain" colour={NEUTRAL_COLOUR} />{CLEAR_TEXT}</li>
      </ul>
      <p className="flex items-center gap-1.5 text-[10.5px] text-gray-400">
        <Swatch kind="diag4" colour={LOW_CONF_COLOUR} />
        Lower row: {LOW_CONF_TEXT}. Same hatch densities by distance.
      </p>
    </div>
  );
}
