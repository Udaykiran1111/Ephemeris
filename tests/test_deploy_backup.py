"""Item 6: backups are encrypted with no plaintext on disk, retention is 7 + 4, restores check sha256 first,
the private key is never in the env file. Offline, static (the live round trip is in the restore drill)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP = (ROOT / "deploy/backup.sh").read_text(encoding="utf-8")
RESTORE = (ROOT / "deploy/restore.sh").read_text(encoding="utf-8")


class Backups(unittest.TestCase):
    def test_dump_streams_into_age(self):
        self.assertRegex(BACKUP, r"pg_dump [^\n]*\| age -r \"\$BACKUP_AGE_RECIPIENT\"")
        self.assertIn("umask 077", BACKUP)
        self.assertIn("${BACKUP_KEEP_DAILY:-7}", BACKUP)
        self.assertIn("${BACKUP_KEEP_WEEKLY:-4}", BACKUP)

    def test_restore_checks_sha_before_decrypting_and_needs_replace(self):
        self.assertLess(RESTORE.index("sha256sum -c"), RESTORE.index("age -d"))
        self.assertIn('[ "$MODE" = --replace ]', RESTORE)

    def test_private_key_never_configured_in_env(self):
        ex = (ROOT / "deploy/.env.production.example").read_text(encoding="utf-8")
        self.assertNotRegex(ex, r"(?m)^AGE_KEY_FILE=")
        self.assertNotIn("AGE-SECRET-KEY", ex)

    def test_scripts_are_lf_and_timer_is_nightly(self):
        for f in ("backup.sh", "restore.sh", "restore_drill.sh", "make_seed.sh", "verify_seed.sh"):
            self.assertNotIn(b"\r\n", (ROOT / "deploy" / f).read_bytes(), f)
        timer = (ROOT / "deploy/systemd/ephemeris-backup.timer").read_text(encoding="utf-8")
        self.assertRegex(timer, r"OnCalendar=\*-\*-\* 03:15:00 UTC")


if __name__ == "__main__":
    unittest.main()
