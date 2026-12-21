$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    $venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        throw "BizFlow is not set up yet. Run .\scripts\setup_local.ps1 first."
    }

    # Keep every local run isolated from inherited hosted environment variables.
    $env:DJANGO_ENV = "development"
    $env:DJANGO_DEBUG = "True"
    $env:DB_ENGINE = "sqlite"
    $env:DJANGO_STORAGE = "filesystem"
    $env:REDIS_URL = ""
    $env:EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

    & $venvPython manage.py runserver 127.0.0.1:8000
} finally {
    Pop-Location
}
