"""Single offline test runner for Ephemeris.

    venv\\Scripts\\python.exe tools\\run_tests.py

Runs every offline suite: tests/, the Provided-Trajectory suite and the
preserved docs/internal/audit_2026-11/ fixture suites. Forces safe settings so nothing can
start background jobs or seed data. Never touches tmp/, archive/ or _to_delete/.
No suite here may open a database or network connection.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
os.environ["ENABLE_BACKGROUND_JOBS"] = "false"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

SUITES = [
    ("tests", lambda l: l.discover(str(ROOT / "tests"), pattern="test_*.py", top_level_dir=str(ROOT))),
    ("provided-trajectory", lambda l: l.loadTestsFromName("backend.plan.test_provided_trajectory")),
    ("maneuver-fixtures (phase3)", lambda l: l.discover(str(ROOT / "docs" / "internal" / "audit_2026-11" / "phase3_offline"), pattern="test_*.py")),
    ("maneuver-provenance (phase4a)", lambda l: l.discover(str(ROOT / "docs" / "internal" / "audit_2026-11" / "phase4a_offline"), pattern="test_*.py")),
]


def main() -> int:
    os.chdir(ROOT)
    loader = unittest.TestLoader()
    total = unittest.TestSuite()
    for name, load in SUITES:
        suite = load(loader)
        print(f"[run_tests] {name}: {suite.countTestCases()} tests")
        total.addTests(suite)
    result = unittest.TextTestRunner(verbosity=1).run(total)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
