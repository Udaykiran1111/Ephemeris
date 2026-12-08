-- Down for 015: drops the per-browser alert marks (visitors' personal marks are lost; shared alerts unchanged).
BEGIN;
DROP TABLE IF EXISTS visitor_alert_marks;
DELETE FROM schema_migrations WHERE version = '015';
COMMIT;
