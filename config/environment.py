"""Environment-specific secure defaults for BizFlow deployments."""

from urllib.parse import urlparse

SECURE_ENVIRONMENTS = frozenset({"staging", "production"})


def security_defaults(environment):
    """Return safe transport, cookie, HSTS, and DEBUG defaults per environment."""
    environment = (environment or "development").strip().lower()
    hosted = environment in SECURE_ENVIRONMENTS
    production = environment == "production"
    return {
        "debug_default": environment == "development",
        "ssl_redirect": hosted,
        "hsts_seconds": 31536000 if production else (300 if environment == "staging" else 0),
        "hsts_include_subdomains": production,
        "hsts_preload": production,
        "proxy_ssl_header": ("HTTP_X_FORWARDED_PROTO", "https") if hosted else None,
        "session_cookie_secure": hosted,
        "csrf_cookie_secure": hosted,
    }


def should_use_database_url(db_engine, database_url):
    """Honor an explicit SQLite choice even when a hosted DATABASE_URL leaks into the local shell."""
    return bool(database_url) and (db_engine or "").strip().lower() != "sqlite"


def is_verified_staging_service(environment, external_url, allowed_hosts=None):
    """Return true only for the explicitly configured BizFlow staging service."""
    if (environment or "").strip().lower() != "staging":
        return False

    host = urlparse((external_url or "").strip()).hostname
    if urlparse((external_url or "").strip()).scheme != "https":
        return False

    if host != "bizflow-hris-staging.onrender.com":
        return False

    if allowed_hosts is not None and host not in set(allowed_hosts):
        return False

    return True
