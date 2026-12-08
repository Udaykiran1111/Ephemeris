-- 015: per-browser alert marks for the open (no-account) public deployment. Additive.
--
-- In AUTH_MODE=open a visitor's "acknowledge" or "close" is personal: it is stored here, keyed by a hash of the
-- browser's random id, and NEVER changes the shared alerts row (status, acknowledged_by, closed_by) that other
-- visitors see. Rows hold no personal data: the hashed browser id, the alert id, the mark, an optional reason.
--
-- For the new VM (deploy/migrate.py). NOT applied to the laptop's live database (it runs AUTH_MODE=login).
BEGIN;

CREATE TABLE IF NOT EXISTS visitor_alert_marks (
    owner       text        NOT NULL CHECK (owner LIKE 'b:%'),
    alert_id    bigint      NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    status      text        NOT NULL CHECK (status IN ('acknowledged', 'closed')),
    reason      text        CHECK (reason IS NULL OR length(reason) <= 2000),
    marked_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner, alert_id)
);
CREATE INDEX IF NOT EXISTS visitor_alert_marks_alert ON visitor_alert_marks (alert_id);

INSERT INTO schema_migrations (version, description)
VALUES ('015', 'visitor_alert_marks: per-browser alert acknowledge/close in AUTH_MODE=open')
ON CONFLICT DO NOTHING;

COMMIT;
