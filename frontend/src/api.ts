import { API_BASE } from "./lib/apiBase";
export type LivePosition = {
  entity_id: number;
  norad_id: number;
  name: string;
  object_type: "payload" | "rocket_body" | "debris" | "unknown";
  latitude: number;
  longitude: number;
  altitude_km: number;
  eci_x_km: number;
  eci_y_km: number;
  eci_z_km: number;
  computed_at: string;
  description?: string;
  /** Epoch of the element set used, UTC to the second ("…Z"); absent from older cached responses. */
  element_epoch?: string | null;
};

/** A catalogue record can exist without a current propagatable orbital state. */
export type CatalogEntity = {
  id: number;
  norad_id: number;
  name: string;
  object_type: LivePosition["object_type"];
  country: string | null;
  launch_date: string | null;
  first_seen: string;
  last_seen: string;
  ops_status_code: string | null;
  satcat_object_type: string | null;
  decay_date: string | null;
};

export type TleHistoryPoint = {
  epoch: string;
  inclination_deg: number | null;
  eccentricity: number | null;
  apogee_km: number | null;
  perigee_km: number | null;
  mean_motion_rev_per_day: number | null;
  element_format?: "TLE" | "OMM" | null;
};



export type CatalogFilterTier = "active" | "in_orbit" | "all";

export type EntityStats = {
  total_entities: number;
  in_orbit_entities: number;
  active_entities: number;
  by_type: Record<string, number>;
  alerts_last_24h: number;
  open_cases: number;
  filter_applied: string;
  /** Newest usable element set <= 3 days old / not, for the requested tier. */
  with_current_elements: number;
  without_current_elements: number;
  /** @deprecated alias of with_current_elements (meaning changed in Step 6) */
  with_tle?: number;
  /** @deprecated alias of without_current_elements */
  without_tle?: number;
  deprecated_fields?: Record<string, string>;
  with_stale_elements?: number;
  without_elements?: number;
  current_element_max_age_days?: number;
  as_of?: string;
  counts_version?: string;
};

export type CatalogTierCounts = {
  total: number;
  by_type: Record<"payload" | "rocket_body" | "debris" | "unknown", number>;
  with_current_elements: number;
  with_stale_elements: number;
  without_elements: number;
  /** constellations tier only: members per name prefix. */
  by_constellation?: Record<string, number>;
};

/** Single source of truth for catalogue counts (GET /catalog/counts). */
export type CatalogCounts = {
  version: string;
  as_of: string | null;
  current_element_max_age_days: number;
  tiers: { all: CatalogTierCounts; in_orbit: CatalogTierCounts; active: CatalogTierCounts; constellations?: CatalogTierCounts };
  constellation_prefixes?: string[];
  definitions: Record<string, string>;
};

export async function fetchCatalogCounts(signal?: AbortSignal): Promise<CatalogCounts> {
  const res = await fetch(`${API_BASE}/catalog/counts`, { signal });
  if (!res.ok) throw new Error(`Failed to fetch catalogue counts (HTTP ${res.status})`);
  return res.json();
}

export type AlertSeverity = "critical" | "high" | "medium" | "low" | "info";
export type AlertStatus = "open" | "acknowledged" | "closed" | "dismissed";

export type Alert = {
  id: number;
  entity_id: number;
  related_entity_id: number | null;
  rule: string;
  trigger_value: number | null;
  threshold_value: number | null;
  detail: Record<string, unknown>;
  created_at: string;
  status: AlertStatus | string;
  // Remediation Step 4 (optional for older API responses)
  severity?: AlertSeverity | null;
  severity_reason?: string | null;
  severity_model?: string | null;
  severity_provisional?: boolean;
  label?: string | null;
  experimental?: boolean;
  suppressed_reason?: string | null;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  closed_by?: string | null;
  closed_at?: string | null;
  close_reason?: string | null;
};

export type AlertQuery = {
  minSeverity?: AlertSeverity;       // API default: "high" (Critical + High)
  status?: AlertStatus;
  includeSuppressed?: boolean;
};

export type IngestionStatus = {
  state: "OK" | "DEGRADED" | "STALE";
  label: string;
  reasons: string[];
  last_success_at: string | null;
  newest_epoch: string | null;
  required_groups: string[];
  failing_groups: string[];
  checked_at: string;
};

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const token = localStorage.getItem("ephemeris_token");
  return token ? { Authorization: `Bearer ${token}`, ...extra } : { ...extra };
}

async function errorText(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    /* non-JSON error body */
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function acknowledgeAlert(alertId: number): Promise<Alert> {
  const res = await fetch(`${API_BASE}/alerts/${alertId}/acknowledge`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new Error(await errorText(res, "Failed to acknowledge alert"));
  return res.json();
}

export async function closeAlert(alertId: number, reason: string): Promise<Alert> {
  const res = await fetch(`${API_BASE}/alerts/${alertId}/close`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ reason }),
  });
  if (!res.ok) throw new Error(await errorText(res, "Failed to close alert"));
  return res.json();
}

export async function fetchIngestionStatus(signal?: AbortSignal): Promise<IngestionStatus> {
  const res = await fetch(`${API_BASE}/ingestion/status`, { signal });
  if (!res.ok) throw new Error(await errorText(res, "Failed to fetch ingestion status"));
  return res.json();
}

export async function fetchEntityStats(
  filter: CatalogFilterTier = "active",
  signal?: AbortSignal
): Promise<EntityStats> {
  const res = await fetch(`${API_BASE}/entities/stats/summary?filter=${filter}`, { signal });
  if (!res.ok) throw new Error("Failed to fetch stats");
  return res.json();
}

