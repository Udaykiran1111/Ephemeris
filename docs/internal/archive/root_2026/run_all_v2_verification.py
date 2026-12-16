import sys
import os
import subprocess
import glob

root_dir = r"d:\Downloads\ephemeris1"
sys.path.insert(0, root_dir)
out_file = os.path.join(root_dir, "verification_results.txt")

tests = [
    ("TEST 1: test_01_physics_trajectory.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_01_physics_trajectory.py")),
    ("TEST 2: test_02_propagation.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_02_propagation.py")),
    ("TEST 3: test_03_conjunction.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_03_conjunction.py")),
    ("TEST 4: test_04_batch_runner.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_04_batch_runner.py")),
    ("TEST 5: test_05_integration.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_05_integration.py")),
    ("TEST 6: test_06_v2_trajectory_sources.py", os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_06_v2_trajectory_sources.py")),
]

with open(out_file, "w", encoding="utf-8") as f:
    f.write("=========================================\n")
    f.write("EPHEMERIS PLAN V2 VERIFICATION SUITE RUN\n")
    f.write("=========================================\n\n")

    env = dict(os.environ)
    env["PYTHONPATH"] = root_dir

    for title, test_path in tests:
        f.write(f"--- {title} ---\n")
        f.flush()
        proc = subprocess.run([sys.executable, test_path], cwd=root_dir, env=env, capture_output=True, text=True)
        f.write(proc.stdout)
        if proc.stderr:
            f.write(f"\n[STDERR]:\n{proc.stderr}\n")
        f.write(f"Exit Code: {proc.returncode}\n\n")
        f.flush()

    f.write("--- ROUTER IMPORT VERIFICATION ---\n")
    try:
        from backend.routers.plan import router as p_router
        from backend.routers.mission import router as m_router
        f.write(f"Plan Router Routes Count: {len(p_router.routes)}\n")
        for r in p_router.routes:
            f.write(f"  Plan Route: {getattr(r, 'path', str(r))}\n")
        f.write(f"Mission Router Routes Count: {len(m_router.routes)}\n")
        for r in m_router.routes:
            f.write(f"  Mission Route: {getattr(r, 'path', str(r))}\n")
        f.write("Router Import: PASSED\n\n")
    except Exception as exc:
        f.write(f"Router Import FAILED: {exc}\n\n")
    f.flush()

    f.write("--- GREP FOR STALE /mission/simulations REFERENCES ---\n")
    stale_matches = []
    for ext in ["py", "ts", "tsx"]:
        for p in glob.glob(os.path.join(root_dir, f"**/*.{ext}"), recursive=True):
            if "ephemeris_plan_v2_package" in p or ".gemini" in p or "node_modules" in p:
                continue
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as pf:
                    content = pf.read()
                    if "/mission/simulations" in content:
                        stale_matches.append(p)
            except Exception:
                pass
    if stale_matches:
        f.write(f"Found stale references in: {stale_matches}\n\n")
    else:
        f.write("No stale /mission/simulations references found in active backend/frontend codebase.\n\n")
    f.flush()

    f.write("--- FRONTEND TSC CHECK (npx tsc --noEmit) ---\n")
    frontend_dir = os.path.join(root_dir, "frontend")
    tsc_proc = subprocess.run(["npx.cmd", "tsc", "--noEmit"], cwd=frontend_dir, capture_output=True, text=True)
    f.write(tsc_proc.stdout)
    if tsc_proc.stderr:
        f.write(f"\n[STDERR]:\n{tsc_proc.stderr}\n")
    f.write(f"TSC Exit Code: {tsc_proc.returncode}\n")
    f.flush()

print(f"Verification finished. Output written to {out_file}")
