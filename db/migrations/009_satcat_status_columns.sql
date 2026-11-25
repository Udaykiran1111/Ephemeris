-- 009: keep three CelesTrak SATCAT columns that explain missing element sets (Step 14, owner-approved).
--   data_status_code  NEA no elements available | NIE no initial elements | NCE no current elements (lost) | '' none
--   orbit_center      EA Earth | MO Moon | SU Sun | VE, MA, EM (Earth-Moon barycentre), L1/L2 points, ...
--   orbit_type        ORB orbiting | LAN landed | IMP impacted | DOC docked | R/T round trip
-- Additive only: three nullable columns, no defaults, no rewrite of existing rows.
-- Loaded afterwards from the saved raw SATCAT file (pipeline/satcat_status_load.py); no new request.

BEGIN;

ALTER TABLE satcat_staging ADD COLUMN IF NOT EXISTS data_status_code text;
ALTER TABLE satcat_staging ADD COLUMN IF NOT EXISTS orbit_center text;
ALTER TABLE satcat_staging ADD COLUMN IF NOT EXISTS orbit_type text;
ALTER TABLE satcat_staging ADD COLUMN IF NOT EXISTS status_columns_updated_at timestamptz;

COMMENT ON COLUMN satcat_staging.data_status_code IS 'CelesTrak SATCAT DATA_STATUS_CODE (NEA/NIE/NCE or empty)';
COMMENT ON COLUMN satcat_staging.orbit_center IS 'CelesTrak SATCAT ORBIT_CENTER (EA = Earth)';
COMMENT ON COLUMN satcat_staging.orbit_type IS 'CelesTrak SATCAT ORBIT_TYPE (ORB/LAN/IMP/DOC/R/T)';

INSERT INTO schema_migrations (version, description)
VALUES ('009', 'satcat_staging: data_status_code, orbit_center, orbit_type')
ON CONFLICT (version) DO NOTHING;

COMMIT;
