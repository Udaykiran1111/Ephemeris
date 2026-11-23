[CmdletBinding()]
param(
    # Runs the explicitly read-only DB health checker only after Docker/PostgreSQL is known healthy.
    [switch]$WithDatabase,
    [switch]$SkipFrontend
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot 'venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    throw "Expected project virtual environment at $python"
}

# Process-local safeguards: these values are never written to .env.
$env:ENABLE_BACKGROUND_JOBS = 'false'
$env:SEED_DEMO_DATA = 'false'

Push-Location $repoRoot
try {
    Write-Host '== Safety configuration =='
    @'
import os
from backend.config import load_settings
s = load_settings()
print(f'DATABASE_URL_CONFIGURED={bool(s.database_url)}')
print('EFFECTIVE_ENABLE_BACKGROUND_JOBS=' + str(os.getenv('ENABLE_BACKGROUND_JOBS', 'true').lower() in ('true', '1', 'yes')))
print('EFFECTIVE_SEED_DEMO_DATA=' + str(os.getenv('SEED_DEMO_DATA', 'false').lower() == 'true'))
'@ | & $python -

    Write-Host '== Backend and ingestion syntax compilation =='
    & $python -m compileall -q backend ingestion

    Write-Host '== Installed SGP4 dependency regression suite =='
    & $python -m unittest sgp4.tests -q

    # Deliberately excludes tmp/: those scripts require individual classification and explicit selection.
    if (Test-Path 'tests') {
        Write-Host '== Formal project unittest discovery =='
        & $python -m unittest discover -s tests -v
    } else {
        Write-Host 'FORMAL_PROJECT_TESTS=SKIPPED (tests/ directory is absent)'
    }

    if (-not $SkipFrontend) {
        Write-Host '== Frontend production build =='
        npm --prefix frontend run build
    }

    if ($WithDatabase) {
        Write-Host '== Read-only database health report =='
        & $python backend\db_health_check.py --out arectretrue\db_health_runtime.md
    } else {
        Write-Host 'DATABASE_HEALTH=SKIPPED (run with -WithDatabase only after Docker/PostGIS health is verified)'
    }
}
finally {
    Pop-Location
    Remove-Item Env:ENABLE_BACKGROUND_JOBS -ErrorAction SilentlyContinue
    Remove-Item Env:SEED_DEMO_DATA -ErrorAction SilentlyContinue
}
