import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Globe from "../components/Globe";
import JourneyPanel from "../components/JourneyPanel";
import AlertsPanel from "../components/AlertsPanel";
import CasesPanel from "../components/CasesPanel";
import AiFullLayout from "../components/AiFullLayout";
import LaunchPlanPanel from "../components/LaunchPlanPanel";
import StatusFooter from "../components/StatusFooter";
import ObjectsPanel from "../components/shell/ObjectsPanel";
import IconRail, { RailView } from "../components/shell/IconRail";
import SidePanel from "../components/shell/SidePanel";
import TimeScrubberPlaceholder from "../components/shell/TimeScrubberPlaceholder";
import {
  fetchBulkPositions,
  LivePosition,
  fetchOrbitDetails,
  EntityOrbitDetails,
  fetchEntityStats,
  fetchCatalogEntities,
  fetchEntity,
  CatalogEntity,
  CatalogFilterTier,
} from "../api";

type SelectedCatalogObject = {
  entity: CatalogEntity;
  position: LivePosition | null;
};

function catalogEntityFromPosition(position: LivePosition): CatalogEntity {
  return {
    id: position.entity_id,
    norad_id: position.norad_id,
    name: position.name,
    object_type: position.object_type,
    country: null,
    launch_date: null,
    first_seen: "",
    last_seen: "",
    ops_status_code: null,
    satcat_object_type: null,
    decay_date: null,
  };
}

function matchesCatalogueQuery(entity: CatalogEntity, query: string) {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return false;
  return entity.norad_id.toString() === normalized
    || entity.name.toLowerCase().includes(normalized)
    || entity.satcat_object_type?.toLowerCase().includes(normalized) === true;
}

