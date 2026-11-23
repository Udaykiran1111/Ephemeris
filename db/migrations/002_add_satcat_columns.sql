-- Migration 002: Add SATCAT metadata columns to entities table & create satcat_staging table
-- Non-destructive, additive schema migration

ALTER TABLE entities ADD COLUMN IF NOT EXISTS ops_status_code VARCHAR(10);
ALTER TABLE entities ADD COLUMN IF NOT EXISTS satcat_object_type VARCHAR(50);
ALTER TABLE entities ADD COLUMN IF NOT EXISTS satcat_updated_at TIMESTAMPTZ;
ALTER TABLE entities ADD COLUMN IF NOT EXISTS object_type_prev VARCHAR(50);
ALTER TABLE entities ADD COLUMN IF NOT EXISTS decay_date DATE;

-- Staging table for bulk SATCAT catalog ingestion before entities cutover
CREATE TABLE IF NOT EXISTS satcat_staging (
    norad_id INT PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    raw_object_type VARCHAR(50),
    object_type VARCHAR(50) NOT NULL,
    ops_status_code VARCHAR(10),
    owner VARCHAR(50),
    launch_date DATE,
    decay_date DATE,
    launch_site VARCHAR(50),
    intl_designator VARCHAR(50),
    source_feed VARCHAR(50) DEFAULT 'celestrak_satcat_csv',
    fetched_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_satcat_staging_object_type ON satcat_staging(object_type);
CREATE INDEX IF NOT EXISTS idx_satcat_staging_ops_status ON satcat_staging(ops_status_code);
