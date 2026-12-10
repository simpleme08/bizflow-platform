import os
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership


ACCOUNTS = (
    ("demo_superuser", OrganizationMembership.Role.SUPER_USER, "BizFlow", "Demo Admin"),
    ("demo_hr", OrganizationMembership.Role.HR, "Helen", "Rivera"),
    ("demo_sme", OrganizationMembership.Role.SME, "Demo", "SME"),
    ("demo_manager", OrganizationMembership.Role.MANAGER, "Miguel", "Torres"),
    ("demo_employee", OrganizationMembership.Role.EMPLOYEE, "Emma", "Reyes"),
)


class Command(BaseCommand):
    help = "Create the initial BizFlow staging demo login accounts using the configured demo password."

    @transaction.atomic
    def handle(self, *args, **options):
        host = urlparse(os.environ.get("RENDER_EXTERNAL_URL", "")).hostname
        password = os.environ.get("BIZFLOW_DEMO_PASSWORD", "")
        if (
            getattr(settings, "ENVIRONMENT", "").lower() not in {"staging", "production"}
            or os.environ.get("DJANGO_ENV", "").lower() not in {"staging", "production"}
            or host != "bizflow-hris-staging.onrender.com"
        ):
            raise CommandError("Account provisioning is restricted to the exact BizFlow staging service.")
        if len(password) < 12:
            raise CommandError("BIZFLOW_DEMO_PASSWORD must be configured and at least 12 characters long.")

        organization = Organization.objects.get(slug="default", is_active=True)
        User = get_user_model()
        created_names = []
        for username, role, first_name, last_name in ACCOUNTS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first_name, "last_name": last_name, "is_active": True},
            )
            if not created:
                if not user.is_active:
                    raise CommandError(f"Refusing to activate existing inactive account: {username}")
                # Existing passwords are deliberately not overwritten.
            else:
                user.set_password(password)
                user.is_active = True
                if username == "demo_superuser":
                    user.is_staff = True
                    user.is_superuser = True
                user.save()
                created_names.append(username)

            if username == "demo_superuser" and created is False:
                # Grant Django admin flags only to the dedicated staging superuser account.
                changed = []
                if not user.is_staff:
                    user.is_staff = True
                    changed.append("is_staff")
                if not user.is_superuser:
                    user.is_superuser = True
                    changed.append("is_superuser")
                if changed:
                    user.save(update_fields=changed)

            OrganizationMembership.objects.update_or_create(
                organization=organization,
                user=user,
                defaults={"role": role, "is_active": True},
            )

            if role == OrganizationMembership.Role.EMPLOYEE:
                Employee.objects.get_or_create(
                    user=user,
                    defaults={
                        "employee_number": "DEMO-EMPLOYEE",
                        "organization": organization,
                        "first_name": first_name,
                        "last_name": last_name,
                        "is_active": True,
                    },
                )

        self.stdout.write("BIZFLOW_STAGING_CREDENTIALS_CREATED")
        self.stdout.write(f"organization={organization.slug}")
        self.stdout.write(f"new_accounts={','.join(created_names) or '(none)'}")
        self.stdout.write("usernames=demo_superuser,demo_hr,demo_sme,demo_manager,demo_employee")
        for username, _role, _first, _last in ACCOUNTS:
            user = User.objects.get(username=username)
            if user.has_usable_password() and user.is_active:
                self.stdout.write(f"account_ready={username}")
        # Verify the configured shared password against each newly provisioned account.
        for username in created_names:
            if authenticate(username=username, password=password) is None:
                raise CommandError(f"Authentication verification failed for newly created account: {username}")
        self.stdout.write("authentication_verification=passed")
