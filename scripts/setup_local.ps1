[CmdletBinding()]
param(
    [switch]$StartServer
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    Write-Host "BizFlow local trial setup" -ForegroundColor Cyan

    if (-not (Test-Path ".env")) {
        Copy-Item ".env.example" ".env"
        Write-Host "Created .env from .env.example. Local trial settings are applied for this setup run."
    }

    # Force local-only services for this PowerShell process. This prevents
    # inherited Render/Supabase environment variables from touching hosted data.
    $env:DJANGO_ENV = "development"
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

    $venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        if (Get-Command python -ErrorAction SilentlyContinue) {
            & python -m venv ".venv"
        } elseif (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv ".venv"
        } else {
            throw "Python 3.11 or newer is required. Install Python, then run this setup again."
        }
        if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    }

    if (Test-Path "db.sqlite3") {
        $backupDirectory = Join-Path $repoRoot "backups"
        New-Item -ItemType Directory -Force -Path $backupDirectory | Out-Null
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backupPath = Join-Path $backupDirectory "db-$stamp.sqlite3"
        $backupCode = "import sqlite3,sys; source=sqlite3.connect(sys.argv[1]); target=sqlite3.connect(sys.argv[2]); source.backup(target); target.close(); source.close()"
        & $venvPython -c $backupCode "db.sqlite3" $backupPath
        if ($LASTEXITCODE -ne 0) { throw "Could not create a consistent SQLite backup. Migrations were not started." }
        Write-Host "Existing SQLite database backed up to: $backupPath" -ForegroundColor Yellow
    } else {
        Write-Host "No existing SQLite database found. A new local database will be created."
    }

    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Dependency installer upgrade failed." }

    & $venvPython -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

    & $venvPython manage.py check
    if ($LASTEXITCODE -ne 0) { throw "Django system checks failed. Database migrations were not started." }

    & $venvPython manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed. Your pre-migration SQLite backup is preserved in backups/." }

    & $venvPython manage.py test --verbosity 1
    if ($LASTEXITCODE -ne 0) { throw "Automated tests failed. Review the test output before starting the server." }

    Write-Host "Local setup and automated tests completed." -ForegroundColor Green
    Write-Host "Open http://127.0.0.1:8000/ after starting the server."

    if ($StartServer) {
        & $venvPython manage.py runserver 127.0.0.1:8000
    }
} finally {
    Pop-Location
}
