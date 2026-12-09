import BrandMark from "../components/BrandMark";
import { OPEN_ACCESS } from "../lib/authMode";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Globe from "../components/Globe";
import AlertsPanel from "../components/AlertsPanel";
import CasesPanel from "../components/CasesPanel";
import AiFullLayout from "../components/AiFullLayout";
import PlanTab from "../components/plan/PlanTab";
import StatusFooter from "../components/StatusFooter";
import ObjectsPanel from "../components/shell/ObjectsPanel";
import IconRail, { RailView } from "../components/shell/IconRail";
import SidePanel from "../components/shell/SidePanel";
import TimeScrubber, { ScrubEvent } from "../components/shell/TimeScrubber";
import { useCatalogCounts } from "../lib/useCatalogCounts";
import { CHIPS, ChipId, FreshnessFilter, applyChip, applyFreshness } from "../lib/globalFilters";
import { GLASS, PANEL } from "../components/shell/glass";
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
  fetchRecentAlerts,
  listScreens,
  listSavedSweepsV2,
  fetchDataScope,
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
  const isGuest = OPEN_ACCESS ? false : propIsGuest !== undefined ? propIsGuest : !token;

  // Active navigation tab (left sidebar)
  // Options: 'global', 'alerts', 'cases', 'data_ai', 'plan'
  const [activeTab, setActiveTab] = useState<"global" | "alerts" | "cases" | "data_ai" | "plan">("global");
  const [railView, setRailView] = useState<RailView>("object");
  const [railOpen, setRailOpen] = useState(false);

  // Time scrubber (Step 8c): absolute UTC ms, or null for live.
  const [scrubAt, setScrubAt] = useState<number | null>(null);
  const [scrubPositions, setScrubPositions] = useState<LivePosition[] | null>(null);
  const [scrubLoading, setScrubLoading] = useState(false);
  const [scrubPropagatedAt, setScrubPropagatedAt] = useState<string | null>(null);
  const [scrubError, setScrubError] = useState<string | null>(null);
  const lastScrubFetchRef = useRef(0);
  const scrubTimerRef = useRef<number | null>(null);
  const scrubAbortRef = useRef<AbortController | null>(null);
  const [trajectoryPoints, setTrajectoryPoints] = useState<{ t_sec: number; pos_eci: [number, number, number]; alt_km: number }[] | null>(null);

  // Selected space entity
  const [selectedObject, setSelectedObject] = useState<SelectedCatalogObject | null>(null);
  const [selectedOrbitDetails, setSelectedOrbitDetails] = useState<EntityOrbitDetails | null>(null);

  // Global filter chip (lib/globalFilters.ts). The chip picks the catalogue tier fetched for the globe and,
  // for Debris / Rocket bodies, filters that tier by object type. Counts come from /catalog/counts.
  const [chip, setChip] = useState<ChipId>("active");
  const activeChip = CHIPS.find((c) => c.id === chip) ?? CHIPS[1];
  const catalogTier: CatalogFilterTier = activeChip.tier;
  // Debris / Rocket bodies: the server filters by object_type, so the 20,000-object request cap applies to
  // that type alone (all 12,505 debris fit), not to the whole in-orbit tier.
  const chipObjectType = activeChip.objectType ?? undefined;
  // Constellations: the server filters by the /catalog/counts constellation definition (group=constellations).
  const chipGroup = activeChip.group ?? undefined;
  const { counts: catalogCounts } = useCatalogCounts();
  // Freshness chips filter the plotted objects by element-set epoch (same threshold as /catalog/counts).
  const [freshness, setFreshness] = useState<FreshnessFilter>("any");
  const freshMaxAgeDays = catalogCounts?.current_element_max_age_days ?? 3;

  // Scrubber event ticks: only real records (Critical/High alerts and the user's saved screens and sweeps)
  // inside the scrubber's range. Nothing is placed when none exist; never a placeholder.
  const [scrubEvents, setScrubEvents] = useState<ScrubEvent[]>([]);
  const [isOwnerScope, setIsOwnerScope] = useState(false);
  useEffect(() => {
    if (isGuest) return;
    let alive = true;
    fetchDataScope().then((scope) => alive && setIsOwnerScope(scope === "owner")).catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [isGuest]);
  useEffect(() => {
    if (isGuest) {
      setScrubEvents([]);
      return;
    }
    let alive = true;
    const out: ScrubEvent[] = [];
    const push = (list: ScrubEvent[]) => {
      out.push(...list);
      if (alive) setScrubEvents([...out].sort((a, b) => a.t - b.t));
    };
    fetchRecentAlerts(48, { minSeverity: "high" })
      .then((alerts) => push(alerts.map((a) => ({
        t: Date.parse(a.created_at), kind: "alert" as const,
        label: `${(a.severity ?? "alert").toUpperCase()} alert #${a.id} · ${a.rule.replace(/_/g, " ")}`,
      }))))
      .catch(() => undefined);
    listScreens(50)
      .then((screens) => push(screens.map((sc) => ({
        t: Date.parse(sc.launch_time_utc), kind: "screen" as const,
        label: `Saved screen #${sc.screen_id}${sc.object_name ? ` · ${sc.object_name}` : ""} · ${sc.verdict}`,
      }))))
      .catch(() => undefined);
    listSavedSweepsV2()
      .then(({ sweeps }) => push(sweeps.map((sw) => ({
        t: Date.parse(sw.window_start_utc), kind: "screen" as const,
        label: `Saved sweep #${sw.id}${sw.name ? ` · ${sw.name}` : ""} · window start${sw.synthetic ? " · synthetic" : ""}`,
      }))))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [isGuest]);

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
      ChipId,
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

  // Unified fetch pipeline for catalogTier (stats + positions + local cache)
  useEffect(() => {
    let isSubscribed = true;

    const fetchTierData = async (tier: CatalogFilterTier, forceRefresh = false) => {
      const now = Date.now();
      const cached = tierCacheRef.current.get(chip);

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
          fetchBulkPositions(chipObjectType, 20000, undefined, tier, controller.signal, undefined, chipGroup),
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
        tierCacheRef.current.set(chip, {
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
  }, [catalogTier, chip, chipObjectType, chipGroup]);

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

  // Time scrubber requests: trailing throttle, at most one request per second
  // (the server snaps to 60-s buckets and caches per bucket). A newer request
  // aborts an in-flight one so the globe never shows an older time last.
  useEffect(() => {
    if (scrubAt === null) {
      if (scrubTimerRef.current) window.clearTimeout(scrubTimerRef.current);
      scrubAbortRef.current?.abort();
      setScrubPositions(null);
      setScrubLoading(false);
      setScrubError(null);
      setScrubPropagatedAt(null);
      return;
    }
    const run = () => {
      lastScrubFetchRef.current = Date.now();
      scrubAbortRef.current?.abort();
      const controller = new AbortController();
      scrubAbortRef.current = controller;
      setScrubLoading(true);
      const at = new Date(scrubAt).toISOString();
      fetchBulkPositions(chipObjectType, 20000, undefined, catalogTier, controller.signal, at, chipGroup)
        .then((p) => {
          setScrubPositions(p);
          setScrubPropagatedAt(p[0]?.computed_at ?? at);
          setScrubError(null);
        })
        .catch((err) => {
          if (err.name !== "AbortError") setScrubError("Could not propagate to that time.");
        })
        .finally(() => {
          if (scrubAbortRef.current === controller) setScrubLoading(false);
        });
    };
    const wait = Math.max(0, 1000 - (Date.now() - lastScrubFetchRef.current));
    if (scrubTimerRef.current) window.clearTimeout(scrubTimerRef.current);
    scrubTimerRef.current = window.setTimeout(run, wait);
    return () => {
      if (scrubTimerRef.current) window.clearTimeout(scrubTimerRef.current);
    };
  }, [scrubAt, catalogTier, chipObjectType, chipGroup]);

  // Visual tier data never depends on search state. A selected object outside
  // the tier is added as an overlay rather than changing the active filter
  // (live only: a live position must not be mixed into a scrubbed scene).
  const renderedPositions = useMemo(() => {
    const base = applyFreshness(applyChip(scrubAt !== null && scrubPositions ? scrubPositions : allPositions, activeChip),
                                freshness, freshMaxAgeDays);
    const selectedPosition = selectedObject?.position;
    if (scrubAt !== null || !selectedPosition || base.some((position) => position.entity_id === selectedPosition.entity_id)) {
      return base;
    }
    return [...base, selectedPosition];
  }, [allPositions, scrubPositions, scrubAt, selectedObject, activeChip, freshness, freshMaxAgeDays]);

  const nameById = useMemo(() => {
    const m = new Map<number, string>();
    catalogue.forEach((e) => m.set(e.id, e.name));
    allPositions.forEach((p) => m.set(p.entity_id, p.name));
    return m;
  }, [catalogue, allPositions]);
  const nameFor = (id: number) => nameById.get(id) ?? null;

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
        style={{ background: "#000000" }}
      >
        <Globe
          selectedEntity={selectedObject?.position}
          selectedEntityId={selectedObject?.entity.id}
          onSelectEntity={selectPosition}
          orbitEllipse={selectedOrbitDetails?.orbit_ellipse}
          trajectoryPoints={trajectoryPoints || undefined}
          positions={renderedPositions}
          displayTimeMs={scrubAt !== null && scrubPropagatedAt ? Date.parse(scrubPropagatedAt) : null}
        />

        {/* Top-left: own mark and data-scope label */}
        <div className="absolute left-6 top-5 z-30 flex items-center gap-3 select-none">
          <Link to="/" className="flex items-center gap-2 hover:opacity-85" aria-label="Ephemeris home">
            <BrandMark height={13} />
          </Link>
          <span className="text-[9.5px] uppercase tracking-[0.18em] text-emerald-400/80">Public orbital data only</span>
        </div>

        {/* Top-centre tab bar */}
        {!isGuest && (
          <nav
            aria-label="Workspace"
            className={`${GLASS} absolute left-1/2 -translate-x-1/2 top-0 z-30 flex items-center gap-1 px-2 pt-1.5 pb-1.5 rounded-b-2xl border-t-0`}
          >
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => {
                  setActiveTab(t.id);
                  if (t.id === "alerts" || t.id === "cases") {
                    setRailView("object");
                    setRailOpen(true);
                  }
                }}
                aria-current={activeTab === t.id ? "page" : undefined}
                className={`px-4 py-1.5 rounded-xl text-[12.5px] transition-colors ${
                  activeTab === t.id ? "bg-white/[0.12] text-white font-semibold" : "text-gray-400 hover:text-white hover:bg-white/[0.06]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        )}

        {/* Top-right: session */}
        <div className="absolute right-6 top-5 z-30 flex items-center gap-4">
          <Link to="/developer" className="text-[11px] uppercase tracking-widest text-gray-500 hover:text-white">Developer</Link>
          {OPEN_ACCESS ? (
            <Link to="/privacy" className="text-[11px] uppercase tracking-widest text-gray-400 hover:text-white"
                  title="No account: your saved items are kept for this browser only">
              This browser only
            </Link>
          ) : isGuest ? (
            <Link to="/login" className="text-[11px] font-semibold tracking-wider px-3 py-1.5 rounded-lg bg-[#c23b3b] text-white hover:bg-[#a61c28]">
              Analyst sign-in
            </Link>
          ) : (
            <button onClick={handleLogout} className="text-[11px] uppercase tracking-widest text-gray-400 hover:text-red-300">
              Disconnect
            </button>
          )}
        </div>

        {/* Every tab except Global dims the globe behind its panels. */}
        <div
          aria-hidden="true"
          className={`absolute inset-0 z-10 pointer-events-none transition-opacity duration-300 bg-black/70 ${
            activeTab === "global" ? "opacity-0" : "opacity-100"
          }`}
        />

        {/* GLOBAL: Objects panel and time scrubber placeholder */}
        {activeTab === "global" && (
          <>
            <ObjectsPanel
              chip={chip}
              onChipChange={setChip}
              freshness={freshness}
              onFreshnessChange={setFreshness}
              counts={catalogCounts}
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
            <TimeScrubber
              scrubAt={scrubAt}
              onChange={setScrubAt}
              loading={scrubLoading}
              propagatedAt={scrubPropagatedAt}
              error={scrubError}
              events={scrubEvents}
            />
          </>
        )}

        {/* ALERTS / CASES: work panel on the left; object details via the rail on the right */}
        {activeTab === "alerts" && (
          <section aria-label="Alerts" className={`${PANEL} absolute left-6 top-[84px] bottom-12 w-[560px] z-20 p-5 flex flex-col min-h-0 overflow-hidden`}>
            <AlertsPanel onAlertClick={selectEntityById} />
          </section>
        )}
        {activeTab === "cases" && (
          <section aria-label="Cases" className={`${PANEL} absolute left-6 top-[84px] bottom-12 w-[760px] z-20 p-5 flex flex-col min-h-0 overflow-hidden`}>
            <CasesPanel onEntitySelect={selectEntityById} />
          </section>
        )}

        {/* Icon rail + side panel on Global, Alerts and Cases */}
        {(activeTab === "global" || activeTab === "alerts" || activeTab === "cases") && (
          <>
            <IconRail
              view={railView}
              open={railOpen}
              disabled={isGuest ? ["alerts", "assistant", "plan"] : ["plan"]}
              onClose={() => setRailOpen(false)}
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
                details={selectedOrbitDetails}
                isOwnerScope={isOwnerScope}
                onClearSelection={() => setSelectedObject(null)}
                nameFor={nameFor}
                onOpenEntity={(id) => {
                  selectEntityById(id);
                  setRailView("object");
                }}
                isGuest={isGuest}
                bottomClass={activeTab === "global" ? "bottom-[132px]" : "bottom-12"}
              />
            )}
          </>
        )}

        {/* DATA & AI / PLAN: one large glass panel each (always mounted for state) */}
        <section
          aria-label="Data and AI"
          className={`${PANEL} absolute left-6 right-6 top-[84px] bottom-12 z-20 overflow-hidden`}
          style={{ display: activeTab === "data_ai" ? "flex" : "none" }}
        >
          <AiFullLayout />
        </section>
        <section
          aria-label="Plan"
          className={`${PANEL} absolute left-6 right-6 top-[84px] bottom-12 z-20 overflow-hidden p-5`}
          style={{ display: activeTab === "plan" ? "flex" : "none" }}
        >
          <div className="flex-1 min-w-0 min-h-0">
            <PlanTab />
          </div>
        </section>

        {/* Status line: ingestion status, newest alert, data scope */}
        <div className="absolute inset-x-0 bottom-0 z-30">
          <StatusFooter variant="overlay" />
        </div>
      </div>
    </div>
  );
}
