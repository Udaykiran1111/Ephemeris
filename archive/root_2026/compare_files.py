import os
import filecmp

root_dir = r"d:\Downloads\ephemeris1"
v2_dir = r"d:\Downloads\ephemeris1\ephemeris_plan_v2_package"

backend_files_to_compare = [
    ("backend/plan/models.py", "backend/plan/models.py"),
    ("backend/plan/physics.py", "backend/plan/physics.py"),
    ("backend/plan/trajectory.py", "backend/plan/trajectory.py"),
    ("backend/plan/conjunction.py", "backend/plan/conjunction.py"),
    ("backend/plan/mission.py", "backend/plan/mission.py"),
    ("backend/plan/batch_runner.py", "backend/plan/batch_runner.py"),
    ("backend/plan/best_hour.py", "backend/plan/best_hour.py"),
    ("backend/plan/history_store.py", "backend/plan/history_store.py"),
    ("backend/plan/job_tracker.py", "backend/plan/job_tracker.py"),
    ("backend/plan/pdf_report.py", "backend/plan/pdf_report.py"),
    ("backend/routers/plan.py", "backend/routers/plan.py"),
    ("backend/routers/mission.py", "backend/routers/mission.py"),
]

frontend_files_to_compare = [
    ("frontend/src/theme.ts", "frontend/theme.ts"),
    ("frontend/src/fonts.css", "frontend/fonts.css"),
    ("frontend/src/components/LaunchPlanPanel.tsx", "frontend/components/LaunchPlanPanel.tsx"),
    ("frontend/src/components/LaunchVisualization.tsx", "frontend/components/LaunchVisualization.tsx"),
    ("frontend/src/components/MissionTimeline.tsx", "frontend/components/MissionTimeline.tsx"),
    ("frontend/src/components/NearbyObjectWidget.tsx", "frontend/components/NearbyObjectWidget.tsx"),
    ("frontend/src/components/plan/BatchRunningOverlay.tsx", "frontend/components/plan/BatchRunningOverlay.tsx"),
    ("frontend/src/components/plan/BestHourPanel.tsx", "frontend/components/plan/BestHourPanel.tsx"),
    ("frontend/src/components/plan/MachineHistoryRail.tsx", "frontend/components/plan/MachineHistoryRail.tsx"),
    ("frontend/src/components/plan/NewMachineModal.tsx", "frontend/components/plan/NewMachineModal.tsx"),
    ("frontend/src/components/plan/PlanPlaybackModal.tsx", "frontend/components/plan/PlanPlaybackModal.tsx"),
    ("frontend/src/components/plan/PlanResultsPanel.tsx", "frontend/components/plan/PlanResultsPanel.tsx"),
    ("frontend/src/components/plan/TrajectoryOverlayChart.tsx", "frontend/components/plan/TrajectoryOverlayChart.tsx"),
]

print("=== FILE COMPARISON AUDIT ===")

for live_rel, v2_rel in backend_files_to_compare:
    live_path = os.path.join(root_dir, live_rel)
    v2_path = os.path.join(v2_dir, v2_rel)
    if not os.path.exists(live_path):
        print(f"[BACKEND MISSING]: {live_rel}")
    elif not os.path.exists(v2_path):
        print(f"[V2 MISSING]: {v2_rel}")
    else:
        same = filecmp.cmp(live_path, v2_path, shallow=False)
        if same:
            print(f"[BACKEND MATCH]: {live_rel} is EXACT MATCH")
        else:
            print(f"[BACKEND MISMATCH]: {live_rel} DIFFER FROM V2 PACKAGE!")

for live_rel, v2_rel in frontend_files_to_compare:
    live_path = os.path.join(root_dir, live_rel)
    v2_path = os.path.join(v2_dir, v2_rel)
    if not os.path.exists(live_path):
        print(f"[FRONTEND MISSING]: {live_rel}")
    elif not os.path.exists(v2_path):
        print(f"[V2 MISSING]: {v2_rel}")
    else:
        same = filecmp.cmp(live_path, v2_path, shallow=False)
        if same:
            print(f"[FRONTEND MATCH]: {live_rel} is EXACT MATCH")
        else:
            print(f"[FRONTEND MISMATCH]: {live_rel} DIFFER FROM V2 PACKAGE!")

# Check non-copied files
print("\n=== DO-NOT-COPY FILES AUDIT ===")
for path in ["backend/propagation.py", "backend/db.py", "backend/plan/launch_sites.py"]:
    full_path = os.path.join(root_dir, path)
    print(f"{path}: EXISTS = {os.path.exists(full_path)}")

print("\n=== DELETED FILES AUDIT ===")
for path in ["frontend/src/components/LaunchWindowPanel.tsx", "frontend/src/components/SpaceEnvironmentWidgets.tsx"]:
    full_path = os.path.join(root_dir, path)
    print(f"{path}: EXISTS = {os.path.exists(full_path)} (should be False)")
