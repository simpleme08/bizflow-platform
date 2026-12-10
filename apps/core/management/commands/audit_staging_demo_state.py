import os
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollPeriod, PayrollRecord

DEMO_USERNAMES = (
    "demo_superuser", "demo_hr", "demo_sme", "demo_manager", "demo_employee",
    "demo.juan", "demo.maria", "demo.carlo", "demo.liza", "demo.paolo",
    "demo.nina", "demo.ramon", "demo.sofia",
    "demo_owner", "demo_admin", "demo_ceo", "demo_team_leader",
)


class Command(BaseCommand):
    help = "Read-only audit of BizFlow staging demo accounts and synthetic data."

    def handle(self, *args, **options):
        host = urlparse(os.environ.get("RENDER_EXTERNAL_URL", "")).hostname
        if (
            getattr(settings, "ENVIRONMENT", "").lower() not in {"staging", "production"}
            or os.environ.get("DJANGO_ENV", "").lower() not in {"staging", "production"}
            or host != "bizflow-hris-staging.onrender.com"
        ):
            raise CommandError("This audit is restricted to the BizFlow staging service.")

        User = get_user_model()
        users = User.objects.filter(username__in=DEMO_USERNAMES)
        found = set(users.values_list("username", flat=True))
        active = set(users.filter(is_active=True).values_list("username", flat=True))

        self.stdout.write("BIZFLOW_STAGING_AUDIT_BEGIN")
        self.stdout.write(f"user_total={User.objects.count()}")
        self.stdout.write(f"user_active={User.objects.filter(is_active=True).count()}")
        self.stdout.write(f"demo_found={','.join(sorted(found)) or '(none)'}")
        self.stdout.write(f"demo_missing={','.join(sorted(set(DEMO_USERNAMES) - found))}")
        self.stdout.write(f"demo_inactive={','.join(sorted(found - active)) or '(none)'}")

        for organization in Organization.objects.order_by("slug"):
            memberships = OrganizationMembership.objects.filter(organization=organization)
            self.stdout.write(
                "organization="
                f"{organization.slug}|active={organization.is_active}"
                f"|memberships={memberships.count()}"
                f"|active_memberships={memberships.filter(is_active=True).count()}"
                f"|employees={Employee.objects.filter(organization=organization).count()}"
                f"|payroll_periods={PayrollPeriod.objects.filter(organization=organization).count()}"
                f"|payroll_records={PayrollRecord.objects.filter(payroll_period__organization=organization).count()}"
            )

        for membership in (
            OrganizationMembership.objects.filter(user__username__in=DEMO_USERNAMES)
            .select_related("user", "organization")
            .order_by("user__username", "organization__slug")
        ):
            self.stdout.write(
                f"membership={membership.user.username}|{membership.organization.slug}"
                f"|role={membership.role}|active={membership.is_active}"
            )

        self.stdout.write("BIZFLOW_STAGING_AUDIT_END")
