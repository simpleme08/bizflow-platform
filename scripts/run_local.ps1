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

    & $venvPython manage.py runserver 127.0.0.1:8000
} finally {
    Pop-Location
}