export async function fetchRecentAlerts(hours = 24, query: AlertQuery = {}): Promise<Alert[]> {
  const params = new URLSearchParams({ hours: String(hours) });
  if (query.minSeverity) params.set("min_severity", query.minSeverity);
  if (query.status) params.set("status", query.status);
  if (query.includeSuppressed) params.set("include_suppressed", "true");
  const res = await fetch(`${API_BASE}/alerts?${params.toString()}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(await errorText(res, "Failed to fetch alerts"));
  return res.json();
}

export async function fetchBulkPositions(
  objectType?: string,
  limit = 2000,
  q?: string,
  filter: CatalogFilterTier = "active",
  signal?: AbortSignal,
  at?: string,            // ISO UTC; time scrubber (server caps to ±48 h, 60-s buckets)
  group?: "constellations",
): Promise<LivePosition[]> {
  const params = new URLSearchParams();
  if (objectType) params.set("object_type", objectType);
  if (group) params.set("group", group);
  params.set("limit", String(limit));
  params.set("filter", filter);
  if (q) params.set("q", q);
  if (at) params.set("at", at);
  const res = await fetch(`${API_BASE}/entities/positions/bulk?${params.toString()}`, { signal });
  if (!res.ok) throw new Error("Failed to fetch bulk positions");
  return res.json();
}

export async function fetchCatalogEntities(
  filter: CatalogFilterTier = "all",
  limit = 5000,
  signal?: AbortSignal,
): Promise<CatalogEntity[]> {
  const params = new URLSearchParams({ filter, limit: String(limit) });
  const res = await fetch(`${API_BASE}/entities?${params.toString()}`, { signal });
  if (!res.ok) throw new Error("Failed to fetch catalogue records");
  return res.json();
}

export async function fetchEntity(entityId: number, signal?: AbortSignal): Promise<CatalogEntity> {
  const res = await fetch(`${API_BASE}/entities/${entityId}`, { signal });
  if (!res.ok) throw new Error("Failed to fetch catalogue entity");
  return res.json();
}

export type SpaceNewsItem = {
  id: number;
  title: string;
  summary: string;
  url: string;
  image_url: string | null;
  news_site: string;
  published_at: string;
};

export type ApodItem = {
  title: string;
  explanation: string;
  url: string;
  media_type: string;
  date: string;
  available?: boolean;
  /** NASA's API returns `copyright` only for images NASA does not hold the rights to. */
  copyright?: string | null;
  public_domain?: boolean;
};

export type UpcomingLaunch = {
  id: number;
  launch_library_id: string;
  name: string;
  provider: string | null;
  vehicle: string | null;
  net: string | null;
  status: string | null;
  pad_location: string | null;
  entity_id: number | null;
};

export async function fetchSpaceNews(limit = 6): Promise<SpaceNewsItem[]> {
  const res = await fetch(`${API_BASE}/public/space-news?limit=${limit}`);
  if (!res.ok) throw new Error("Failed to fetch space news");
  return res.json();
}

export async function fetchApod(): Promise<ApodItem | null> {
  const res = await fetch(`${API_BASE}/public/apod`);
  if (!res.ok) throw new Error("Failed to fetch APOD");
  const body = await res.json();
  return body && body.available === false ? null : body;   // server fallback: hide the section
}

export async function fetchUpcomingLaunches(limit = 6): Promise<UpcomingLaunch[]> {
  const res = await fetch(`${API_BASE}/launches/upcoming?limit=${limit}`);
  if (!res.ok) throw new Error("Failed to fetch upcoming launches");
  return res.json();
}

export async function subscribeToLaunches(email: string, filterType: "all" | "provider" | "vehicle", filterValue?: string) {
  const res = await fetch(`${API_BASE}/subscriptions/launches`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, filter_type: filterType, filter_value: filterValue }),
  });
  if (!res.ok) {
    const detail = await res.json().then((b) => b?.detail).catch(() => null);
    throw new Error(typeof detail === "string" ? detail : "Subscription failed");
  }
  return res.json();
}

export async function fetchEntityHistory(entityId: number, days = 30): Promise<TleHistoryPoint[]> {
  const res = await fetch(`${API_BASE}/entities/${entityId}/history?days=${days}`);
  if (!res.ok) throw new Error("Failed to fetch entity history");
  return res.json();
}

export type Case = {
  id: number;
  title: string;
  status: "open" | "under_review" | "closed" | "escalated";
  created_by: string;
  created_at: string;
  updated_at: string;
  notes: string | null;
};

// updateAlertStatus (PATCH ?new_status=dismissed) was removed in remediation Step 4:
// use acknowledgeAlert() or closeAlert(id, reason). 'dismissed' is no longer accepted.

export async function fetchCases(status?: string): Promise<Case[]> {
  const token = localStorage.getItem("ephemeris_token");
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const res = await fetch(`${API_BASE}/cases?${params.toString()}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error("Failed to fetch cases");
  return res.json();
}

export async function createCase(title: string, notes: string | null, alertIds: number[]): Promise<Case> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(`${API_BASE}/cases`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ title, notes, alert_ids: alertIds }),
  });
  if (!res.ok) throw new Error("Failed to create case");
  return res.json();
}

