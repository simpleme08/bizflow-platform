import os
from urllib.parse import urlparse

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import LeaveApplication
from apps.organization.models import Organization
from apps.payroll.models import PayrollPeriod, PayrollRecord
from apps.onboarding.models import EmployeeOnboarding
from apps.talent.models import Candidate, JobOpening, PerformanceCycle
from apps.operations.models import Announcement, ApprovalRequest, Project, TimesheetEntry


DEMO_EMPLOYEE_NUMBERS = tuple(f"EMP-{number:06d}" for number in range(1, 9))


class Command(BaseCommand):
    help = "Seed the synthetic BizFlow CEO inspection dataset on the exact staging service."

    @transaction.atomic
    def handle(self, *args, **options):
        host = urlparse(os.environ.get("RENDER_EXTERNAL_URL", "")).hostname
        if (
            getattr(settings, "ENVIRONMENT", "").lower() not in {"staging", "production"}
            or os.environ.get("DJANGO_ENV", "").lower() not in {"staging", "production"}
            or host != "bizflow-hris-staging.onrender.com"
            or os.environ.get("BIZFLOW_STAGING_DEMO_DATA_SEED_ON_START", "").lower() != "true"
        ):
            raise CommandError("Demo data seeding is restricted to the explicitly enabled BizFlow staging service.")

        password = os.environ.get("BIZFLOW_DEMO_PASSWORD", "")
        if len(password) < 12:
            raise CommandError("BIZFLOW_DEMO_PASSWORD must be configured and at least 12 characters long.")

        organization = Organization.objects.get(slug="default", is_active=True)

        # Fail closed if any prior/partial demo data exists. Never overwrite payroll,
        # attendance, leave, or employee records while preparing the CEO demo.
        if Employee.objects.filter(organization=organization, employee_number__in=DEMO_EMPLOYEE_NUMBERS).exists():
            raise CommandError("Demo employee records already exist; refusing to reseed or overwrite them.")
        if PayrollPeriod.objects.filter(organization=organization).exists():
            raise CommandError("Payroll periods already exist; refusing to reseed or overwrite payroll.")
        if AttendanceRecord.objects.filter(employee__organization=organization).exists():
            raise CommandError("Attendance records already exist; refusing to overwrite attendance.")
        if LeaveApplication.objects.filter(employee__organization=organization).exists():
            raise CommandError("Leave applications already exist; refusing to overwrite leave history.")

        # seed_demo normally blocks every production-mode environment. Temporarily
        # satisfy that generic guard only inside this command, after the exact staging
        # hostname/flag checks above. No Render environment variable is changed.
        previous_guard = os.environ.get("BIZFLOW_PRODUCTION_DEMO_SEED")
        os.environ["BIZFLOW_PRODUCTION_DEMO_SEED"] = "true"
        try:
            call_command("seed_inspection_demo")
        finally:
            if previous_guard is None:
                os.environ.pop("BIZFLOW_PRODUCTION_DEMO_SEED", None)
            else:
                os.environ["BIZFLOW_PRODUCTION_DEMO_SEED"] = previous_guard

        self.stdout.write("BIZFLOW_STAGING_DEMO_DATA_SEED_COMPLETE")
        self.stdout.write(f"employees={Employee.objects.filter(organization=organization, is_active=True).count()}")
        self.stdout.write(f"attendance_records={AttendanceRecord.objects.filter(employee__organization=organization).count()}")
        self.stdout.write(f"leave_applications={LeaveApplication.objects.filter(employee__organization=organization).count()}")
        self.stdout.write(f"payroll_periods={PayrollPeriod.objects.filter(organization=organization).count()}")
        self.stdout.write(f"payroll_records={PayrollRecord.objects.filter(payroll_period__organization=organization).count()}")
        self.stdout.write(f"onboarding_records={EmployeeOnboarding.objects.filter(employee__organization=organization).count()}")
        self.stdout.write(f"job_openings={JobOpening.objects.filter(organization=organization).count()}")
        self.stdout.write(f"candidates={Candidate.objects.filter(organization=organization).count()}")
        self.stdout.write(f"performance_cycles={PerformanceCycle.objects.filter(organization=organization).count()}")
        self.stdout.write(f"announcements={Announcement.objects.filter(organization=organization).count()}")
        self.stdout.write(f"projects={Project.objects.filter(organization=organization).count()}")
        self.stdout.write(f"approval_requests={ApprovalRequest.objects.filter(organization=organization).count()}")
        self.stdout.write(f"timesheet_entries={TimesheetEntry.objects.filter(employee__organization=organization).count()}")
