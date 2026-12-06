import { useEffect, useState } from "react";
import { Alert, AlertMonitorStatus, CatalogEntity, EntityOrbitDetails, fetchAlertMonitorStatus, fetchRecentAlerts, LivePosition } from "../../api";
import JourneyPanel from "../JourneyPanel";
import AssistantPanel from "../AssistantPanel";
import DataSourcesPanel from "./DataSourcesPanel";
import { screeningPill } from "../../lib/alertWording";
import { OBJECT_COLORS, OBJECT_TYPE_LABEL, ObjectType, WHITE_DOT_OUTLINE, objectColor } from "../../lib/objectColors";
import { ageText } from "../../lib/globalFilters";
import { PANEL } from "./glass";
import { RailView } from "./IconRail";

const RULE_LABEL: Record<string, string> = {
  conjunction_risk: "Conjunction",
  co_orbital_proximity: "Co-orbital proximity",
  orbit_decay_anomaly: "Orbit decay",
  maneuver_detected: "Maneuver (experimental)",
};

const SEVERITY_STYLE: Record<string, string> = {
  critical: "text-[#e66767]",
  high: "text-[#ec835a]",
};

function Header({ title, onClose, children }: { title: string; onClose: () => void; children?: React.ReactNode }) {
  return (
    <header className="flex items-start justify-between gap-3 px-4 pt-3.5 pb-2.5 border-b border-white/10">
      <div className="min-w-0">
        <h2 className="text-[13px] font-semibold text-white truncate">{title}</h2>
        {children}
      </div>
      <button
        onClick={onClose}
        aria-label="Close side panel"
        className="w-6 h-6 grid place-items-center rounded-md text-gray-400 hover:text-white hover:bg-white/10 shrink-0"
      >
        <svg width="11" height="11" viewBox="0 0 12 12" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
          <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
        </svg>
      </button>
    </header>
  );
}

function AlertsView({ nameFor, onOpen }: { nameFor: (id: number) => string | null; onOpen: (entityId: number) => void }) {
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let alive = true;
    fetchRecentAlerts(24 * 14, { minSeverity: "high" })
      .then((a) => alive && setAlerts(a))
      .catch(() => alive && setError(true));
    return () => {
      alive = false;
    };
  }, []);

  if (error) return <p className="px-4 py-3 text-[11px] text-gray-400">Alerts unavailable (sign-in may be required).</p>;
  if (!alerts) return <p className="px-4 py-3 text-[11px] text-gray-500">Loading…</p>;
  if (alerts.length === 0)
    return (
      <p className="px-4 py-3 text-[11px] text-gray-400 leading-relaxed">
        No Critical or High alerts in the last 14 days. Alerts are only written while the monitors run; the Alerts tab
        shows older alerts and their status.
      </p>
    );
  return (
    <ul className="px-2 py-2 space-y-0.5">
      {alerts.slice(0, 40).map((a) => (
        <li key={a.id}>
          <button
            onClick={() => onOpen(a.entity_id)}
            className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-white/[0.06]"
          >
            <div className="flex items-center gap-2 text-[11px]">
              <span className={`font-semibold uppercase text-[10px] ${SEVERITY_STYLE[a.severity ?? ""] ?? "text-gray-300"}`}>
                ■ {a.severity}
              </span>
              <span className="text-gray-200">{RULE_LABEL[a.rule] ?? a.rule}</span>
              {screeningPill(a) && (
                <span className="px-1.5 rounded-full border border-white/15 text-[9.5px] text-gray-300">{screeningPill(a)}</span>
              )}
              <span className="ml-auto text-[10px] text-gray-500 font-mono">
                {new Date(a.created_at).toISOString().slice(5, 16).replace("T", " ")}
              </span>
            </div>
            <div className="text-[10.5px] text-gray-400 truncate">
              {nameFor(a.entity_id) ?? `entity #${a.entity_id}`}
              {a.related_entity_id != null && ` ↔ ${nameFor(a.related_entity_id) ?? `#${a.related_entity_id}`}`}
            </div>
          </button>
        </li>
      ))}
    </ul>
  );
}

