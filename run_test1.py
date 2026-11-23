import sys
import os
import subprocess

root_dir = r"d:\Downloads\ephemeris1"
test_path = os.path.join(root_dir, r"ephemeris_plan_v2_package\tests\test_01_physics_trajectory.py")

env = dict(os.environ)
env["PYTHONPATH"] = root_dir

res = subprocess.run([sys.executable, test_path], cwd=root_dir, env=env, capture_output=True, text=True)
print("=== TEST 01 OUTPUT ===")
print("STDOUT:")
print(res.stdout)
if res.stderr:
    print("STDERR:")
    print(res.stderr)
print(f"EXIT CODE: {res.returncode}")
