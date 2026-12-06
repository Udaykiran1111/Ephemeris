-- Down for 014: drops the account columns (disabled users become active again; review before running).
BEGIN;
ALTER TABLE users DROP COLUMN IF EXISTS disabled_at;
ALTER TABLE users DROP COLUMN IF EXISTS failed_logins;
ALTER TABLE users DROP COLUMN IF EXISTS locked_until;
ALTER TABLE users DROP COLUMN IF EXISTS password_changed_at;
ALTER TABLE users DROP COLUMN IF EXISTS created_by;
DELETE FROM schema_migrations WHERE version = '014';
COMMIT;
