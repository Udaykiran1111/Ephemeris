-- Down for 009: drops only the four columns 009 added.
BEGIN;
ALTER TABLE satcat_staging DROP COLUMN IF EXISTS status_columns_updated_at;
ALTER TABLE satcat_staging DROP COLUMN IF EXISTS orbit_type;
ALTER TABLE satcat_staging DROP COLUMN IF EXISTS orbit_center;
ALTER TABLE satcat_staging DROP COLUMN IF EXISTS data_status_code;
DELETE FROM schema_migrations WHERE version = '009';
COMMIT;
