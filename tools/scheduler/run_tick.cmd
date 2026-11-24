@echo off
REM Ephemeris controlled ingestion tick: at most ONE CelesTrak request per run, through pipeline/ only.
REM Runs only if EPHEMERIS_SCHEDULER_ENABLED=true (env or backend\.env) AND ingestion_scheduler.enabled = true.
REM Register with Windows Task Scheduler only after the owner approves (see docs/scheduler.md).
cd /d "%~dp0..\.."
if not exist logs mkdir logs
"%CD%\venv\Scripts\python.exe" -m pipeline.scheduler --once >> logs\scheduler_ticks.log 2>&1
