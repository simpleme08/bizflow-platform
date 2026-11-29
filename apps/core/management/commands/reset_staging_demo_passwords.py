import os
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = (
        "Reset passwords for existing BizFlow synthetic demo accounts on the "
        "verified staging service. Does not create or reactivate accounts."
    )

    STAGING_HOST = "bizflow-hris-staging.onrender.com"
    DEMO_USERNAMES = (
        "demo_hr",
        "demo_sme",
        "demo_manager",
        "demo_employee",
        "demo_superuser",
        "demo.juan",
        "demo.maria",
        "demo.carlo",
        "demo.liza",
        "demo.paolo",
        "demo.nina",
        "demo.ramon",
        "demo.sofia",
    )

    def handle(self, *args, **options):
        external_host = urlparse(os.environ.get("RENDER_EXTERNAL_URL", "")).hostname
        allowed_hosts = set(getattr(settings, "ALLOWED_HOSTS", ()))

        if (
            getattr(settings, "ENVIRONMENT", "") != "production"
            or os.environ.get("DJANGO_ENV", "").lower() != "production"
            or external_host != self.STAGING_HOST
            or self.STAGING_HOST not in allowed_hosts
        ):
            raise CommandError(
                "Refusing password repair: this is not the verified BizFlow staging service."
            )

        password = os.environ.get("BIZFLOW_DEMO_PASSWORD", "")
        if len(password) < 12:
            raise CommandError("BIZFLOW_DEMO_PASSWORD must be at least 12 characters long.")

        User = get_user_model()
        users = list(User.objects.filter(username__in=self.DEMO_USERNAMES).order_by("username"))
        if not users:
            raise CommandError("No existing demo accounts were found; no changes were made.")

        active_users = [user for user in users if user.is_active]
        inactive_users = [user.username for user in users if not user.is_active]
        missing_users = sorted(set(self.DEMO_USERNAMES) - {user.username for user in users})

        with transaction.atomic():
            for user in active_users:
                user.set_password(password)
                user.save(update_fields=("password",))

        self.stdout.write("Password reset for existing active demo accounts:")
        for user in active_users:
            self.stdout.write(f"  {user.username}")
        if inactive_users:
            self.stdout.write("Skipped inactive accounts: " + ", ".join(inactive_users))
        if missing_users:
            self.stdout.write("Accounts not found: " + ", ".join(missing_users))
        self.stdout.write(
            self.style.SUCCESS(
                f"Updated {len(active_users)} existing account password(s); "
                "no accounts or business records were created or modified."
            )
        )
