[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    $venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        throw "BizFlow is not set up yet. Run .\scripts\setup_local.ps1 first."
    }
    if (-not (Test-Path "db.sqlite3")) {
        throw "The local database is missing. Run .\scripts\setup_local.ps1 first."
    }

    # Force the same local-only configuration as setup_local.ps1/run_local.ps1.
    # The command also refuses production mode and remote database hosts.
    $env:DJANGO_ENV = "development"
    # Local demo accounts use the password configured in .env for predictable sign-in.
    $env:BIZFLOW_DEMO_RESET_PASSWORDS = "True"
    $env:DJANGO_DEBUG = "True"
    $env:DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
    $env:DJANGO_CSRF_TRUSTED_ORIGINS = ""
    $env:RENDER_EXTERNAL_URL = ""
    $env:DB_ENGINE = "sqlite"
    $env:DJANGO_STORAGE = "filesystem"
    $env:REDIS_URL = ""
    $env:EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    $env:PAYMONGO_SECRET_KEY = ""
    $env:PAYMONGO_PUBLIC_KEY = ""
    $env:PAYMONGO_WEBHOOK_SECRET = ""
    $env:PAYMONGO_LIVEMODE = "False"
    $env:PAYMONGO_PLAN_STARTER = ""
    $env:PAYMONGO_PLAN_GROWTH = ""
    $env:PAYMONGO_PLAN_BUSINESS = ""

    $backupDirectory = Join-Path $repoRoot "backups"
    New-Item -ItemType Directory -Force -Path $backupDirectory | Out-Null
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss-fff"
    $backupPath = Join-Path $backupDirectory "db-before-demo-seed-$stamp.sqlite3"
    $backupCode = "import sqlite3,sys; source=sqlite3.connect(sys.argv[1]); target=sqlite3.connect(sys.argv[2]); source.backup(target); target.close(); source.close()"
    & $venvPython -c $backupCode "db.sqlite3" $backupPath
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create a consistent SQLite backup. Demo seeding was not started."
    }
    Write-Host "Local database backup created: $backupPath" -ForegroundColor Yellow

    & $venvPython manage.py seed_local_trial_demo
    if ($LASTEXITCODE -ne 0) {
        throw "Local demo seeding failed. The pre-seed SQLite backup is preserved in backups/."
    }
    Write-Host "Local trial demo data is ready." -ForegroundColor Green
} finally {
    Pop-Location
}
