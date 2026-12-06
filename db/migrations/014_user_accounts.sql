-- 014: analyst accounts for the public VM (disable, lockout). Additive; existing rows keep working.
--
-- disabled_at       set by `python -m backend.accounts disable`; a disabled user cannot log in and their tokens
--                   stop working (checked on every authenticated request in production).
-- failed_logins     consecutive failed logins; reset on success or `accounts unlock`.
-- locked_until      login refused until then (LOGIN_MAX_FAILURES failures -> LOGIN_LOCKOUT_MINUTES).
-- password_changed_at, created_by  bookkeeping for the account CLI.
--
-- For the new VM (deploy/migrate.py). NOT applied to the laptop's live database.
BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM schema_migrations WHERE version = '014') THEN
        RAISE EXCEPTION '014 is already applied';
    END IF;
END $$;

ALTER TABLE users ADD COLUMN disabled_at          timestamptz;
ALTER TABLE users ADD COLUMN failed_logins        integer NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN locked_until         timestamptz;
ALTER TABLE users ADD COLUMN password_changed_at  timestamptz;
ALTER TABLE users ADD COLUMN created_by           text;

INSERT INTO schema_migrations (version, description)
VALUES ('014', 'users: disabled_at, failed_logins, locked_until, password_changed_at, created_by');

COMMIT;
