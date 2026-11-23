-- Ephemeris schema
-- Ontology: Entity (tracked object) -> TLEHistory -> Alert -> Case -> AuditLog
-- Plus Launches + LaunchSubscriptions for the public-front alert feature.

CREATE EXTENSION IF NOT EXISTS postgis;

-- ============================================================
-- ENTITY: a tracked orbital object (payload, rocket body, or debris)
-- ============================================================
CREATE TABLE IF NOT EXISTS entities (
    id              BIGSERIAL PRIMARY KEY,
    norad_id        INTEGER NOT NULL UNIQUE,      -- NORAD catalog number, the real stable ID
    name            TEXT NOT NULL,
    object_type     TEXT NOT NULL CHECK (object_type IN ('payload', 'rocket_body', 'debris', 'unknown')),
    country         TEXT,
    launch_date     DATE,
    first_seen      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen       TIMESTAMPTZ NOT NULL DEFAULT now(),
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_entities_last_seen ON entities (last_seen);
CREATE INDEX IF NOT EXISTS idx_entities_object_type ON entities (object_type);

-- ============================================================
-- TLE_HISTORY: every fetched TLE for an entity, full provenance
-- Positions are computed on-demand via SGP4 from these elements,
-- not pre-computed and stored, since propagation is cheap.
-- ============================================================
CREATE TABLE IF NOT EXISTS tle_history (
    id                      BIGSERIAL PRIMARY KEY,
    entity_id               BIGINT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    epoch                   TIMESTAMPTZ NOT NULL,     -- the TLE's own epoch timestamp
    line1                   TEXT NOT NULL,
    line2                   TEXT NOT NULL,
    inclination_deg         DOUBLE PRECISION,
    eccentricity            DOUBLE PRECISION,
    raan_deg                DOUBLE PRECISION,          -- right ascension of ascending node
    arg_perigee_deg         DOUBLE PRECISION,
    mean_anomaly_deg        DOUBLE PRECISION,
    mean_motion_rev_per_day DOUBLE PRECISION,
    bstar                   DOUBLE PRECISION,          -- drag term
    apogee_km               DOUBLE PRECISION,
    perigee_km              DOUBLE PRECISION,
    source                  TEXT NOT NULL CHECK (source IN ('celestrak', 'space-track')),
    fetched_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_payload             JSONB NOT NULL,
    UNIQUE (entity_id, epoch)
);

CREATE INDEX IF NOT EXISTS idx_tle_entity_epoch ON tle_history (entity_id, epoch DESC);
CREATE INDEX IF NOT EXISTS idx_tle_fetched_at ON tle_history (fetched_at DESC);

-- ============================================================
-- ALERT: a flagged anomaly with a literal, defensible trigger value
-- related_entity_id is used for conjunction/co-orbital proximity rules
-- ============================================================
CREATE TABLE IF NOT EXISTS alerts (
    id                  BIGSERIAL PRIMARY KEY,
    entity_id           BIGINT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    related_entity_id   BIGINT REFERENCES entities(id) ON DELETE SET NULL,
    rule                TEXT NOT NULL,        -- 'orbit_decay_anomaly' | 'maneuver_detected' | 'catalog_gap' | 'conjunction_risk' | 'co_orbital_proximity'
    trigger_value       DOUBLE PRECISION,
    threshold_value     DOUBLE PRECISION,
    detail              JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    status              TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'dismissed'))
);

CREATE INDEX IF NOT EXISTS idx_alerts_entity ON alerts (entity_id, created_at DESC);

-- ============================================================
-- CASE: analyst-created investigation grouping entities/alerts/notes
-- ============================================================
CREATE TABLE IF NOT EXISTS cases (
    id              BIGSERIAL PRIMARY KEY,
    title           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'under_review', 'closed', 'escalated')),
    created_by      TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS case_alerts (
    case_id     BIGINT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    alert_id    BIGINT NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    PRIMARY KEY (case_id, alert_id)
);

-- ============================================================
-- USERS: minimal auth store for RBAC (analyst / supervisor / admin)
-- ============================================================
CREATE TABLE IF NOT EXISTS users (
    id              BIGSERIAL PRIMARY KEY,
    username        TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('analyst', 'supervisor', 'admin')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- AUDIT LOG: immutable record of every view/query/action
-- ============================================================
CREATE TABLE IF NOT EXISTS audit_log (
    id              BIGSERIAL PRIMARY KEY,
    actor           TEXT NOT NULL,
    action          TEXT NOT NULL,
    target_type     TEXT,
    target_id       BIGINT,
    detail          JSONB NOT NULL DEFAULT '{}'::jsonb,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_occurred ON audit_log (occurred_at DESC);

-- ============================================================
-- LAUNCHES: upcoming/past launches from Launch Library 2 (public front)
-- ============================================================
CREATE TABLE IF NOT EXISTS launches (
    id                  BIGSERIAL PRIMARY KEY,
    launch_library_id   TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    provider            TEXT,
    vehicle             TEXT,
    net                 TIMESTAMPTZ,           -- "no earlier than" scheduled launch time
    status              TEXT,
    pad_location        TEXT,
    entity_id           BIGINT REFERENCES entities(id) ON DELETE SET NULL,  -- linked once cataloged post-launch
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_payload         JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_launches_net ON launches (net);

-- ============================================================
-- LAUNCH_SUBSCRIPTIONS: public-front email alerts, double opt-in
-- ============================================================
CREATE TABLE IF NOT EXISTS launch_subscriptions (
    id              BIGSERIAL PRIMARY KEY,
    email           TEXT NOT NULL,
    filter_type     TEXT NOT NULL CHECK (filter_type IN ('all', 'provider', 'vehicle')),
    filter_value    TEXT,                      -- NULL when filter_type = 'all'
    confirmed       BOOLEAN NOT NULL DEFAULT false,
    confirm_token   TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (email, filter_type, filter_value)
);