export async function updateCase(caseId: number, status?: string, notes?: string): Promise<Case> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(`${API_BASE}/cases/${caseId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ status, notes }),
  });
  if (!res.ok) throw new Error("Failed to update case");
  return res.json();
}

export async function deleteCase(caseId: number): Promise<{ deleted: number }> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(`${API_BASE}/cases/${caseId}`, {
    method: "DELETE",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error("Failed to delete case");
  return res.json();
}

export type AssistantResponse = {
  answer: string;
  queries_run: string[];
  incidents_retrieved: any[];
  /** false when the answer is "Not found in Ephemeris records" or nothing was consulted */
  grounded?: boolean;
  /** record ids the answer is based on, e.g. "NORAD 25544", "alert #12", "incident:nudol-2021" */
  sources?: string[];
  /** Which path answered and why (daily LLM caps; backend/assistant_quota.py). */
  assistant_quota?: {
    mode: string;
    reason: string | null;
    day_utc: string;
    site_used: number;
    site_cap: number;
    user_used: number;
    user_cap: number;
  } | null;
};

/** One-line note when the offline curated records answered because of a cap or an error. */
export function assistantQuotaNote(q: AssistantResponse["assistant_quota"]): string | null {
  if (!q || q.mode !== "offline" || !q.reason || q.reason === "no_llm_key") return null;
  if (q.reason === "site_daily_cap") return `Today's assistant limit for the site is used up (${q.site_used}/${q.site_cap} model requests, resets 00:00 UTC); answered from the offline curated records.`;
  if (q.reason === "user_daily_cap") return `Your daily assistant limit is used up (${q.user_used}/${q.user_cap} model requests, resets 00:00 UTC); answered from the offline curated records.`;
  return "The language model was unavailable; answered from the offline curated records.";
}

export async function askAssistant(question: string): Promise<AssistantResponse> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(`${API_BASE}/assistant/ask`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error("Assistant request failed");
  return res.json();
}

export type OverheadObject = {
  entity_id: number;
  norad_id: number;
  name: string;
  object_type: string;
  elevation_deg: number;
  azimuth_deg: number;
  range_km: number;
};

export async function fetchLookangles(lat: number, lon: number, minElevation = 10.0): Promise<OverheadObject[]> {
  const res = await fetch(`${API_BASE}/lookangle/overhead?lat=${lat}&lon=${lon}&min_elevation_deg=${minElevation}`);
  if (!res.ok) throw new Error("Failed to fetch lookangles");
  return res.json();
}

export async function fetchCaseAlerts(caseId: number): Promise<Alert[]> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(`${API_BASE}/cases/${caseId}/alerts`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error("Failed to fetch case alerts");
  return res.json();
}

export type EntityOrbitDetails = {
  norad_id: number;
  name: string;
  object_type: string;
  country: string;
  launch_date: string;
  launch_site: string;
  decay_date: string;
  rcs_size_class: string;
  cospar_id: string;
  tle_epoch: string;
  tle_age_hours: number;
  inclination_deg: number;
  raan_deg: number;
  eccentricity: number;
  arg_perigee_deg: number;
  mean_anomaly_deg: number;
  mean_motion_rev_day: number;
  bstar: number;
  rev_at_epoch: number;
  semi_major_axis_km: number;
  apogee_km: number;
  perigee_km: number;
  period_min: number;
  orbit_class: string;
  is_sso: boolean;
  dynamic_state: {
    latitude: number;
    longitude: number;
    altitude_km: number;
    velocity_km_s: number;
    velocity_vector: number[];
    eci_position: number[];
    ecef_position: number[];
  } | null;
  ground_track: { lat: number; lon: number; time_offset_min: number }[];
  orbit_ellipse: { x: number; y: number; z: number }[];
  trends: {
    mean_motion_drift_rev_day2: number;
    inclination_drift_deg_day: number;
    eccentricity_drift_day: number;
    decay_rate_km_day: number;
  };
  nearby_entities: {
    entity_id: number;
    norad_id: number;
    name: string;
    object_type: string;
    distance_km: number;
    relative_velocity_km_s: number;
    is_docked: boolean;
  }[];
  open_alert_count: number;
  rag_incident: string | null;
  rag_incident_id?: string | null;
  rag_incident_source_url?: string | null;
  provenance_data_source: string;
  /** The element set actually used: stored row, source, format, fetch time and ingestion-ledger run. */
  element_source?: {
    tle_history_id: number; source: string; element_format: string; fetched_at: string | null;
    feed_group: string | null; ingestion_run_row_id: number | null; label: string;
  };
  /** Our SATCAT copy the fields came from (Part A); null when we hold no SATCAT row. */
  satcat_source?: { table: string; fetched_at: string | null } | null;
};

export async function fetchOrbitDetails(entityId: number): Promise<EntityOrbitDetails> {
  const res = await fetch(`${API_BASE}/entities/${entityId}/orbit_details`);
  if (!res.ok) throw new Error("Failed to fetch orbit details");
  return res.json();
}

