@echo off
REM Ephemeris controlled ingestion tick: at most ONE CelesTrak request per run, through pipeline/ only.
REM Runs only if EPHEMERIS_SCHEDULER_ENABLED=true (env or backend\.env) AND ingestion_scheduler.enabled = true.
REM Registered by tools\scheduler\install_task.ps1 as a non-interactive task (S4U: no console window,
REM survives logoff). -u = unbuffered, so the log keeps everything even if the process is stopped.
cd /d "%~dp0..\.."
if not exist logs mkdir logs
echo ===== tick start %DATE% %TIME% (local) >> logs\scheduler_ticks.log
"%CD%\venv\Scripts\python.exe" -u -m pipeline.scheduler --once >> logs\scheduler_ticks.log 2>&1
echo ===== tick end   %DATE% %TIME% (local) exit=%ERRORLEVEL% >> logs\scheduler_ticks.log
