import sys
import os
import subprocess

root_dir = os.path.dirname(os.path.abspath(__file__))
log_file = os.path.join(root_dir, "test_output.txt")

test_files = [
    "ephemeris_plan_v2_package/tests/test_01_physics_trajectory.py",
    "ephemeris_plan_v2_package/tests/test_02_propagation.py",
    "ephemeris_plan_v2_package/tests/test_03_conjunction.py",
    "ephemeris_plan_v2_package/tests/test_04_batch_runner.py",
    "ephemeris_plan_v2_package/tests/test_05_integration.py",
    "ephemeris_plan_v2_package/tests/test_06_v2_trajectory_sources.py",
]

with open(log_file, "w", encoding="utf-8") as f:
    f.write(f"Running V2 standalone test suite from {root_dir}...\n")
    passed = 0
    failed = 0
    for tf in test_files:
        full_path = os.path.join(root_dir, tf)
        f.write(f"\n=========================================\n")
        f.write(f"RUNNING: {tf}\n")
        f.write(f"=========================================\n")
        f.flush()
        
        proc = subprocess.run([sys.executable, full_path], cwd=root_dir, capture_output=True, text=True)
        f.write(proc.stdout)
        if proc.stderr:
            f.write("\n[STDERR]:\n" + proc.stderr)
        
        if proc.returncode == 0:
            f.write(f"\n---> RESULT: {tf} PASSED\n")
            passed += 1
        else:
            f.write(f"\n---> RESULT: {tf} FAILED (code {proc.returncode})\n")
            failed += 1
        f.flush()

    f.write(f"\n=========================================\n")
    f.write(f"FINAL SUMMARY: {passed} PASSED, {failed} FAILED\n")
    f.write(f"=========================================\n")

print(f"Done running tests. Written to {log_file}")