export default function Dashboard({ isGuest: propIsGuest }: { isGuest?: boolean }) {
  const token = localStorage.getItem("ephemeris_token");
  const isGuest = propIsGuest !== undefined ? propIsGuest : !token;

  // Active navigation tab (left sidebar)
  // Options: 'global', 'alerts', 'cases', 'data_ai', 'plan'
  const [activeTab, setActiveTab] = useState<"global" | "alerts" | "cases" | "data_ai" | "plan">("global");
  const [railView, setRailView] = useState<RailView>("object");
  const [railOpen, setRailOpen] = useState(false);
  const [trajectoryPoints, setTrajectoryPoints] = useState<{ t_sec: number; pos_eci: [number, number, number]; alt_km: number }[] | null>(null);

  // Selected space entity
  const [selectedObject, setSelectedObject] = useState<SelectedCatalogObject | null>(null);
  const [selectedOrbitDetails, setSelectedOrbitDetails] = useState<EntityOrbitDetails | null>(null);

  // Catalog Filter Tier state (Tier 1: active, Tier 2: in_orbit, Tier 3: all)
  const [catalogTier, setCatalogTier] = useState<CatalogFilterTier>("active");

  useEffect(() => {
    if (!selectedObject) {
      setSelectedOrbitDetails(null);
      return;
    }
    fetchOrbitDetails(selectedObject.entity.id)
      .then((data) => setSelectedOrbitDetails(data))
      .catch((err) => {
        // A catalogue record without a usable TLE remains selected; details are
        // supplementary and must not clear that stable selection.
        console.info("Orbital detail unavailable for selected catalogue record", err);
        setSelectedOrbitDetails(null);
      });
  }, [selectedObject?.entity.id]);

  // Search filter
  const [searchQuery, setSearchQuery] = useState("");
  const [allPositions, setAllPositions] = useState<LivePosition[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [searchPositions, setSearchPositions] = useState<LivePosition[]>([]);
  const [catalogue, setCatalogue] = useState<CatalogEntity[]>([]);

  // Stats fetched directly from database summary for accuracy
  const [stats, setStats] = useState({
    total: 0,
    in_orbit: 0,
    active: 0,
    payloads: 0,
    debris: 0,
    rockets: 0,
    with_current: 0,
    without_current: 0,
  });


  const selectCatalogObject = (entity: CatalogEntity, position: LivePosition | null = null) => {
    setSelectedObject({ entity, position });
    setRailView("object");
    setRailOpen(true);
  };

  const selectPosition = (position: LivePosition | null) => {
    if (!position) return;
    selectCatalogObject(catalogue.find((entity) => entity.id === position.entity_id) || catalogEntityFromPosition(position), position);
  };

  const selectEntityById = async (entityId: number) => {
    const inScene = allPositions.find((position) => position.entity_id === entityId)
      || searchPositions.find((position) => position.entity_id === entityId);
    const knownEntity = catalogue.find((entity) => entity.id === entityId);
    if (knownEntity && inScene) {
      selectCatalogObject(knownEntity, inScene);
      return;
    }

    try {
      const entity = knownEntity || await fetchEntity(entityId);
      if (!knownEntity) {
        setCatalogue((previous) => previous.some((item) => item.id === entity.id) ? previous : [...previous, entity]);
      }
      const [position] = await fetchBulkPositions(undefined, 1, String(entity.norad_id), "all");
      selectCatalogObject(entity, position && position.entity_id === entity.id ? position : null);
    } catch (error) {
      console.error("Unable to resolve alert or case entity", error);
    }
  };


  // The canonical metadata layer is intentionally separate from rendered
  // positions: records without a current TLE remain discoverable and selectable.
  useEffect(() => {
    const controller = new AbortController();
    fetchCatalogEntities("all", 5000, controller.signal)
      .then(setCatalogue)
      .catch((error) => {
        if (error.name !== "AbortError") console.error("Catalogue metadata fetch failed", error);
      });
    return () => controller.abort();
  }, []);

  // Local in-memory frontend cache for zero-latency tier toggling
  const tierCacheRef = useRef<
    Map<
      CatalogFilterTier,
      {
        stats: { total: number; in_orbit: number; active: number; payloads: number; debris: number; rockets: number; with_current: number; without_current: number };
        positions: LivePosition[];
        timestamp: number;
      }
    >
  >(new Map());

  // Unified AbortController & in-flight guard for tier fetching
  const tierAbortControllerRef = useRef<AbortController | null>(null);
  const isTierFetchingRef = useRef<boolean>(false);

  const handleTierChange = (tier: CatalogFilterTier) => {
    setCatalogTier(tier);
  };

  // Unified fetch pipeline for catalogTier (stats + positions + local cache)
  useEffect(() => {
    let isSubscribed = true;

    const fetchTierData = async (tier: CatalogFilterTier, forceRefresh = false) => {
      const now = Date.now();
      const cached = tierCacheRef.current.get(tier);

      if (cached) {
        setStats(cached.stats);
        setAllPositions(cached.positions);

        // If local cache entry is fresh (< 2 mins / 120,000 ms) and not forced, bypass network call!
        if (!forceRefresh && now - cached.timestamp < 120000) {
          return;
        }
      }

      // Abort any previous in-flight tier request
      if (tierAbortControllerRef.current) {
        tierAbortControllerRef.current.abort();
      }
      const controller = new AbortController();
      tierAbortControllerRef.current = controller;
      isTierFetchingRef.current = true;

      try {
        const [statsData, positionsData] = await Promise.all([
          fetchEntityStats(tier, controller.signal),
          fetchBulkPositions(undefined, 20000, undefined, tier, controller.signal),
        ]);

        if (!isSubscribed) return;

        const newStats = {
          total: statsData.total_entities || 0,
          in_orbit: statsData.in_orbit_entities || 0,
          active: statsData.active_entities || 0,
          payloads: (statsData.by_type || {}).payload || 0,
          debris: (statsData.by_type || {}).debris || 0,
          rockets: (statsData.by_type || {}).rocket_body || 0,
          with_current: statsData.with_current_elements || 0,
          without_current: statsData.without_current_elements || 0,
        };

        setStats(newStats);
        setAllPositions(positionsData);

        // Update local frontend cache
        tierCacheRef.current.set(tier, {
          stats: newStats,
          positions: positionsData,
          timestamp: Date.now(),
        });
      } catch (err: any) {
        if (err.name !== "AbortError") {
          console.error("Tier data fetching failed", err);
        }
      } finally {
        if (tierAbortControllerRef.current === controller) {
          isTierFetchingRef.current = false;
          tierAbortControllerRef.current = null;
        }
      }
    };

    fetchTierData(catalogTier);

    // Unified 12s polling interval
    const interval = setInterval(() => {
      if (!isTierFetchingRef.current) {
        fetchTierData(catalogTier);
      }
    }, 12000);

    return () => {
      isSubscribed = false;
      if (tierAbortControllerRef.current) {
        tierAbortControllerRef.current.abort();
        tierAbortControllerRef.current = null;
      }
      isTierFetchingRef.current = false;
      clearInterval(interval);
    };
  }, [catalogTier]);

  // Fetch search results on search query change with a slight debounce
  useEffect(() => {
    if (!searchQuery.trim()) {
      setSearchPositions([]);
      setLoadingList(false);
      return;
    }
    setLoadingList(true);
    const delayDebounce = setTimeout(() => {
      // Search is catalogue-wide and must not inherit the visible scene tier.
      fetchBulkPositions(undefined, 100, searchQuery.trim(), "all")
        .then((data) => {
          setSearchPositions(data);
        })
        .catch((err) => console.error(err))
        .finally(() => setLoadingList(false));
    }, 150);
    return () => clearTimeout(delayDebounce);
  }, [searchQuery]);

  const searchResults = useMemo(() => {
    const positionById = new Map(searchPositions.map((position) => [position.entity_id, position]));
    const records = new Map<number, CatalogEntity>();
    searchPositions.forEach((position) => records.set(position.entity_id, catalogEntityFromPosition(position)));
    if (searchQuery.trim()) {
      catalogue.filter((entity) => matchesCatalogueQuery(entity, searchQuery)).forEach((entity) => records.set(entity.id, entity));
    }
    return Array.from(records.values()).slice(0, 100).map((entity) => ({ entity, position: positionById.get(entity.id) || null }));
  }, [catalogue, searchPositions, searchQuery]);

  // Visual tier data never depends on search state. A selected object outside
  // the tier is added as an overlay rather than changing the active filter.
  const renderedPositions = useMemo(() => {
    const selectedPosition = selectedObject?.position;
    if (!selectedPosition || allPositions.some((position) => position.entity_id === selectedPosition.entity_id)) {
      return allPositions;
    }
    return [...allPositions, selectedPosition];
  }, [allPositions, selectedObject]);

  const nameById = useMemo(() => {
    const m = new Map<number, string>();
    catalogue.forEach((e) => m.set(e.id, e.name));
    allPositions.forEach((p) => m.set(p.entity_id, p.name));
    return m;
  }, [catalogue, allPositions]);
  const nameFor = (id: number) => nameById.get(id) ?? null;

  const latestComputedAt = useMemo(() => {
    let best: string | null = null;
    for (const p of allPositions) if (p.computed_at && (!best || p.computed_at > best)) best = p.computed_at;
    return best;
  }, [allPositions]);

  const handleLogout = () => {
    localStorage.removeItem("ephemeris_token");
    localStorage.removeItem("ephemeris_role");
    window.location.href = "/";
  };

  const TABS: { id: typeof activeTab; label: string }[] = [
    { id: "global", label: "Global" },
    { id: "alerts", label: "Alerts" },
    { id: "cases", label: "Cases" },
    { id: "data_ai", label: "Data & AI" },
    { id: "plan", label: "Plan" },
  ];

  return (
    <div className="h-screen w-screen bg-black p-2.5 text-gray-300 overflow-hidden" style={{ fontFamily: "var(--font-body)" }}>
      {/* Rounded outer frame; the globe fills it edge to edge. */}
      <div
        className="relative h-full w-full rounded-[28px] border border-white/10 overflow-hidden"
        style={{ background: "radial-gradient(ellipse at 50% 45%, #0a1220 0%, #04060b 55%, #010204 100%)" }}
      >
        <Globe
          selectedEntity={selectedObject?.position}
          selectedEntityId={selectedObject?.entity.id}
          onSelectEntity={selectPosition}
          orbitEllipse={selectedOrbitDetails?.orbit_ellipse}
          trajectoryPoints={trajectoryPoints || undefined}
          positions={renderedPositions}
        />

        {/* Top-left: own mark and data-scope label */}
        <div className="absolute left-6 top-5 z-30 flex items-center gap-3 select-none">
          <Link to="/" className="flex items-center gap-2 hover:opacity-85" aria-label="Ephemeris home">
            <img src="/logo2-mark.png" alt="" className="h-4 w-auto object-contain" />
            <img src="/name1.png" alt="Ephemeris" className="h-4 w-auto max-w-[130px] object-contain" />
          </Link>
          <span className="text-[9.5px] uppercase tracking-[0.18em] text-emerald-400/80">Public orbital data only</span>
        </div>

        {/* Top-centre tab bar */}
        {!isGuest && (
          <nav
            aria-label="Workspace"
            className="absolute left-1/2 -translate-x-1/2 top-0 z-30 flex items-center gap-1 px-2 pt-1.5 pb-1.5 rounded-b-2xl bg-[#0c1018]/80 backdrop-blur-xl border border-t-0 border-white/[0.09] shadow-[0_10px_40px_rgba(0,0,0,0.5)]"
          >
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id)}
                aria-current={activeTab === t.id ? "page" : undefined}
                className={`px-4 py-1.5 rounded-xl text-[12.5px] transition-colors ${
                  activeTab === t.id ? "bg-white/12 text-white font-semibold" : "text-gray-400 hover:text-white hover:bg-white/[0.06]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        )}

        {/* Top-right: session */}
        <div className="absolute right-6 top-5 z-30">
          {isGuest ? (
            <Link to="/login" className="text-[11px] font-semibold tracking-wider px-3 py-1.5 rounded-lg bg-[#c23b3b] text-white hover:bg-[#a61c28]">
              Analyst sign-in
            </Link>
          ) : (
            <button onClick={handleLogout} className="text-[11px] uppercase tracking-widest text-gray-400 hover:text-red-300">
              Disconnect
            </button>
          )}
        </div>

        {/* GLOBAL: floating panels over the full-bleed globe */}
        {activeTab === "global" && (
          <>
            <ObjectsPanel
              tier={catalogTier}
              onTierChange={handleTierChange}
              stats={stats}
              plotted={renderedPositions.length}
              query={searchQuery}
              onQueryChange={setSearchQuery}
              results={searchResults}
              searching={loadingList}
              selectedId={selectedObject?.entity.id ?? null}
              onSelect={(entity, position) => selectCatalogObject(entity, position)}
              isGuest={isGuest}
            />
            <IconRail
              view={railView}
              open={railOpen}
              disabled={isGuest ? ["alerts", "assistant", "plan"] : ["plan"]}
              onSelect={(v) => {
                if (railOpen && v === railView) setRailOpen(false);
                else {
                  setRailView(v);
                  setRailOpen(true);
                }
              }}
            />
            {railOpen && (
              <SidePanel
                view={railView}
                onClose={() => setRailOpen(false)}
                selected={selectedObject}
                onClearSelection={() => setSelectedObject(null)}
                nameFor={nameFor}
                onOpenEntity={(id) => {
                  selectEntityById(id);
                  setRailView("object");
                }}
                isGuest={isGuest}
              />
            )}
            <TimeScrubberPlaceholder computedAt={latestComputedAt} />
          </>
        )}

        {/* ALERTS / CASES: previous layout (the shell is applied after review of the Global tab) */}
        {(activeTab === "alerts" || activeTab === "cases") && (
          <>
            <aside className="absolute left-0 top-[52px] bottom-9 w-[360px] z-20 border-r border-white/10 bg-[#080808]/95 p-6 overflow-y-auto no-scrollbar">
              {activeTab === "alerts" && <AlertsPanel onAlertClick={selectEntityById} />}
              {activeTab === "cases" && <CasesPanel onEntitySelect={selectEntityById} />}
            </aside>
            <aside className="absolute right-0 top-[52px] bottom-9 w-[360px] z-20 border-l border-white/10 bg-[#080808]/95 p-6 overflow-y-auto no-scrollbar font-mono">
              {selectedObject ? (
                <div className="space-y-4">
                  <div className="border-b border-white/10 pb-2">
                    <h3 className="text-white text-base font-bold leading-tight">{selectedObject.entity.name}</h3>
                    <p className="text-[10px] text-gray-500 mt-1 uppercase">
                      NORAD #{selectedObject.entity.norad_id} {"\u00b7"} {selectedObject.entity.object_type}
                    </p>
                  </div>
                  {selectedObject.position ? (
                    <JourneyPanel entityId={selectedObject.entity.id} />
                  ) : (
                    <div className="text-[10px] text-amber-100/80">No valid current orbital state is available to plot.</div>
                  )}
                  <button
                    onClick={() => setSelectedObject(null)}
                    className="w-full border border-white/20 text-gray-400 hover:text-white py-2 uppercase text-[10px]"
                  >
                    Clear selection
                  </button>
                </div>
              ) : (
                <p className="text-[11px] text-gray-500 text-center mt-10">Select an alert or case-linked object to inspect it.</p>
              )}
            </aside>
          </>
        )}

        {/* DATA & AI / PLAN: previous full-width layouts (always mounted for state) */}
        <div className="absolute inset-x-0 top-[52px] bottom-9 z-20 bg-[#050505]" style={{ display: activeTab === "data_ai" ? "flex" : "none" }}>
          <AiFullLayout />
        </div>
        <div className="absolute inset-x-0 top-[52px] bottom-9 z-20 bg-[#050505]" style={{ display: activeTab === "plan" ? "flex" : "none" }}>
          <LaunchPlanPanel />
        </div>

        {/* Status line: ingestion status, newest alert, data scope */}
        <div className="absolute inset-x-0 bottom-0 z-30">
          <StatusFooter variant="overlay" />
        </div>
      </div>
    </div>
  );
}
