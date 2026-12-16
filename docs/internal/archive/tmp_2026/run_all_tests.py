"""
Master System Test Runner — Ephemeris V3 Mission Simulation Platform

Executes all verification test suites across Phases 2-8:
- test_phase2.py: Physics Domain Models & Requirement Evaluation
- test_phase3.py: Async Multi-Simulation Batch Execution Engine
- test_phase4.py: Transparent Ranking Logic & Rejection Reason Auditing
- test_phase7.py: Plan Persistence & Consistent Re-running
- test_phase8.py: Auditable Executive Mission PDF Report Generation
"""
import sys
import subprocess

tests = [
    "tmp/test_phase2.py",
    "tmp/test_phase3.py",
    "tmp/test_phase4.py",
    "tmp/test_phase7.py",
    "tmp/test_phase8.py",
]

print("=" * 70)
print("MASTER TEST RUNNER — EPHEMERIS MISSION SIMULATION V3 SUITE")
print("=" * 70)

passed = 0
failed = 0

for t in tests:
    print(f"\n---> Running {t}...")
    res = subprocess.run(
        [sys.executable, t],
        capture_output=True,
        text=True
    )
    if res.returncode == 0:
        print(f"  [PASS] {t}")
        passed += 1
    else:
        print(f"  [FAIL] {t}")
        print("  Error output:")
        print(res.stderr or res.stdout)
        failed += 1

print("\n" + "=" * 70)
print(f"SUMMARY: {passed}/{len(tests)} TEST SUITES PASSED ({failed} FAILED)")
print("=" * 70)

if failed > 0:
    sys.exit(1)
