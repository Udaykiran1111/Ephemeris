import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { TleHistoryPoint } from "../../api";

/**
 * Element-set history: perigee, apogee and inclination as three single-series
 * mini charts (small multiples, one y-axis each — never a dual axis).
 *
 * Fixes vs the previous charts: real time x-axis (gaps between element sets are
 * visible), y-axis wide enough for its labels, units in titles, straight segments
 * with a marker per element set (no smoothing that invents wiggles), a minimum
 * y-span so catalogue noise is not drawn as drama, a delta readout, a table view,
 * and a window label derived from the data actually returned.
 *
 * Colour: one series per chart, so one colour (categorical slot 1, dark step
 * #3987e5, validated >= 3:1 on the panel surface); identity is the title.
 */

const SERIES = "#3987e5";
const AXIS_INK = "#8a8f98";
const GRID = "rgba(255,255,255,0.06)";
const DAY_MS = 86_400_000;

type Point = { t: number; perigee: number | null; apogee: number | null; inc: number | null; fmt: string };

type Spec = {
  key: "perigee" | "apogee" | "inc";
  title: string;
  unit: string;
  decimals: number;
  minSpan: number; // smallest y-range drawn, so sub-noise changes stay visually small
};

const SPECS: Spec[] = [
  { key: "perigee", title: "Perigee altitude", unit: "km", decimals: 1, minSpan: 5 },
  { key: "apogee", title: "Apogee altitude", unit: "km", decimals: 1, minSpan: 5 },
  { key: "inc", title: "Inclination", unit: "°", decimals: 4, minSpan: 0.01 },
];

function utcDate(t: number): string {
  return new Date(t).toISOString().slice(5, 10); // MM-DD
}

function utcDateTime(t: number): string {
  return new Date(t).toISOString().replace("T", " ").slice(0, 16) + " UTC";
}

function paddedDomain(values: number[], minSpan: number): [number, number] {
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = Math.max(hi - lo, minSpan);
  const mid = (lo + hi) / 2;
  return [mid - span * 0.6, mid + span * 0.6];
}

