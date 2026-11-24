# (Re)register the Ephemeris ingestion tick as a NON-INTERACTIVE scheduled task.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\scheduler\install_task.ps1
#
# * Principal: current user, LogonType S4U ("run whether user is logged on or not", no password stored).
#   The task runs in a background session: no console window to close, and logoff does not kill it.
#   S4U has no network credentials; the tick only needs local files, 127.0.0.1:5435 (Postgres) and the
#   public internet (CelesTrak), which do not need them.
# * Trigger: every 30 minutes, indefinitely, starting at the next half hour.
# * Settings: runs on battery and keeps running when unplugged; starts a missed run when available;
#   never overlaps itself; stopped after 20 minutes (a stage left 'running' is recovered by the next tick).
# * Replaces the existing "Ephemeris\IngestionTick" task. It does NOT touch the kill switches.
$ErrorActionPreference = 'Stop'

$repo   = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$cmd    = Join-Path $repo 'tools\scheduler\run_tick.cmd'
$user   = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$now    = Get-Date
$start  = $now.Date.AddHours($now.Hour).AddMinutes(30 * [math]::Ceiling(($now.Minute + 1) / 30))
$trigger = New-ScheduledTaskTrigger -Once -At $start `
    -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -RepetitionDuration ([TimeSpan]::FromDays(3650))
$action  = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$cmd`"" -WorkingDirectory $repo
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20)

Register-ScheduledTask -TaskPath '\Ephemeris\' -TaskName 'IngestionTick' -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null

$t = Get-ScheduledTask -TaskPath '\Ephemeris\' -TaskName 'IngestionTick'
"Registered: $($t.TaskPath)$($t.TaskName)  state=$($t.State)"
"  runs as  : $($t.Principal.UserId)  logon=$($t.Principal.LogonType)  (no window; survives logoff)"
"  action   : $($t.Actions[0].Execute) $($t.Actions[0].Arguments)"
"  first run: $start, then every 30 min"
"  battery  : start=$(-not $t.Settings.DisallowStartIfOnBatteries) keep-running=$(-not $t.Settings.StopIfGoingOnBatteries)  time limit=$($t.Settings.ExecutionTimeLimit)"
