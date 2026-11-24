import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Globe from "../components/Globe";
import JourneyPanel from "../components/JourneyPanel";
import AlertsPanel from "../components/AlertsPanel";
import CasesPanel from "../components/CasesPanel";
import AiFullLayout from "../components/AiFullLayout";
import LaunchPlanPanel from "../components/LaunchPlanPanel";
import {
  fetchBulkPositions,
  LivePosition,
  fetchOrbitDetails,
  EntityOrbitDetails,
  fetchSystemLogs,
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

  const [logs, setLogs] = useState<string[]>([]);

  const selectCatalogObject = (entity: CatalogEntity, position: LivePosition | null = null) => {
    setSelectedObject({ entity, position });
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

  useEffect(() => {
    const updateLogs = () => {
      fetchSystemLogs()
        .then((data) => setLogs(data))
        .catch((err) => console.error("Logs fetch failed", err));
    };
    updateLogs();
    const interval = setInterval(updateLogs, 12000);
    return () => clearInterval(interval);
  }, []);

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

  const handleLogout = () => {
    localStorage.removeItem("ephemeris_token");
    localStorage.removeItem("ephemeris_role");
    window.location.href = "/";
  };

  return (
    <div className="h-screen text-gray-300 flex flex-col overflow-hidden" style={{ background: "var(--bg-void)", fontFamily: "var(--font-body)" }}>

      {/* 1. TOP BANNER */}
      <div className="bg-black text-emerald-400 text-[11px] font-mono font-bold tracking-[0.25em] text-center py-1.5 uppercase z-20 select-none">
        PUBLIC ORBITAL DATA ONLY
      </div>

      {/* 2. MAIN HEADER BAR */}
      <header className="flex justify-between items-center px-6 py-3 border-b border-white/10 bg-black/75 backdrop-blur-md z-10 shrink-0 font-mono">
        <div className="flex items-center gap-6">
          <Link to="/" className="block hover:opacity-85" aria-label="Ephemeris home">
            <span className="flex items-center gap-2">
              <img src="/logo2-mark.png" alt="" className="h-5 w-auto object-contain" />
              <img src="/name1.png" alt="Ephemeris" className="h-5 w-auto max-w-[180px] object-contain" />
            </span>
          </Link>
        </div>

        {/* Tab switch buttons (Only visible to analysts) */}
        {!isGuest && (
          <div className="flex gap-2 text-xs font-bold uppercase tracking-wider">
            <button
              onClick={() => setActiveTab("global")}
              className={`px-3 py-1.5 border transition-all rounded-sm ${activeTab === "global"
                ? "bg-white/10 border-white/40 text-white"
                : "border-transparent text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              GLOBAL WORKSPACE
            </button>
            <button
              onClick={() => setActiveTab("alerts")}
              className={`px-3 py-1.5 border transition-all rounded-sm ${activeTab === "alerts"
                ? "bg-white/10 border-white/40 text-white"
                : "border-transparent text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              OPS ALERTS
            </button>
            <button
              onClick={() => setActiveTab("cases")}
              className={`px-3 py-1.5 border transition-all rounded-sm ${activeTab === "cases"
                ? "bg-white/10 border-white/40 text-white"
                : "border-transparent text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              SITUATIONS // CASES
            </button>
            <button
              onClick={() => setActiveTab("data_ai")}
              className={`px-3 py-1.5 border transition-all rounded-sm ${activeTab === "data_ai"
                ? "bg-white/10 border-white/40 text-white"
                : "border-transparent text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              DATA & AI TOOLING
            </button>
            <button
              onClick={() => setActiveTab("plan")}
              className={`px-3 py-1.5 border transition-all rounded-sm ${activeTab === "plan"
                ? "bg-white/10 border-white/40 text-white font-bold"
                : "border-transparent text-gray-400 hover:text-white hover:bg-white/5"
                }`}
            >
              LAUNCH // PLAN
            </button>
          </div>
        )}

        {/* Auth status buttons */}
        <div className="flex items-center gap-4">
          {isGuest ? (
            <Link
              to="/login"
              className="bg-[#c23b3b] text-white text-[11px] font-bold tracking-widest px-4 py-2 uppercase hover:bg-[#a61c28] transition-colors"
            >
              Analyst Authenticate
            </Link>
          ) : (
            <button
              onClick={handleLogout}
              className="text-[11px] uppercase font-bold tracking-widest text-gray-400 hover:text-red-400 transition-colors"
            >
              Disconnect
            </button>
          )}
        </div>
      </header>

      {/* 3. WORKING WORKSPACE */}
      <main className="flex-grow flex relative overflow-hidden">

        {/* ── DATA & AI TAB: Always-mounted for state persistence ── */}
        <div style={{ display: activeTab === "data_ai" ? "flex" : "none", flex: 1, overflow: "hidden" }}>
          <AiFullLayout />
        </div>

        {/* ── PLAN TAB: Full-width self-contained layout ── */}
        <div style={{ display: activeTab === "plan" ? "flex" : "none", flex: 1, overflow: "hidden" }}>
          <LaunchPlanPanel />
        </div>

        {/* ── NON-AI / NON-PLAN TABS: Standard sidebar + globe + right panel ── */}
        {activeTab !== "data_ai" && activeTab !== "plan" && (
          <>
            {/* LEFT COMPONENT PANEL (Palantir Navigation Sidebar) */}
            <aside className="w-[340px] border-r border-white/10 bg-[#080808]/80 backdrop-blur-md p-6 flex flex-col gap-6 z-10 shadow-2xl overflow-y-auto no-scrollbar shrink-0">

              {/* Renders content conditionally based on activeTab */}
              {activeTab === "global" && (
                <div className="flex flex-col h-full space-y-6 font-mono">

                  {/* TOGGLE VIEW SWITCH */}
                  <div className="bg-black/50 border border-white/10 p-3 rounded-sm space-y-2.5">
                    <div className="flex justify-between items-center text-[10px] font-bold tracking-widest uppercase">
                      <span className="text-gray-400">ORBITAL VIEW</span>
                      <span className="text-emerald-400 font-mono">
                        {catalogTier === "active" ? "ACTIVE PAYLOADS" : "IN-ORBIT OBJECTS"}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-1 bg-black p-1 border border-white/10 rounded-sm text-[10px] font-mono">
                      <button
                        onClick={() => handleTierChange("active")}
                        className={`py-1.5 px-2 font-bold uppercase transition-all rounded-sm text-center ${catalogTier === "active"
                          ? "bg-emerald-950/80 border border-emerald-500/60 text-emerald-300 shadow-sm"
                          : "text-gray-400 hover:text-white hover:bg-white/5 border border-transparent"
                          }`}
                        title="Active operational payloads with usable current orbital state"
                      >
                        Active
                      </button>
                      <button
                        onClick={() => handleTierChange("in_orbit")}
                        className={`py-1.5 px-2 font-bold uppercase transition-all rounded-sm text-center ${catalogTier === "in_orbit"
                          ? "bg-sky-950/80 border border-sky-500/60 text-sky-300 shadow-sm"
                          : "text-gray-400 hover:text-white hover:bg-white/5 border border-transparent"
                          }`}
                        title="Tracked in-orbit objects with usable current orbital state"
                      >
                        In-Orbit
                      </button>
                    </div>
                  </div>

                  {/* STAT CARDS */}
                  <div>
                    <div className="flex justify-between items-center mb-3">
                      <h3 className="text-sm uppercase tracking-[0.15em] text-gray-400 font-bold">
                        {catalogTier === "active" ? "ACTIVE PAYLOADS" : "IN-ORBIT OBJECTS"}
                      </h3>
                      <span className="text-[10px] text-gray-500 font-mono">
                        {/* {catalogTier === "active" ? "16,089 Live Tracks" : "18,766 Live Tracks"} */}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-2 text-[11px]">
                      <div className="bg-white/5 p-3 border border-white/5">
                        <div className="text-gray-400 font-bold uppercase tracking-wider text-[9.5px]">PAYLOADS</div>
                        <div className="text-[22px] font-bold font-mono text-white mt-1">{stats.payloads.toLocaleString()}</div>
                      </div>
                      <div className="bg-white/5 p-3 border border-white/5">
                        <div className="text-gray-400 font-bold uppercase tracking-wider text-[9.5px]">DEBRIS</div>
                        <div className="text-[22px] font-bold font-mono text-red-400 mt-1">{stats.debris.toLocaleString()}</div>
                      </div>
                      <div className="bg-white/5 p-3 border border-white/5">
                        <div className="text-gray-400 font-bold uppercase tracking-wider text-[9.5px]">ROCKETS</div>
                        <div className="text-[22px] font-bold font-mono text-gray-400 mt-1">{stats.rockets.toLocaleString()}</div>
                      </div>
                      <div className="bg-white/5 p-3 border border-white/5 col-span-3 space-y-1.5">
                        <div className="flex justify-between items-center text-xs">
                          <span className="text-gray-400 font-semibold tracking-wider uppercase">
                            {catalogTier === "active" ? "TOTAL ACTIVE COUNT" : "TOTAL IN-ORBIT OBJECTS"}
                          </span>
                          <span className="text-xl font-bold font-mono text-white">
                            {(catalogTier === "active" ? stats.active : stats.in_orbit).toLocaleString()}
                          </span>
                        </div>

                        {/* TLE breakdown under Active mode — live from API */}
                        {catalogTier === "active" && (
                          <div className="text-[10px] text-emerald-400/90 font-mono pt-1.5 border-t border-white/10 flex justify-between items-center">
                            <span title="Newest usable element set at most 3 days old">{stats.with_current.toLocaleString()} with current elements (≤3 d)</span>
                            <span className="text-gray-600">{"\u00b7"}</span>
                            <span className="text-gray-400" title="Element set older than 3 days, or none">{stats.without_current.toLocaleString()} stale or none</span>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Rocket bodies small info box under Active mode */}
                    {catalogTier === "active" && (
                      <div className="mt-2.5 bg-black/40 border border-white/10 px-3 py-2 rounded-sm text-[10px] font-mono text-gray-400 flex justify-between items-center">
                        <span className="uppercase tracking-wider">Rocket bodies currently trackable:</span>
                        <span className="text-gray-200 font-bold">{stats.rockets.toLocaleString()}</span>
                      </div>
                    )}

                    {/* Folded Historical figure info line under In-Orbit mode */}
                    {catalogTier === "in_orbit" && (
                      <div className="mt-2.5 text-[9.5px] font-mono text-gray-500 text-center tracking-wide">
                        Counts from the catalogue-count service (GET /catalog/counts); &quot;current&quot; = element set ≤3 days old.
                      </div>
                    )}
                  </div>

                  {/* SEARCH ENGINE LIST */}
                  <div className="flex-grow flex flex-col min-h-[30vh]">
                    <h3 className="text-base uppercase tracking-[0.2em] text-gray-400 mb-3.5 font-bold">Search Orbital Catalog</h3>
                    <input
                      type="text"
                      placeholder="NORAD ID or name (e.g. ISS)..."
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="bg-black border border-white/10 rounded px-3.5 py-3 text-base text-white placeholder-gray-600 focus:outline-none focus:border-white/30"
                    />

                    {/* Match list */}
                    <div className="flex-grow overflow-y-auto mt-3 space-y-1.5 max-h-[32vh] pr-1 no-scrollbar">
                      {loadingList && searchQuery.length > 0 ? (
                        <div className="text-gray-500 text-center py-4 text-xs font-mono uppercase tracking-widest animate-pulse">searching...</div>
                      ) : searchQuery.length > 0 && searchResults.length === 0 ? (
                        <div className="text-gray-600 text-center py-4 text-xs">No matching objects.</div>
                      ) : (
                        searchResults.map(({ entity, position }) => (
                          <div
                            key={entity.id}
                            onClick={() => selectCatalogObject(entity, position)}
                            className={`p-2.5 border rounded-sm cursor-pointer transition-colors text-[12px] ${selectedObject?.entity.id === entity.id
                              ? "bg-white/5 border-white/30 text-white"
                              : "bg-black/30 border-white/5 text-gray-400 hover:border-white/10"
                              }`}
                          >
                            <div className="font-bold truncate text-[11.5px]">{entity.name}</div>
                            {position?.description && (
                              <div className="text-[10px] text-teal-400 font-mono font-semibold mt-0.5 truncate uppercase">
                                {position.description}
                              </div>
                            )}
                            <div className="text-[10px] text-gray-500 mt-1.5 flex justify-between">
                              <span>NORAD: #{entity.norad_id}</span>
                              <span className="capitalize">{entity.object_type}</span>
                            </div>
                            {!position && <div className="mt-1 text-[9px] uppercase tracking-wide text-amber-300/80">No current plottable state</div>}
                          </div>
                        ))
                      )}
                    </div>
                  </div>

                  {isGuest && (
                    <div className="bg-[#121008] border border-yellow-950 p-4 rounded-sm">
                      <h4 className="text-[#f2ab3b] font-bold text-[11px] uppercase mb-1">Analyst Suite Locked</h4>
                      <p className="text-[10px] text-gray-400 leading-relaxed font-light font-sans">
                        Login is required to analyze orbit decays, track conjunction hazards, run database AI assistant queries, or compile situation reports.
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* Secure Tabs */}
              {activeTab === "alerts" && (
                <AlertsPanel
                  onAlertClick={selectEntityById}
                />
              )}
              {activeTab === "cases" && <CasesPanel onEntitySelect={selectEntityById} />}
            </aside>

            <div className="flex-grow relative h-full">
              <Globe
                selectedEntity={selectedObject?.position}
                selectedEntityId={selectedObject?.entity.id}
                onSelectEntity={selectPosition}
                orbitEllipse={selectedOrbitDetails?.orbit_ellipse}
                trajectoryPoints={trajectoryPoints || undefined}
                positions={renderedPositions}
              />
            </div>

            {/* RIGHT ANALYTICAL TRAY */}
            <aside className="w-[340px] border-l border-white/10 bg-[#080808]/80 backdrop-blur-md p-6 flex flex-col gap-5 z-10 shadow-2xl overflow-y-auto no-scrollbar shrink-0 font-mono">
              {selectedObject ? (
                <div className="space-y-4">
                  {/* Target Details Header */}
                  <div className="border-b border-white/10 pb-2">
                    <div className="text-[10px] text-[#f2ab3b] font-bold tracking-widest uppercase">Target Details</div>
                    <h3 className="text-white text-base font-bold leading-tight mt-1">{selectedObject.entity.name}</h3>
                    <p className="text-[10px] text-gray-500 mt-1 uppercase">
                      NORAD #{selectedObject.entity.norad_id} {"\u00b7"} {selectedObject.entity.object_type}
                    </p>
                  </div>

                  {selectedObject.position ? (
                    <div className="pt-2">
                      <JourneyPanel entityId={selectedObject.entity.id} />
                    </div>
                  ) : (
                    <div className="border border-amber-500/30 bg-amber-950/20 p-3 text-[10px] leading-relaxed text-amber-100/80">
                      This catalogue object is retained as the current selection, but no valid current orbital state is available to plot or frame.
                    </div>
                  )}

                  <button
                    onClick={() => setSelectedObject(null)}
                    className="w-full text-center hover:bg-white/5 border border-white/20 text-gray-400 hover:text-white py-2 uppercase text-[10px] mt-2 transition-colors font-bold"
                  >
                    Clear Target Selection
                  </button>
                </div>
              ) : (
                <div className="h-full flex flex-col justify-center items-center text-center text-gray-600 px-4 py-8">
                  <svg className="w-8 h-8 text-gray-700 mb-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                  </svg>
                  <h4 className="text-[11px] text-gray-500 font-bold uppercase tracking-widest">No target selected</h4>
                  <p className="text-[10px] text-gray-700 leading-normal mt-2">
                    Select a catalogue record, alert, case-linked object, or orbital vector to inspect it.
                  </p>
                </div>
              )}
            </aside>
          </>
        )}
        {/* End non-AI / non-plan tabs */}

      </main>

      {/* 4. CHRONIC BOTTOM TIMELINE (Palantir Event log ledger) */}
      <footer className="h-10 shrink-0 border-t border-white/5 bg-black flex items-center font-mono text-[9.5px] text-gray-500 px-6 justify-between select-none">
        <div className="flex-grow flex-shrink min-w-0 flex gap-4 items-center overflow-x-auto whitespace-nowrap scrollbar-hide py-1 no-scrollbar">
          <span className="text-emerald-500 font-bold uppercase tracking-wider">SYSTEM LOG:</span>
          <span>[SYSTEM NORMAL]</span>
          {logs.length === 0 ? (
            <>
              <span className="text-white/25">|</span>
              <span>RETRIEVING FAC DATA STREAM...</span>
            </>
          ) : (
            logs.map((log, index) => (
              <span key={index} className="flex gap-4 items-center">
                <span className="text-white/25">|</span>
                <span>{log}</span>
              </span>
            ))
          )}
        </div>
        <div className="shrink-0 text-right ml-4 text-[8px] tracking-widest text-[#f2ab3b] font-bold">
          EPH_V2.1 // NOTIONAL DATA DEMONSTRATION
        </div>
      </footer>

    </div>
  );
}