export async function fetchSystemLogs(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/entities/stats/system_logs`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to fetch system logs");
  return res.json();
}

export async function fetchIssLiveFeed(): Promise<{ name: string; source: string; embed_url: string }> {
  const res = await fetch(`${API_BASE}/launches/iss-live-feed`);
  if (!res.ok) throw new Error("Failed to fetch ISS live feed");
  return res.json();
}

// ==========================================
// PLAN PILLAR V2 — Types & API Client
// ==========================================
// Every type mirrors a Pydantic model in backend/plan/models.py field-for-field.
// Every function maps to one route in backend/routers/plan.py or mission.py.

// ---------------------------------------------------------------------------
// Trajectory
// ---------------------------------------------------------------------------

export interface PlanTrajectoryPoint {
  t_sec: number;
  timestamp: string;
  alt_km: number;
  pos_eci: [number, number, number];
  vel_eci: [number, number, number];
  perigee_km: number;
  apogee_km: number;
  stage_index: number;
}

export interface TrajectoryEvent {
  label: string; // "LIFTOFF" | "MECO" | "STAGE-N-SEP" | "SECO" | "SECO / ORBIT INSERTION" | ...
  t_sec: number;
  timestamp: string;
  alt_km: number;
}

export type TrajectoryConfidence = "validated" | "provided" | "approximate";

export interface PlanTrajectoryTimeline {
  plan_name: string;
  vehicle_class: string;
  liftoff_time: string;
  duration_sec: number;
  final_alt_km: number;
  final_vel_kms: number;
  achievable_perigee_km: number;
  achievable_apogee_km: number;
  termination_reason: string;
  confidence: TrajectoryConfidence;
  reference_frame: string | null;
  source_reference_epoch_utc: string | null;
  time_convention: string | null;
  data_quality_warnings: string[];
  events: TrajectoryEvent[];
  points: PlanTrajectoryPoint[];
}

// ---------------------------------------------------------------------------
// Conjunction
// ---------------------------------------------------------------------------

export type RiskLevel = "none" | "low" | "medium" | "high";

export interface PlanConjunctionMatch {
  norad_id: number;
  entity_name: string | null;
  trajectory_timestamp: string;
  t_sec: number;
  miss_distance_km: number;
  relative_velocity_km_s: number;
  risk_level: RiskLevel;
  precedent_anomaly_count: number;
  fuse_case_escalated: boolean;
  tle_age_days: number | null;
  screening_radius_km: number | null;
}

// ---------------------------------------------------------------------------
// V4 Mission / Machine configuration + Pareto batch engine
// ---------------------------------------------------------------------------

export interface CustomVehicleStage {
  thrust_n: number;
  m_wet_kg: number;
  m_dry_kg: number;
  burn_time_s: number;
  max_g: number;
}

export interface ProvidedTrajectoryPoint {
  t_sec: number;
  pos_eci_km: [number, number, number];
  vel_eci_kms: [number, number, number];
}

/**
 * V1 accepts TEME only because SGP4 catalogue states are TEME. The legacy
 * point-field names do not establish their frame; this envelope does.
 */
export interface ProvidedTrajectory {
  reference_frame: "TEME";
  reference_epoch_utc: string;
  time_convention: "seconds_since_reference_epoch";
  position_units: "km";
  velocity_units: "km/s";
  points: ProvidedTrajectoryPoint[];
  /** Optional: true marks a made-up trajectory; results then carry the SYNTHETIC banner. */
  synthetic?: boolean;
}

export interface PlanMissionRequest {
  mission_name: string;
  payload_name: string;
  payload_mass_kg: number;
  target_altitude_km: number;
  target_inclination_deg: number;
  vehicle_class: string;
  custom_stages?: CustomVehicleStage[] | null;
  custom_cd_area_m2?: number | null;
  provided_trajectory?: ProvidedTrajectory | null;
  launch_site_lat: number;
  launch_site_lon: number;
  launch_site_name: string;
  candidate_launch_time: string; // ISO 8601
  window_duration_hours: number;
  num_candidates: number; // 8..32
}

export interface PlanScoreBreakdown {
  risk_penalty: number;
  propellant_efficiency_score: number | null;
  orbital_accuracy_penalty: number;
  total_score: number;
}

export type PlanStatus = "ACCEPTABLE" | "REJECTED";
export type ScreeningOutcome = "CLEAR" | "CLOSE_APPROACH" | "CANNOT_SCREEN";
export type ScanPhase = "hourly" | "minute_rescan" | "legacy";

export interface EvaluatedPlanSummary {
  plan_id: string;
  candidate_launch_time: string;
  rank: number;
  trajectory_confidence: TrajectoryConfidence;
  status: PlanStatus;
  screening_outcome: ScreeningOutcome;
  scan_phase: ScanPhase;
  data_quality_warnings: string[];
  rejection_reason: string;
  rejection_detail: string;
  worst_miss_distance_km: number | null;
  total_conjunctions: number;
  high_risk_count: number;
  medium_risk_count: number;
  low_risk_count: number;
  achieved_perigee_km: number;
  achieved_apogee_km: number;
  achieved_inclination_deg: number;
  delta_v_margin_pct: number | null;
  score_breakdown: PlanScoreBreakdown;
  closest_object: PlanConjunctionMatch | null;
  nearby_objects: PlanConjunctionMatch[];
  trajectory: PlanTrajectoryTimeline | null;
}

export interface MasterBatchPlanResponse {
  batch_id: string;
  mission_name: string;
  vehicle_class: string;
  total_simulated: number;
  top_plans: EvaluatedPlanSummary[];
  rejection_ledger: EvaluatedPlanSummary[];
  generated_at: string;
}

// ---------------------------------------------------------------------------
// Best Launch Hour scanner (24h brute force)
// ---------------------------------------------------------------------------

export interface BestHourEntry {
  hour_offset: number;
  candidate_launch_time: string;
  trajectory_confidence: TrajectoryConfidence;
  status: PlanStatus;
  screening_outcome: ScreeningOutcome;
  rejection_reason: string;
  risk_score: number;
  worst_miss_distance_km: number | null;
  total_conjunctions: number;
  high_risk_count: number;
  medium_risk_count: number;
  achieved_perigee_km: number;
  achieved_apogee_km: number;
  reasoning: string;
}

export interface BestHourResult {
  run_id: string;
  machine_id: string;
  mission_name: string;
  base_launch_time: string;
  scanned_hours: number;
  entries: BestHourEntry[];
  best_entry: BestHourEntry | null;
  summary: string;
  generated_at: string;
}

// ---------------------------------------------------------------------------
// Machine (saved config) + run history
// ---------------------------------------------------------------------------

export interface CreateMachineResponse {
  machine_id: string;
  config: PlanMissionRequest;
  created_at: string;
}

export interface BatchRunSummary {
  run_id: string;
  created_at: string;
  total_simulated: number;
  top_plan_count: number;
  rejected_count: number;
  best_score: number | null;
  included_best_hour_scan: boolean;
}

export interface BestHourRunSummary {
  run_id: string;
  created_at: string;
  best_hour_offset: number | null;
  best_launch_time: string | null;
}

export interface MachineSummary {
  machine_id: string;
  mission_name: string;
  vehicle_class: string;
  created_at: string;
  last_run_at: string | null;
  batch_run_count: number;
  best_hour_run_count: number;
}

export interface MachineDetail {
  machine_id: string;
  config: PlanMissionRequest;
  created_at: string;
  batch_runs: BatchRunSummary[];
  best_hour_runs: BestHourRunSummary[];
}

export interface RunBatchResponse {
  batch_result: MasterBatchPlanResponse;
  best_hour_result: BestHourResult | null;
}

export interface StartBatchJobResponse {
  job_id: string;
  machine_id: string;
  total: number;
}

export type JobStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";

export interface BatchJobStatus {
  job_id: string;
  machine_id: string;
  status: JobStatus;
  total: number;
  completed: number;
  phase: string;
  batch_result: MasterBatchPlanResponse | null;
  best_hour_result: BestHourResult | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

// ---------------------------------------------------------------------------
// Plan Pillar — Launch Site type (used by the Plan UI)
// ---------------------------------------------------------------------------

export interface PlanLaunchSite {
  site_id: string;
  name: string;
  country: string;
  lat: number;
  lon: number;
}

interface RawLaunchSite {
  id: string;
  name: string;
  lat: number;
  lon: number;
  country: string;
  operator?: string;
  elevation_m?: number;
}

// ---------------------------------------------------------------------------
// Plan Pillar — Fetch helpers
// ---------------------------------------------------------------------------

async function planRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: authHeaders({ "Content-Type": "application/json", ...((init?.headers as Record<string, string>) ?? {}) }),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}: ${detail.slice(0, 300)}`);
  }
  return res.json() as Promise<T>;
}