function fmt(v: number, decimals: number): string {
  const rounded = Number(v.toFixed(decimals));
  return (Object.is(rounded, -0) ? 0 : rounded).toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function signed(v: number, decimals: number): string {
  const r = Number(v.toFixed(decimals));
  if (r === 0) return fmt(0, decimals);
  return (r > 0 ? "+" : "") + fmt(r, decimals);
}

/** One tick per day for long spans; day+hour ticks (no duplicate labels) for short spans. */
function timeTicks(domain: [number, number]): { ticks: number[]; format: (t: number) => string } {
  const span = domain[1] - domain[0];
  if (span >= 4 * DAY_MS) {
    const stepDays = Math.max(1, Math.ceil(span / DAY_MS / 6));
    const start = Math.ceil(domain[0] / DAY_MS) * DAY_MS;
    const ticks: number[] = [];
    for (let t = start; t <= domain[1]; t += stepDays * DAY_MS) ticks.push(t);
    return { ticks, format: utcDate };
  }
  const stepH = span <= DAY_MS ? 6 : 12;
  const stepMs = stepH * 3_600_000;
  const start = Math.ceil(domain[0] / stepMs) * stepMs;
  const ticks: number[] = [];
  for (let t = start; t <= domain[1]; t += stepMs) ticks.push(t);
  return { ticks, format: (t) => new Date(t).toISOString().slice(5, 13).replace("T", " ") + "h" };
}

function TooltipBody({ active, payload, spec }: { active?: boolean; payload?: any[]; spec: Spec }) {
  if (!active || !payload?.length) return null;
  const p: Point = payload[0].payload;
  const v = p[spec.key];
  return (
    <div className="rounded-md border border-white/15 bg-[#0b0d12]/95 px-2 py-1.5 text-[10px] font-mono text-gray-200 shadow-lg">
      <div className="text-gray-400">{utcDateTime(p.t)}</div>
      <div>
        {spec.title}: <span className="text-white">{v == null ? "n/a" : `${fmt(v, spec.decimals)} ${spec.unit}`}</span>
      </div>
      <div className="text-gray-500">element set: {p.fmt}</div>
    </div>
  );
}

function MiniChart({ data, spec, domainX }: { data: Point[]; spec: Spec; domainX: [number, number] }) {
  const values = data.map((d) => d[spec.key]).filter((v): v is number => v != null);
  if (values.length < 2) {
    return (
      <div className="text-[10px] text-gray-500 py-2">
        {spec.title}: fewer than two element sets with a value — nothing to plot.
      </div>
    );
  }
  const domainY = paddedDomain(values, spec.minSpan);
  const delta = values[values.length - 1] - values[0];
  const tickDecimals = spec.key === "inc" ? 3 : 0;
  return (
    <figure className="m-0">
      <figcaption className="flex items-baseline justify-between text-[10px] mb-1">
        <span className="text-gray-300">
          {spec.title} <span className="text-gray-500">({spec.unit})</span>
        </span>
        <span className="font-mono text-gray-400" title="Last element set minus first in this window">
          Δ {signed(delta, spec.decimals)} {spec.unit}
        </span>
      </figcaption>
      <div style={{ height: 96 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={domainX}
              ticks={timeTicks(domainX).ticks}
              tickFormatter={timeTicks(domainX).format}
              tick={{ fontSize: 9, fill: AXIS_INK }}
              tickLine={false}
              axisLine={{ stroke: "rgba(255,255,255,0.15)" }}
              minTickGap={24}
              height={18}
            />
            <YAxis
              domain={domainY}
              width={58}
              tickCount={3}
              tickFormatter={(v: number) => fmt(v, tickDecimals)}
              tick={{ fontSize: 9, fill: AXIS_INK }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              content={<TooltipBody spec={spec} />}
              cursor={{ stroke: "rgba(255,255,255,0.35)", strokeWidth: 1 }}
              isAnimationActive={false}
            />
            <Line
              type="linear"
              dataKey={spec.key}
              stroke={SERIES}
              strokeWidth={2}
              dot={{ r: 4, fill: SERIES, stroke: "#0b0d12", strokeWidth: 2 }}
              activeDot={{ r: 5, fill: SERIES, stroke: "#0b0d12", strokeWidth: 2 }}
              connectNulls={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

export default function ElementHistoryCharts({ history, requestedDays = 30 }: { history: TleHistoryPoint[]; requestedDays?: number }) {
  const [showTable, setShowTable] = useState(false);

  const data: Point[] = useMemo(
    () =>
      history
        .map((h) => ({
          t: Date.parse(h.epoch),
          perigee: h.perigee_km,
          apogee: h.apogee_km,
          inc: h.inclination_deg,
          fmt: h.element_format || "TLE",
        }))
        .filter((p) => Number.isFinite(p.t))
        .sort((a, b) => a.t - b.t),
    [history]
  );

  if (data.length < 2) {
    return (
      <div className="text-[10px] text-gray-500 border-t border-white/10 pt-3">
        Element-set history: fewer than two element sets available — no trend to plot.
      </div>
    );
  }

  const first = data[0].t;
  const last = data[data.length - 1].t;
  const spanDays = (Date.now() - first) / DAY_MS;
  // Honest window label: the endpoint falls back to the latest 50 sets when the window is empty.
  const windowLabel =
    spanDays <= requestedDays + 0.5
      ? `last ${requestedDays} days · ${data.length} element sets`
      : `latest ${data.length} element sets · ${utcDate(first)} to ${utcDate(last)} (none in the last ${requestedDays} days)`;
  const pad = Math.max((last - first) * 0.03, 3_600_000);
  const domainX: [number, number] = [first - pad, last + pad];

  return (
    <section className="border-t border-white/10 pt-3 space-y-3" aria-label="Element-set history">
      <div className="flex items-center justify-between">
        <div className="text-[10px] text-gray-400">
          Element-set history <span className="text-gray-500">— {windowLabel}</span>
        </div>
        <button
          onClick={() => setShowTable((s) => !s)}
          className="text-[10px] text-gray-400 hover:text-white underline-offset-2 hover:underline"
          aria-pressed={showTable}
        >
          {showTable ? "Charts" : "Table"}
        </button>
      </div>

      {showTable ? (
        <div className="max-h-56 overflow-auto">
          <table className="w-full text-[10px] font-mono text-gray-300">
            <thead className="text-gray-500 sticky top-0 bg-[#0b0d12]">
              <tr>
                <th className="text-left font-normal py-1">Epoch (UTC)</th>
                <th className="text-right font-normal">Perigee km</th>
                <th className="text-right font-normal">Apogee km</th>
                <th className="text-right font-normal">Incl. °</th>
                <th className="text-right font-normal">Fmt</th>
              </tr>
            </thead>
            <tbody>
              {data.map((p) => (
                <tr key={p.t} className="border-t border-white/5">
                  <td className="py-0.5">{utcDateTime(p.t)}</td>
                  <td className="text-right">{p.perigee == null ? "—" : fmt(p.perigee, 1)}</td>
                  <td className="text-right">{p.apogee == null ? "—" : fmt(p.apogee, 1)}</td>
                  <td className="text-right">{p.inc == null ? "—" : fmt(p.inc, 4)}</td>
                  <td className="text-right">{p.fmt}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        SPECS.map((spec) => <MiniChart key={spec.key} data={data} spec={spec} domainX={domainX} />)
      )}

      <p className="text-[9px] text-gray-500 leading-snug">
        Values are mean-element estimates derived from each published element set (TLE/OMM), not measurements.
        Minimum y-range: 5 km / 0.01° so catalogue noise is not exaggerated.
      </p>
    </section>
  );
}