/**
 * Alert status for the selected object. Never the bare word "clear": with the alert monitors inactive,
 * "no open alerts" says nothing about safety, so the state of the monitors is always part of the label.
 * Pure; unit-tested via the build (exported for reuse).
 */
export function objectAlertLabel(openAlerts: number | null, monitor: AlertMonitorStatus | null): string | null {
  if (openAlerts == null) return null;
  const off = monitor == null ? " (monitor status unknown)" : monitor.inactive ? " (monitors off)" : "";
  if (openAlerts === 0) return `no open alerts${off}`;
  return `${openAlerts.toLocaleString()} open alert${openAlerts === 1 ? "" : "s"}${off}`;
}

const FRESH_DAYS = 3;     // same as /catalog/counts current_element_max_age_days

/**
 * Object inspector (UI Batch 2): what the selected object is and how old its element set is.
 * Distances only; Ephemeris never shows a collision probability.
 */
function Inspector({ entity, details }: { entity: CatalogEntity; details: EntityOrbitDetails | null }) {
  const type = (entity.object_type as ObjectType) || "unknown";
  const colour = objectColor(type);
  const ageDays = details ? details.tle_age_hours / 24 : null;
  const stale = ageDays != null && ageDays >= FRESH_DAYS;
  const rows: [string, string][] = details
    ? [
        ["Element-set epoch", `${details.tle_epoch.slice(0, 19).replace("T", " ")} UTC`],
        ["Epoch age", `${ageText(ageDays)}${stale ? ` · stale (≥ ${FRESH_DAYS} d)` : " · fresh"}`],
        ["Element-set source", details.element_source?.label ?? details.provenance_data_source],
        ["SATCAT fields", details.satcat_source ? `our SATCAT copy${details.satcat_source.fetched_at ? `, loaded ${details.satcat_source.fetched_at.slice(0, 10)}` : ""}` : "not available"],
        ["COSPAR ID", details.cospar_id],
        ["Orbit", `${details.orbit_class} · ${Math.round(details.perigee_km).toLocaleString()} × ${Math.round(details.apogee_km).toLocaleString()} km · ${details.inclination_deg.toFixed(1)}°`],
      ]
    : [];
  return (
    <section aria-label="Object inspector" data-testid="object-inspector" className="mb-3 rounded-xl border border-white/10 bg-white/[0.03] p-3">
      <div className="flex items-center gap-2 text-[11.5px] text-gray-200">
        <span aria-hidden="true" className="inline-block w-2.5 h-2.5 rounded-full"
              style={{ background: colour, boxShadow: colour === OBJECT_COLORS.payload ? WHITE_DOT_OUTLINE.css : undefined }} />
        <span>{OBJECT_TYPE_LABEL[type] ?? type}</span>
        <span className="text-gray-500 font-mono tabular-nums">NORAD #{entity.norad_id}</span>
      </div>
      {details ? (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[10.5px]">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-gray-500">{k}</dt>
              <dd className={`text-gray-200 tabular-nums ${k === "Epoch age" && stale ? "text-amber-200" : ""}`}>{v}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-2 text-[10.5px] text-gray-500">Element-set details not available for this object.</p>
      )}
    </section>
  );
}

function useAlertMonitor(): AlertMonitorStatus | null {
  const [m, setM] = useState<AlertMonitorStatus | null>(null);
  useEffect(() => {
    let live = true;
    fetchAlertMonitorStatus().then((x) => live && setM(x)).catch(() => live && setM(null));
    return () => {
      live = false;
    };
  }, []);
  return m;
}

