import logging
import os
from urllib.parse import urlparse

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

# Compatibility path for an existing Render service; only runs when explicitly enabled.
if (
    os.environ.get("DJANGO_ENV", "development").lower() == "production"
    and os.environ.get("BIZFLOW_PROVISION_ON_WSGI", "false").lower() == "true"
):
    required = (
        "BIZFLOW_PRODUCTION_ORG_SLUG",
        "BIZFLOW_PRODUCTION_ORG_NAME",
        "BIZFLOW_PRODUCTION_HR_USERNAME",
        "BIZFLOW_PRODUCTION_HR_PASSWORD",
        "BIZFLOW_PRODUCTION_SME_USERNAME",
        "BIZFLOW_PRODUCTION_SME_PASSWORD",
        "BIZFLOW_PRODUCTION_SUPER_USER_USERNAME",
        "BIZFLOW_PRODUCTION_SUPER_USER_PASSWORD",
    )
    if all(os.environ.get(name, "").strip() for name in required):
        from django.core.management import call_command
        call_command("provision_production_accounts")

# One-time staging-only read-only audit. Failures are logged but never prevent startup.
if os.environ.get("BIZFLOW_STAGING_DEMO_AUDIT_ON_START", "false").lower() == "true":
    staging_host = urlparse(os.environ.get("RENDER_EXTERNAL_URL", "")).hostname
    if (
        os.environ.get("DJANGO_ENV", "").lower() == "production"
        and staging_host == "bizflow-hris-staging.onrender.com"
    ):
        from django.core.management import call_command
        try:
            call_command("audit_staging_demo_state")
        except Exception:
            logging.getLogger(__name__).exception("Staging demo audit failed; web startup will continue.")
    else:
        logging.getLogger(__name__).error("Staging demo audit flag ignored outside the exact staging service.")
