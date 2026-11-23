import sys
import os
import subprocess

root_dir = r"d:\Downloads\ephemeris1"
sys.path.insert(0, root_dir)

print("=== STEP 1 AUDIT COMMAND OUTPUTS ===\n")

print("--- COMMAND 1: python -c \"from backend.routers.plan import router; [print(r.path) for r in router.routes]\" ---")
try:
    from backend.routers.plan import router as plan_router
    for r in plan_router.routes:
        print(getattr(r, "path", str(r)))
except Exception as e:
    print(f"ERROR: {e}")

print("\n--- COMMAND 2: python -c \"from backend.routers.mission import router; [print(r.path) for r in router.routes]\" ---")
try:
    from backend.routers.mission import router as mission_router
    for r in mission_router.routes:
        print(getattr(r, "path", str(r)))
except Exception as e:
    print(f"ERROR: {e}")

print("\n--- COMMAND 3: findstr /n \"import json\" backend\\plan\\history_store.py ---")
res = subprocess.run(['findstr', '/n', 'import json', r'backend\plan\history_store.py'], cwd=root_dir, capture_output=True, text=True)
print(res.stdout if res.stdout else "(no output / returncode " + str(res.returncode) + ")")

print("\n--- COMMAND 4: findstr /n \"^class \" backend\\plan\\history_store.py ---")
res = subprocess.run(['findstr', '/n', '^class ', r'backend\plan\history_store.py'], cwd=root_dir, capture_output=True, text=True)
print(res.stdout if res.stdout else "(no output / returncode " + str(res.returncode) + ")")

print("\n--- COMMAND 5: findstr /n \"threading\\|ThreadPoolExecutor\\|asyncio.gather\" backend\\plan\\batch_runner.py ---")
# findstr on Windows doesn't support | regex directly like grep, let's run findstr for each keyword or run python grep
res1 = subprocess.run(['findstr', '/n', 'threading', r'backend\plan\batch_runner.py'], cwd=root_dir, capture_output=True, text=True)
res2 = subprocess.run(['findstr', '/n', 'ThreadPoolExecutor', r'backend\plan\batch_runner.py'], cwd=root_dir, capture_output=True, text=True)
res3 = subprocess.run(['findstr', '/n', 'asyncio.gather', r'backend\plan\batch_runner.py'], cwd=root_dir, capture_output=True, text=True)
out5 = (res1.stdout or "") + (res2.stdout or "") + (res3.stdout or "")
print(out5 if out5 else "(no output)")

print("\n--- COMMAND 6: findstr /n \"^class \\|^def \" backend\\plan\\mission.py ---")
res_c = subprocess.run(['findstr', '/n', '^class ', r'backend\plan\mission.py'], cwd=root_dir, capture_output=True, text=True)
res_d = subprocess.run(['findstr', '/n', '^def ', r'backend\plan\mission.py'], cwd=root_dir, capture_output=True, text=True)
out6 = (res_c.stdout or "") + (res_d.stdout or "")
print(out6 if out6 else "(no output)")

print("\n--- COMMAND 7: findstr /n \"MECO\\|SECO\" frontend\\src\\components\\LaunchTelemetry.tsx ---")
res_m = subprocess.run(['findstr', '/n', 'MECO', r'frontend\src\components\LaunchTelemetry.tsx'], cwd=root_dir, capture_output=True, text=True)
res_s = subprocess.run(['findstr', '/n', 'SECO', r'frontend\src\components\LaunchTelemetry.tsx'], cwd=root_dir, capture_output=True, text=True)
out7 = (res_m.stdout or "") + (res_s.stdout or "")
print(out7 if out7 else "(no output)")
