import os
import filecmp

root_dir = r"d:\Downloads\ephemeris1"
v2_dir = r"d:\Downloads\ephemeris1\ephemeris_plan_v2_package"
out_path = os.path.join(root_dir, "comparison_results.txt")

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

with open(out_path, "w", encoding="utf-8") as f:
    f.write("=== FILE COMPARISON AUDIT RESULTS ===\n\n")
    f.write("--- BACKEND FILES ---\n")
    for live_rel, v2_rel in backend_files_to_compare:
        live_path = os.path.join(root_dir, live_rel)
        v2_path = os.path.join(v2_dir, v2_rel)
        if not os.path.exists(live_path):
            f.write(f"[MISSING IN LIVE]: {live_rel}\n")
        elif not os.path.exists(v2_path):
            f.write(f"[MISSING IN V2]: {v2_rel}\n")
        else:
            same = filecmp.cmp(live_path, v2_path, shallow=False)
            if same:
                f.write(f"[MATCH]: {live_rel}\n")
            else:
                f.write(f"[MISMATCH]: {live_rel} DOES NOT MATCH V2 PACKAGE\n")

    f.write("\n--- FRONTEND FILES ---\n")
    for live_rel, v2_rel in frontend_files_to_compare:
        live_path = os.path.join(root_dir, live_rel)
        v2_path = os.path.join(v2_dir, v2_rel)
        if not os.path.exists(live_path):
            f.write(f"[MISSING IN LIVE]: {live_rel}\n")
        elif not os.path.exists(v2_path):
            f.write(f"[MISSING IN V2]: {v2_rel}\n")
        else:
            same = filecmp.cmp(live_path, v2_path, shallow=False)
            if same:
                f.write(f"[MATCH]: {live_rel}\n")
            else:
                f.write(f"[MISMATCH]: {live_rel} DOES NOT MATCH V2 PACKAGE\n")

    f.write("\n--- DO NOT COPY FILES ---\n")
    for path in ["backend/propagation.py", "backend/db.py", "backend/plan/launch_sites.py"]:
        full_path = os.path.join(root_dir, path)
        f.write(f"{path}: EXISTS = {os.path.exists(full_path)}\n")

    f.write("\n--- DELETED FILES ---\n")
    for path in ["frontend/src/components/LaunchWindowPanel.tsx", "frontend/src/components/SpaceEnvironmentWidgets.tsx"]:
        full_path = os.path.join(root_dir, path)
        f.write(f"{path}: EXISTS = {os.path.exists(full_path)} (should be False)\n")