async function planRequestBlob(path: string, init?: RequestInit): Promise<Blob> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: authHeaders({ "Content-Type": "application/json", ...((init?.headers as Record<string, string>) ?? {}) }),
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}: ${detail.slice(0, 300)}`);
  }
  return res.blob();
}

// GET /mission/launch-sites
export async function listLaunchSites(): Promise<PlanLaunchSite[]> {
  const raw = await planRequest<RawLaunchSite[]>("/mission/launch-sites");
  return raw.map((s) => ({ site_id: s.id, name: s.name, country: s.country, lat: s.lat, lon: s.lon }));
}

// POST /plan/machines
export function createMachine(config: PlanMissionRequest): Promise<CreateMachineResponse> {
  return planRequest("/plan/machines", { method: "POST", body: JSON.stringify(config) });
}

// GET /plan/machines
export function listMachines(): Promise<MachineSummary[]> {
  return planRequest("/plan/machines");
}

// GET /plan/machines/{machine_id}
export function getMachine(machineId: string): Promise<MachineDetail> {
  return planRequest(`/plan/machines/${machineId}`);
}

// POST /plan/machines/{machine_id}/run — starts a background job, returns immediately.
export function startBatchRun(machineId: string, alsoScanBestHour: boolean): Promise<StartBatchJobResponse> {
  return planRequest(`/plan/machines/${machineId}/run`, {
    method: "POST",
    body: JSON.stringify({ also_scan_best_hour: alsoScanBestHour }),
  });
}

// GET /plan/machines/{machine_id}/run-status/{job_id}
export function getRunStatus(machineId: string, jobId: string): Promise<BatchJobStatus> {
  return planRequest(`/plan/machines/${machineId}/run-status/${jobId}`);
}

// Polls getRunStatus() until COMPLETED or FAILED
export async function pollBatchRun(
  machineId: string,
  jobId: string,
  onUpdate: (status: BatchJobStatus) => void,
  intervalMs = 800
): Promise<BatchJobStatus> {
  while (true) {
    const status = await getRunStatus(machineId, jobId);
    onUpdate(status);
    if (status.status === "COMPLETED" || status.status === "FAILED") return status;
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

// POST /plan/machines/{machine_id}/best-hour
export function runBestHour(machineId: string): Promise<BestHourResult> {
  return planRequest(`/plan/machines/${machineId}/best-hour`, { method: "POST" });
}

// GET /plan/machines/{machine_id}/runs/{run_id}
export function getBatchRun(machineId: string, runId: string): Promise<MasterBatchPlanResponse> {
  return planRequest(`/plan/machines/${machineId}/runs/${runId}`);
}

// GET /plan/machines/{machine_id}/best-hour-runs/{run_id}
export function getBestHourRun(machineId: string, runId: string): Promise<BestHourResult> {
  return planRequest(`/plan/machines/${machineId}/best-hour-runs/${runId}`);
}

// POST /plan/pdf/machine — returns a PDF blob
export function exportMachinePdf(machineId: string, runId?: string): Promise<Blob> {
  return planRequestBlob("/plan/pdf/machine", {
    method: "POST",
    body: JSON.stringify({ machine_id: machineId, run_id: runId ?? null }),
  });
}

// POST /plan/pdf/plan — returns a PDF blob. 1 plan_id = profile, 2+ = comparison.
export function exportPlanPdf(machineId: string, runId: string, planIds: string[]): Promise<Blob> {
  return planRequestBlob("/plan/pdf/plan", {
    method: "POST",
    body: JSON.stringify({ machine_id: machineId, run_id: runId, plan_ids: planIds }),
  });
}

// Triggers a browser download for a PDF blob
export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// Legacy alias for non-plan report downloads
export async function downloadReportFile(endpointUrl: string, filename: string): Promise<void> {
  const token = localStorage.getItem("ephemeris_token");
  const res = await fetch(endpointUrl, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`Report generation failed (${res.status})`);
  const blob = await res.blob();
  downloadBlob(blob, filename);
}

// ---------------------------------------------------------------------------
// Type aliases — let V2 Plan components import by their original, shorter names.
// These must come after the Plan-prefixed declarations above.
// ---------------------------------------------------------------------------
export type MissionRequest = PlanMissionRequest;
export type TrajectoryTimeline = PlanTrajectoryTimeline;
export type TrajectoryPoint = PlanTrajectoryPoint;
export type ConjunctionMatch = PlanConjunctionMatch;
export type LaunchSite = PlanLaunchSite;



// ─── Provided Trajectory V1 screening (Step 8c) ────────────────────────────────
export type ProvidedTrajectoryV1 = ProvidedTrajectory;
/** Plan charts (S5 phase 4): downsampled screened trajectory. */
export type TrackPoint = { t: number; lat: number; lon: number; alt_km: number; speed_kms: number };
export type SweepHeat = { note: string; liftoff_bin_s: number; t_bin_s: number; rows: number; cols: number; cells: [number, number, number, number][] };

export type ProvidedEncounter = {
  norad_id: number;
  entity_name: string | null;
  t_sec: number;
  miss_distance_km: number;
  relative_velocity_km_s: number;
  tle_age_days: number | null;
  screening_radius_km: number | null;
};
export type ProvidedScreenResult = {
  outcome: "CLEAR" | "CLOSE_APPROACH" | "CANNOT_SCREEN";
  statement: string;
  reasons: string[];
  label: string;
  launch_time_utc: string;
  launch_time_locked: boolean;
  launch_time_lock_reason: string;
  reference_frame: string;
  sampling: { points: number; duration_s: number; max_gap_s: number; interpolation: string };
  freshness: {
    ingestion_state: string | null;
    ingestion_label: string | null;
    ingestion_reasons: string[];
    last_success_at: string | null;
    catalogue_objects: number;
    decayed_before_epoch_excluded: number;
    /** Step 14: not decayed by launch time, but no element set at all, so not part of the screen. */
    no_element_set_not_screened?: number | null;
    fetched_groups?: string[];
    objects_in_altitude_band: number;
    current_le_3d: number;
    aging_3_to_14d: number;
    stale_over_14d: number;
    epoch_after_screen_time: number;
    unreadable_epoch: number;
    max_age_days: number | null;
  };
  screening_radius_km_min: number;
  radius_model?: string;
  radius_model_name?: string;
  max_trajectory_altitude_km: number;
  objects_screened?: number;
  encounters: ProvidedEncounter[];
  encounters_total: number;
  /** Approaches by unresolved (e.g. > 14 d) objects: listed, never set the verdict. */
  low_confidence_encounters: ProvidedEncounter[];
  low_confidence_total: number;
  unresolved_banner: string | null;
  /** Step 14: "Not screened: N catalogued object(s) ... have no element set" (absent on older screens). */
  not_screened_note?: string | null;
  unresolved: ProvidedUnresolvedObject[];
  unresolved_total: number;
  unresolved_by_category?: Record<string, number>;
  track?: TrackPoint[];
  warnings: string[];
  /** 18 SDS conjunction-assessment warning (backend/plan/wording.py; every result and saved screen). */
  warning?: string;
  /** Absent on screens stored before the flag existed (unknown, not false). */
  synthetic?: boolean;
  synthetic_banner?: string | null;
};
export type ProvidedUnresolvedObject = {
  norad_id: number;
  name: string | null;
  object_type: string | null;
  last_epoch: string | null;
  age_days: number | null;
  in_fetched_feed: boolean;
  categories: string[];
  reason: string;
};

/** Server-side validation errors come back as FastAPI 422 detail entries. */
export class ProvidedTrajectoryRejected extends Error {
  constructor(public issues: string[]) {
    super(issues.join("; "));
  }
}

export async function screenProvidedTrajectory(trajectory: ProvidedTrajectoryV1, name = "provided-trajectory", signal?: AbortSignal): Promise<ProvidedScreenResult> {
  const res = await fetch(`${API_BASE}/plan/provided-trajectory/screen`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ name, trajectory }),
    signal,
  });
  if (res.status === 422) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail : [{ msg: String(body.detail ?? "Rejected") }];
    throw new ProvidedTrajectoryRejected(
      detail.map((d: any) => {
        const loc = (d.loc || []).filter((x: any) => x !== "body").join(".");
        const msg = String(d.msg || "").replace(/^Value error, /, "");
        return loc ? `${loc}: ${msg}` : msg;           // plain-string details (e.g. the 120-point limit) have no loc
      }),
    );
  }
  if (!res.ok) throw new Error(await errorText(res, "Screening failed"));
  return res.json();
}

// ─── Step 7: OEM upload, immutable trajectory storage, persisted screens ─────────
export const MAX_TRAJECTORY_FILE_BYTES = 5 * 1024 * 1024;

export type TrajectoryCheck = {
  ok: boolean;
  errors: string[];
  notes: string[];
  sha256: string | null;
  metadata: Record<string, string>;
  summary: { states: number; duration_s: number; max_gap_s: number; reference_epoch_utc: string; object_name?: string | null; object_id?: string | null; max_altitude_km?: number; synthetic?: boolean;
    file?: { states: number; usable_start_utc: string; usable_stop_utc: string; reference_frame: string; time_system: string };
    slice?: { start_utc: string; end_utc: string; duration_s: number; default: boolean; states: number; max_window_s: number; statement: string } } | null;
};

/** OEM screening window (UTC ISO strings); empty = the server default (the first 2 hours of the usable span). */
export type OemWindow = { start?: string; end?: string };

function windowQuery(w?: OemWindow): string {
  const q = new URLSearchParams();
  if (w?.start) q.set("window_start", w.start);
  if (w?.end) q.set("window_end", w.end);
  const s = q.toString();
  return s ? `&${s}` : "";
}

export async function validateOemFile(raw: string, window?: OemWindow): Promise<TrajectoryCheck> {
  const res = await fetch(`${API_BASE}/plan/oem/validate?x=1${windowQuery(window)}`, { method: "POST", headers: authHeaders({ "Content-Type": "text/plain" }), body: raw });
  if (res.status === 413) return { ok: false, errors: [await errorText(res, "File too large")], notes: [], sha256: null, metadata: {}, summary: null };
  if (!res.ok) throw new Error(await errorText(res, "OEM validation failed"));
  return res.json();
}

export type StoredTrajectory = { sha256: string; created: boolean; format: "oem" | "json"; summary: TrajectoryCheck["summary"]; notes: string[] };

export async function uploadTrajectory(raw: string, format: "oem" | "json", window?: OemWindow): Promise<StoredTrajectory> {
  const res = await fetch(`${API_BASE}/plan/trajectories?format=${format}${format === "oem" ? windowQuery(window) : ""}`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": format === "json" ? "application/json" : "text/plain" }),
    body: raw,
  });
  if (res.status === 422) {
    const body = await res.json().catch(() => ({}));
    throw new ProvidedTrajectoryRejected(body?.detail?.errors ?? ["Rejected by the server."]);
  }
  if (!res.ok) throw new Error(await errorText(res, "Upload failed"));
  return res.json();
}

export type CatalogueSnapshot = {
  ingestion_state: string | null;
  ingestion_last_success_at: string | null;
  feeds: Record<string, { ingestion_run_row_id: number; run_id: string; kind: string; finished_at: string; newest_epoch: string | null; records_valid: number | null }>;
};

export type SavedScreen = {
  screen_id: number;
  created_at: string;
  trajectory_sha256: string;
  catalogue_snapshot: CatalogueSnapshot;
  screening_model: string;
  result: ProvidedScreenResult;
  source_format?: string;
  state_count?: number;
  object_name?: string | null;
};

export async function createScreen(trajectory_sha256: string, window?: OemWindow): Promise<SavedScreen> {
  const res = await fetch(`${API_BASE}/plan/screens`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ trajectory_sha256, window_start_utc: window?.start || null, window_end_utc: window?.end || null }),
  });
  if (res.status === 422) {
    const body = await res.json().catch(() => ({}));
    const errs = body?.detail?.errors ?? (typeof body?.detail === "string" ? [body.detail] : null);
    if (errs) throw new ProvidedTrajectoryRejected(errs);
  }
  if (!res.ok) throw new Error(await errorText(res, "Screening failed"));
  return res.json();
}

export type SavedScreenSummary = { screen_id: number; trajectory_sha256: string; verdict: string; launch_time_utc: string; unresolved_total: number; created_at: string; source_format: string; object_name: string | null; synthetic?: boolean | null };

export async function listScreens(limit = 8): Promise<SavedScreenSummary[]> {
  const res = await fetch(`${API_BASE}/plan/screens?limit=${limit}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(await errorText(res, "Could not list saved screens"));
  return res.json();
}

