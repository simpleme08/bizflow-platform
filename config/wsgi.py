import logging
import os
from django.core.wsgi import get_wsgi_application

from config.environment import is_verified_staging_service

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

# One-time, explicitly enabled password repair for synthetic staging demo accounts.
# The command independently enforces the exact staging host and fixed username allowlist.
if os.environ.get("BIZFLOW_STAGING_DEMO_PASSWORD_RESET_ON_START", "false").lower() == "true":
    if is_verified_staging_service(os.environ.get("DJANGO_ENV", ""), os.environ.get("RENDER_EXTERNAL_URL", "")):
        from django.core.management import call_command
        try:
            call_command("reset_staging_demo_passwords")
        except Exception:
            logging.getLogger(__name__).exception(
                "Staging demo password repair failed; web startup will continue."
            )
    else:
        logging.getLogger(__name__).error(
            "Staging demo password repair flag ignored outside the exact staging service."
        )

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

# Explicitly opt-in, one-time staging-only demo account creation.
if os.environ.get("BIZFLOW_STAGING_DEMO_PROVISION_ON_START", "false").lower() == "true":
    if is_verified_staging_service(os.environ.get("DJANGO_ENV", ""), os.environ.get("RENDER_EXTERNAL_URL", "")):
        from django.core.management import call_command
        try:
            call_command("provision_staging_demo_accounts")
        except Exception:
            logging.getLogger(__name__).exception("Staging demo account provisioning failed; web startup will continue.")
    else:
        logging.getLogger(__name__).error("Staging demo provisioning flag ignored outside the exact staging service.")

# Explicitly opt-in, one-time staging-only synthetic CEO demo data seeding.
if os.environ.get("BIZFLOW_STAGING_DEMO_DATA_SEED_ON_START", "false").lower() == "true":
    if is_verified_staging_service(os.environ.get("DJANGO_ENV", ""), os.environ.get("RENDER_EXTERNAL_URL", "")):
        from django.core.management import call_command
        try:
            call_command("seed_staging_ceo_demo_data")
        except Exception:
            logging.getLogger(__name__).exception("Staging CEO demo data seeding failed; web startup will continue.")
    else:
        logging.getLogger(__name__).error("Staging CEO demo data seeding flag ignored outside the exact staging service.")

# Optional read-only audit of the staging demo state. This does not mutate data.
if os.environ.get("BIZFLOW_STAGING_DEMO_AUDIT_ON_START", "false").lower() == "true":
    if is_verified_staging_service(
        os.environ.get("DJANGO_ENV", ""),
        os.environ.get("RENDER_EXTERNAL_URL", ""),
    ):
        from django.core.management import call_command
        try:
            call_command("audit_staging_demo_state")
        except Exception:
            logging.getLogger(__name__).exception(
                "Staging demo audit failed; web startup will continue."
            )
    else:
        logging.getLogger(__name__).error(
            "Staging demo audit flag ignored outside the exact staging service."
        )

# Explicitly opt-in, idempotent HSIS Manila demo tenant seed.
# Disabled by default; enable only after the staging database backup is confirmed.
if os.environ.get("BIZFLOW_HSIS_DEMO_SEED_ON_START", "false").lower() == "true":
    if is_verified_staging_service(
        os.environ.get("DJANGO_ENV", ""),
        os.environ.get("RENDER_EXTERNAL_URL", ""),
    ):
        from django.core.management import call_command
        try:
            call_command("seed_hsis_manila_demo")
        except Exception:
            logging.getLogger(__name__).exception(
                "HSIS Manila demo seed failed; web startup will continue."
            )
    else:
        logging.getLogger(__name__).error(
            "HSIS Manila demo seed flag ignored outside the exact staging service."
        )