export default function SidePanel({
  view,
  onClose,
  selected,
  details = null,
  isOwnerScope = false,
  onClearSelection,
  nameFor,
  onOpenEntity,
  isGuest,
  bottomClass = "bottom-[132px]",
}: {
  view: RailView;
  onClose: () => void;
  selected: { entity: CatalogEntity; position: LivePosition | null } | null;
  details?: EntityOrbitDetails | null;
  isOwnerScope?: boolean;
  onClearSelection: () => void;
  nameFor: (id: number) => string | null;
  onOpenEntity: (entityId: number) => void;
  isGuest: boolean;
  bottomClass?: string;
}) {
  const monitor = useAlertMonitor();
  const [openAlerts, setOpenAlerts] = useState<number | null>(null);
  const selectedId = selected?.entity.id ?? null;
  useEffect(() => setOpenAlerts(null), [selectedId]);
  const alertLabel = objectAlertLabel(openAlerts, monitor);
  return (
    <aside
      aria-label="Side panel"
      className={`${PANEL} absolute right-[72px] top-[84px] ${bottomClass} w-[360px] z-20 flex flex-col overflow-hidden`}
    >
      {view === "object" &&
        (selected ? (
          <>
            <Header title={selected.entity.name} onClose={onClose}>
              <p className="text-[10.5px] text-gray-400 font-mono mt-0.5">
                NORAD #{selected.entity.norad_id} · {selected.entity.object_type.replace("_", " ")}
                {alertLabel && (
                  <span data-testid="object-alert-status" className="ml-2 text-gray-300">
                    · {alertLabel}
                  </span>
                )}
                <button
                  onClick={onClearSelection}
                  aria-label="Deselect object"
                  className="ml-2 text-gray-500 hover:text-white underline-offset-2 hover:underline"
                >
                  deselect
                </button>
              </p>
            </Header>
            <div className="flex-1 min-h-0 overflow-y-auto panel-scroll px-4 py-3">
              <Inspector entity={selected.entity} details={details && details.norad_id === selected.entity.norad_id ? details : null} />
              {selected.position ? (
                <JourneyPanel entityId={selected.entity.id} onOpenAlertCount={setOpenAlerts} />
              ) : (
                <p className="text-[11px] text-amber-100/80 leading-relaxed">
                  This catalogue object has no valid current orbital state, so it is not plotted.
                </p>
              )}
            </div>
          </>
        ) : (
          <>
            <Header title="Object details" onClose={onClose} />
            <p className="px-4 py-4 text-[11.5px] text-gray-400 leading-relaxed">
              No object selected. Search in the Objects panel or click a point on the globe.
            </p>
          </>
        ))}

      {view === "alerts" && (
        <>
          <Header title="Critical and High alerts" onClose={onClose}>
            <p className="text-[10.5px] text-gray-500 mt-0.5">Last 14 days · TLE-based screening, not operational</p>
          </Header>
          <div className="flex-1 min-h-0 overflow-y-auto panel-scroll">
            {isGuest ? (
              <p className="px-4 py-3 text-[11px] text-gray-400">Sign in to view alerts.</p>
            ) : (
              <AlertsView nameFor={nameFor} onOpen={onOpenEntity} />
            )}
          </div>
        </>
      )}

      {view === "sources" && (
        <>
          <Header title="Data sources" onClose={onClose}>
            <p className="text-[10.5px] text-gray-500 mt-0.5">Where every number on this page comes from</p>
          </Header>
          <div className="flex-1 min-h-0 overflow-y-auto panel-scroll px-4 py-3">
            <DataSourcesPanel isOwnerScope={isOwnerScope} />
          </div>
        </>
      )}

      {view === "assistant" && (
        <>
          <Header title="Assistant" onClose={onClose}>
            <p className="text-[10.5px] text-gray-500 mt-0.5">Answers only from Ephemeris records; otherwise "Not found".</p>
          </Header>
          <div className="flex-1 min-h-0 px-3 py-3">
            {isGuest ? (
              <p className="text-[11px] text-gray-400">Sign in to use the assistant.</p>
            ) : (
              <AssistantPanel
                bare
                heightClass="h-full"
                suggestions={
                  selected
                    ? [
                        `Status of NORAD ${selected.entity.norad_id}`,
                        `Open alerts for NORAD ${selected.entity.norad_id}`,
                        `Latest element set for NORAD ${selected.entity.norad_id}`,
                      ]
                    : ["Any active alerts?", "ISS status", "Recent maneuvers"]
                }
              />
            )}
          </div>
        </>
      )}
    </aside>
  );
}