export async function exportScreen(id: number): Promise<Blob> {
  return planRequestBlob(`/plan/screens/${id}/export`, { method: "GET" });
}

/** The fixed result wording, from its one source (backend/plan/wording.py via GET /plan/wording). */
export type PlanWording = { warning: string; synthetic_banner: string };
export async function fetchPlanWording(): Promise<PlanWording> {
  return planRequest<PlanWording>("/plan/wording");
}

export async function getScreen(id: number): Promise<SavedScreen> {
  const res = await fetch(`${API_BASE}/plan/screens/${id}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(await errorText(res, "Could not load saved screen"));
  return res.json();
}

// ─── Controlled ingestion scheduler state (read-only) ───────────────────────────
export type SchedulerState = {
  effective: "on" | "disabled" | "halted";
  reason: string;
  env_enabled: boolean;
  db_enabled: boolean;
  halted_at: string | null;
  halted_reason: string | null;
  last_tick_at: string | null;
  next_due: Record<string, string>;
};

export async function fetchSchedulerState(): Promise<SchedulerState> {
  const res = await fetch(`${API_BASE}/ingestion/scheduler`);
  if (!res.ok) throw new Error("scheduler state unavailable");
  return res.json();
}

// ─── Alert monitor status (Step 11) ─────────────────────────────────────────────
export type AlertMonitorStatus = {
  inactive: boolean;
  /** The monitor process (python -m backend.monitors) finished a run in the last 24 h. */
  active?: boolean;
  /** "Automated alerts: TLE-based screening, not operational; no collision probability; last run … UTC." */
  active_message?: string | null;
  last_run_at?: string | null;
  last_run_alerts_written?: number | null;
  monitors_running: boolean;
  newest_alert_at: string | null;
  quiet_threshold_hours: number;
  message: string | null;
  checked_at: string;
};

export async function fetchAlertMonitorStatus(): Promise<AlertMonitorStatus> {
  const res = await fetch(`${API_BASE}/alerts/monitor-status`);
  if (!res.ok) throw new Error("alert monitor status unavailable");
  return res.json();
}

/** /alerts look-back for the Alerts-tab range selector ("all" = every stored alert). */
export const ALERT_RANGE_HOURS = { "14d": 24 * 14, "90d": 24 * 90, all: 24 * 365 * 30 } as const;
export type AlertRange = keyof typeof ALERT_RANGE_HOURS;

// ─── Compact positions for the landing hero (Step 12) ───────────────────────────
export type CompactPositions = { computed_at: string | null; count: number; units: string; xyz: number[]; types: string };

export async function fetchCompactPositions(filter: "active" | "in_orbit" = "active", limit = 20000, signal?: AbortSignal): Promise<CompactPositions> {
  const res = await fetch(`${API_BASE}/entities/positions/compact?filter=${filter}&limit=${limit}`, { signal });
  if (!res.ok) throw new Error(`Failed to fetch positions (HTTP ${res.status})`);
  return res.json();
}

// ─── Plan V2: launch-window sweep (B5/B7) ────────────────────────────────────────

export interface V2ValidationResult {
  ok: boolean;
  format: string;
  errors: string[];
  notes: string[];
  sha256: string | null;
  summary: {
    states?: number; duration_s?: number; max_gap_s?: number; max_altitude_km?: number;
    start_offset_from_site_m?: number; start_speed_m_s?: number;
    window_start_utc?: string; window_end_utc?: string; window_hours?: number; window_limit_hours?: number;
    synthetic?: boolean;
  } | null;
}

export interface SweepObjectEntry {
  norad_id: number; name: string | null; object_type: string | null; min_miss_km: number;
  at_liftoff_utc: string; at_t_sec: number; relative_velocity_km_s: number | null;
  element_age_days: number; radius_km: number; liftoff_seconds: number;
}

export interface SweepInterval {
  start_utc: string; end_utc: string; liftoff_seconds: number; objects_total: number; objects: SweepObjectEntry[];
}

export interface PerSecondSeries {
  note: string;
  km: (number | null)[];
  norad_id: (number | null)[];
  tiers: Record<string, number>;
}

export type SweepVerdict = "CLOSE_APPROACH" | "CANNOT_SCREEN" | "CLEAR";

export interface SweepSummary {
  format: "v2-sweep";
  label: string;
  warning: string;
  synthetic: boolean;
  synthetic_banner: string | null;
  fixed_azimuth_assumption: string;
  window_utc: { start: string; end: string };
  liftoff_times: number;
  radius_model: string;
  radius_model_name: string;
  max_element_age_days: number;
  frame_conversion: { statement: string; position_bound_m: number };
  window_outcome: SweepVerdict;
  window_statement: string;
  liftoff_seconds: Record<SweepVerdict, number>;
  blocked_intervals_total: number;
  blocked_intervals: SweepInterval[];
  low_confidence_intervals_total: number;
  low_confidence_intervals: SweepInterval[];
  top_close_approach_objects: SweepObjectEntry[];
  closest_approach_per_second: PerSecondSeries;
  low_confidence_closest_per_second: PerSecondSeries;
  verdict_runs: [SweepVerdict, number][];
  objects_lookup: Record<string, { name: string | null; object_type: string | null; unbounded: string | null }>;
  unresolved_total: number;
  unresolved_banner: string | null;
  unresolved_by_category?: Record<string, number>;
  not_screened_note: string | null;
  objects_screened: number;
  data_scope?: string;
  track?: TrackPoint[];
  heatmap?: SweepHeat;
}

export interface SweepJob {
  job_id: string;
  kind: "window" | "single";
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED" | "STOPPED";
  phase: string;
  progress: { done: number; total: number; fraction: number };
  error: string | null;
  data_scope: string;
  result?: SweepSummary;
  saved?: { saved: boolean; id?: number; reason?: string } | null;
}

// POST /plan/v2/validate — raw V2 JSON body; stores nothing.
export async function validateTrajectoryV2(raw: string): Promise<V2ValidationResult> {
  return planRequest("/plan/v2/validate", { method: "POST", body: raw });
}

// POST /plan/v2/sweeps — 202 with a job id.
export async function startSweepV2(body: { name: string; trajectory: unknown; window_start_utc: string; window_end_utc: string }): Promise<{ job_id: string; status: string }> {
  return planRequest("/plan/v2/sweeps", { method: "POST", body: JSON.stringify(body) });
}

export async function getSweepV2(jobId: string): Promise<SweepJob> {
  return planRequest(`/plan/v2/sweeps/${jobId}`);
}

export async function cancelSweepV2(jobId: string): Promise<SweepJob> {
  return planRequest(`/plan/v2/sweeps/${jobId}/cancel`, { method: "POST" });
}

// GET /plan/v2/sweeps/{id}/at — the V1-shaped result for one liftoff second.
export async function sweepDetailV2(jobId: string, liftoffUtc: string): Promise<ProvidedScreenResult & { liftoff_utc: string }> {
  return planRequest(`/plan/v2/sweeps/${jobId}/at?liftoff_utc=${encodeURIComponent(liftoffUtc)}`);
}

// ─── Plan V2: saved sweeps (B6, migration 011) ─────────────────────────────────────

export interface SavedSweepRow {
  id: number;
  created_at: string;
  data_scope: string;
  status: SweepJob["status"];
  kind: "window" | "single";
  name: string | null;
  synthetic: boolean;
  window_start_utc: string;
  window_end_utc: string;
  liftoff_times: number | null;
  radius_model_name: string;
  window_outcome: SweepVerdict | null;
  liftoff_seconds: Record<SweepVerdict, number> | null;
  unresolved_total: number | null;
  stored_bytes: number | null;
  error: string | null;
}

export async function listSavedSweepsV2(): Promise<{ sweeps: SavedSweepRow[]; retention_per_user: number; note: string | null }> {
  return planRequest("/plan/v2/saved-sweeps");
}

export async function getSavedSweepV2(id: number): Promise<SavedSweepRow & { summary: SweepSummary | null }> {
  return planRequest(`/plan/v2/saved-sweeps/${id}`);
}

// Refused (403) for owner-scope sweeps: Space-Track-derived data is never exported.
export async function exportSavedSweepV2(id: number): Promise<Blob> {
  return planRequestBlob(`/plan/v2/saved-sweeps/${id}/export`, { method: "GET" });
}

/**
 * The requester's data scope, for the Data sources panel. The API marks every owner-scope response
 * "Cache-Control: private, no-store" (backend/data_scope.py response_headers) and shared ones without it;
 * the saved-sweeps list is a small authenticated read that carries that header. Anything else: shared.
 */
export async function fetchDataScope(): Promise<"owner" | "shared"> {
  const res = await fetch(`${API_BASE}/plan/v2/saved-sweeps`, { headers: authHeaders() });
  if (!res.ok) return "shared";
  return /private/i.test(res.headers.get("Cache-Control") ?? "") ? "owner" : "shared";
}
