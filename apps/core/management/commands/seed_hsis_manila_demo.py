import os
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings

from apps.accounts.models import AccountSecurity
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee, EmployeeAssignment
from apps.leave.models import EmployeeLeaveBalance, LeaveApplication, LeaveType
from apps.organization.models import (
    Department,
    EmploymentType,
    Organization,
    OrganizationMembership,
    Position,
)
from apps.workforce.models import Client, ClientSite, ScheduleRule, ShiftTemplate


ORGANIZATION_SLUG = "high-speed-internet-support"
LEAVE_TYPE_SPECS = (
    ("VL", "Vacation Leave", Decimal("15.00")),
    ("SL", "Sick Leave", Decimal("10.00")),
    ("EL", "Emergency Leave", Decimal("5.00")),
)
CLIENT_SPECS = (
    ("NORTHSTAR", "Northstar Fiber Services"),
    ("METROWAVE", "MetroWave Telecom"),
    ("SKYLINK", "SkyLink Broadband"),
)
SHIFT_SPECS = (
    ("HSIS Manila Day Shift", time(8, 0), time(17, 0)),
    ("HSIS Manila Mid Shift", time(14, 0), time(23, 0)),
    ("HSIS Manila Night Shift", time(22, 0), time(7, 0)),
)

# username, employee number, names, department, position, membership role, shift index, client index
PEOPLE = (
    ("hsi_manila_hr", "HSI-MNL-001", "Angela", "Reyes", "People Operations", "HR-OFFICER", OrganizationMembership.Role.HR, 0, 0),
    ("hsi_manila_manager", "HSI-MNL-002", "Marco", "Santos", "Operations", "SITE-MANAGER", OrganizationMembership.Role.MANAGER, 0, 0),
    ("hsi_manila_teamlead", "HSI-MNL-003", "Bea", "Cruz", "Customer Support", "TEAM-LEAD", OrganizationMembership.Role.TEAM_LEADER, 0, 0),
    ("hsi_manila_sme_01", "HSI-MNL-004", "Carlo", "Mendoza", "Customer Support", "SUPPORT-SME", OrganizationMembership.Role.SME, 1, 1),
    ("hsi_manila_sme_02", "HSI-MNL-005", "Liza", "Garcia", "Technical Support", "TECH-SME", OrganizationMembership.Role.SME, 2, 2),
    ("hsi_manila_agent_01", "HSI-MNL-006", "Juan", "Dela Cruz", "Customer Support", "SUPPORT-I", OrganizationMembership.Role.EMPLOYEE, 0, 0),
    ("hsi_manila_agent_02", "HSI-MNL-007", "Maria", "Villanueva", "Customer Support", "SUPPORT-I", OrganizationMembership.Role.EMPLOYEE, 1, 1),
    ("hsi_manila_agent_03", "HSI-MNL-008", "Paolo", "Ramos", "Technical Support", "TECH-I", OrganizationMembership.Role.EMPLOYEE, 2, 2),
    ("hsi_manila_agent_04", "HSI-MNL-009", "Nina", "Bautista", "Customer Support", "SUPPORT-II", OrganizationMembership.Role.EMPLOYEE, 0, 0),
    ("hsi_manila_agent_05", "HSI-MNL-010", "Ramon", "Flores", "Technical Support", "TECH-II", OrganizationMembership.Role.EMPLOYEE, 1, 1),
    ("hsi_manila_agent_06", "HSI-MNL-011", "Sofia", "Lim", "Customer Support", "SUPPORT-I", OrganizationMembership.Role.EMPLOYEE, 2, 2),
    ("hsi_manila_agent_07", "HSI-MNL-012", "Miguel", "Tan", "Customer Support", "SUPPORT-II", OrganizationMembership.Role.EMPLOYEE, 0, 1),
    ("hsi_manila_agent_08", "HSI-MNL-013", "Ana", "Castillo", "Technical Support", "TECH-I", OrganizationMembership.Role.EMPLOYEE, 1, 2),
)


def workday_before_or_after(start, offset):
    """Return a weekday offset from start; offset may be negative or positive."""
    current = start
    direction = 1 if offset >= 0 else -1
    remaining = abs(offset)
    while remaining:
        current += timedelta(days=direction)
        if current.weekday() < 5:
            remaining -= 1
    return current


class Command(BaseCommand):
    help = (
        "Create an isolated, repeatable High Speed Internet Support organization, "
        "Manila site, clients, users, shifts, attendance, and leave demo dataset."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Run the seed inside a transaction and roll back all changes.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if getattr(settings, "ENVIRONMENT", "").lower() == "production":
            raise CommandError("HSIS demo seeding is disabled in production.")

        password = os.environ.get("BIZFLOW_HSIS_DEMO_PASSWORD") or os.environ.get("BIZFLOW_DEMO_PASSWORD", "")
        if len(password) < 12:
            raise CommandError(
                "Set BIZFLOW_HSIS_DEMO_PASSWORD or BIZFLOW_DEMO_PASSWORD to a value at least 12 characters long. "
                "The command never prints or resets passwords."
            )

        organization, _ = Organization.objects.get_or_create(
            slug=ORGANIZATION_SLUG,
            defaults={
                "name": "High Speed Internet Support",
                "brand_name": "High Speed Internet Support",
                "is_active": True,
            },
        )
        if organization.name != "High Speed Internet Support":
            raise CommandError(
                "The organization slug already exists with a different name; refusing to modify it."
            )

        departments = {}
        for name, code in (
            ("People Operations", "PEOPLE"),
            ("Operations", "OPS"),
            ("Customer Support", "CS"),
            ("Technical Support", "TECH"),
        ):
            departments[name], _ = Department.objects.get_or_create(
                organization=organization, code=code, defaults={"name": name}
            )

        employment_type, _ = EmploymentType.objects.get_or_create(
            organization=organization,
            code="REG",
            defaults={"name": "Regular"},
        )

        positions = {}
        for person in PEOPLE:
            code = person[5]
            title = code.replace("-", " ").title()
            positions[code], _ = Position.objects.get_or_create(
                organization=organization,
                code=code,
                defaults={"title": title},
            )

        clients = {}
        sites = {}
        for code, name in CLIENT_SPECS:
            client, _ = Client.objects.get_or_create(
                organization=organization,
                code=code,
                defaults={"name": name, "is_active": True},
            )
            if client.name != name:
                raise CommandError(
                    f"Client code {code} already exists with a different name; refusing to overwrite it."
                )
            clients[code] = client
            site, _ = ClientSite.objects.get_or_create(
                client=client,
                name="Manila Main Site",
                defaults={
                    "address": "Manila, Metro Manila, Philippines",
                    "is_active": True,
                },
            )
            sites[code] = site

        shifts = []
        for name, start_time, end_time in SHIFT_SPECS:
            shift, _ = ShiftTemplate.objects.get_or_create(
                name=name,
                defaults={
                    "organization": organization,
                    "start_time": start_time,
                    "end_time": end_time,
                },
            )
            if shift.organization_id != organization.id:
                raise CommandError(
                    f"Shift name {name} is already owned by another organization."
                )
            if (shift.start_time, shift.end_time) != (start_time, end_time):
                raise CommandError(
                    f"Shift {name} exists with different hours; refusing to overwrite it."
                )
            shifts.append(shift)

        leave_types = {}
        for code, name, credits in LEAVE_TYPE_SPECS:
            leave_type, _ = LeaveType.objects.get_or_create(
                code=code,
                defaults={"name": name, "annual_credits": credits, "is_active": True},
            )
            if leave_type.name != name or not leave_type.is_active:
                raise CommandError(
                    f"Leave type {code} is missing, inactive, or has a conflicting name."
                )
            leave_types[code] = leave_type

        User = get_user_model()
        owner, owner_created = User.objects.get_or_create(
            username="hsi_manila_owner",
            defaults={"first_name": "HSIS", "last_name": "Owner", "is_active": True},
        )
        if owner_created:
            owner.set_password(password)
            owner.save(update_fields=["password"])
            AccountSecurity.objects.get_or_create(
                user=owner,
                defaults={"force_password_change": True},
            )
        elif not owner.organization_memberships.filter(organization=organization).exists():
            raise CommandError(
                "The HSIS owner username already exists without an HSIS membership; refusing to claim the account."
            )
        if owner.organization_memberships.exclude(organization=organization).exists():
            raise CommandError("The HSIS owner username is already linked to another organization.")
        owner_membership, _ = OrganizationMembership.objects.get_or_create(
            organization=organization,
            user=owner,
            defaults={"role": OrganizationMembership.Role.OWNER, "is_active": True},
        )
        if owner_membership.role != OrganizationMembership.Role.OWNER or not owner_membership.is_active:
            raise CommandError("The existing HSIS owner membership has a conflicting role or inactive status.")

        employees = {}
        for person in PEOPLE:
            username, number, first, last, department_name, position_code, role, shift_index, client_index = person
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last, "is_active": True},
            )
            if created:
                user.set_password(password)
                user.save(update_fields=["password"])
                AccountSecurity.objects.get_or_create(
                    user=user,
                    defaults={"force_password_change": True},
                )
            elif not user.organization_memberships.filter(organization=organization).exists():
                raise CommandError(
                    f"User {username} already exists without an HSIS membership; refusing to claim the account."
                )

            existing_profile = Employee.objects.filter(user=user).first()
            if existing_profile and existing_profile.organization_id != organization.id:
                raise CommandError(
                    f"User {username} already has an employee profile in another organization."
                )
            if existing_profile and existing_profile.employee_number != number:
                raise CommandError(
                    f"User {username} already has a different employee number; refusing to reuse the profile."
                )
            if user.organization_memberships.exclude(organization=organization).exists():
                raise CommandError(
                    f"User {username} is already linked to another organization; refusing cross-organization reuse."
                )
            employee, employee_created = Employee.objects.get_or_create(
                employee_number=number,
                defaults={
                    "user": user,
                    "organization": organization,
                    "department": departments[department_name],
                    "position": positions[position_code],
                    "employment_type": employment_type,
                    "first_name": first,
                    "last_name": last,
                    "hire_date": workday_before_or_after(timezone.localdate(), -90),
                    "status": Employee.Status.REGULAR,
                    "is_active": True,
                },
            )
            if employee.organization_id != organization.id or employee.user_id != user.id:
                raise CommandError(
                    f"Employee number {number} is already attached to a different account or organization."
                )
            membership, _ = OrganizationMembership.objects.get_or_create(
                organization=organization,
                user=user,
                defaults={"role": role, "is_active": True},
            )
            if membership.role != role or not membership.is_active:
                raise CommandError(
                    f"Existing membership for {username} has a conflicting role or inactive status."
                )
            client_code = CLIENT_SPECS[client_index][0]
            assignment_start = workday_before_or_after(timezone.localdate(), -90)
            assignment, _ = EmployeeAssignment.objects.get_or_create(
                employee=employee,
                shift_template=shifts[shift_index],
                start_date=assignment_start,
                defaults={
                    "client": clients[client_code],
                    "client_site": sites[client_code],
                    "is_primary": True,
                },
            )
            if assignment.client_id != clients[client_code].id or assignment.client_site_id != sites[client_code].id:
                raise CommandError(
                    f"Existing assignment for {number} conflicts with this demo mapping."
                )
            ScheduleRule.objects.get_or_create(
                employee=employee,
                shift_template=shifts[shift_index],
                effective_from=assignment_start,
                defaults={
                    "pattern": ScheduleRule.Pattern.WEEKLY,
                    "weekdays": [0, 1, 2, 3, 4],
                    "rest_days": [5, 6],
                    "is_active": True,
                },
            )
            employees[username] = employee

            for leave_type in leave_types.values():
                EmployeeLeaveBalance.objects.get_or_create(
                    employee=employee,
                    leave_type=leave_type,
                    year=timezone.localdate().year,
                    defaults={
                        "credits": leave_type.annual_credits,
                        "used": Decimal("0.00"),
                    },
                )

        # The manager is the reporting manager for all other staff profiles.
        manager = employees["hsi_manila_manager"]
        for username, employee in employees.items():
            if username != "hsi_manila_manager" and employee.manager_id is None:
                employee.manager = manager
                employee.save(update_fields=["manager", "updated_at"])

        hr_user = employees["hsi_manila_hr"].user
        self._seed_leave_scenarios(employees, leave_types, hr_user)
        self._seed_attendance(employees, shifts, timezone.localdate())

        if options["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write(self.style.WARNING("Dry run complete; all database changes rolled back."))
            return

        self.stdout.write(self.style.SUCCESS("HSIS Manila demo seed completed."))
        self.stdout.write(f"organization={organization.slug}")
        self.stdout.write(f"clients={Client.objects.filter(organization=organization).count()}")
        self.stdout.write(f"employees={Employee.objects.filter(organization=organization, is_active=True).count()}")
        self.stdout.write(f"shifts={ShiftTemplate.objects.filter(organization=organization).count()}")
        self.stdout.write(f"leave_balances={EmployeeLeaveBalance.objects.filter(employee__organization=organization).count()}")
        self.stdout.write(f"leave_applications={LeaveApplication.objects.filter(employee__organization=organization).count()}")
        self.stdout.write(f"attendance_records={AttendanceRecord.objects.filter(employee__organization=organization).count()}")
        self.stdout.write("passwords=created-account-only; existing passwords unchanged")

    def _seed_leave_scenarios(self, employees, leave_types, approver):
        today = timezone.localdate()
        approved_start = workday_before_or_after(today, -4)
        approved_end = workday_before_or_after(today, -3)
        rejected_start = workday_before_or_after(today, -2)
        pending_start = workday_before_or_after(today, 3)

        scenarios = (
            ("hsi_manila_agent_01", "VL", approved_start, approved_end, Decimal("2.00"), "Approved personal leave — demo scenario", "APPROVED"),
            ("hsi_manila_agent_03", "SL", rejected_start, rejected_start, Decimal("1.00"), "Rejected leave request — demo scenario", "REJECTED"),
            ("hsi_manila_agent_02", "VL", pending_start, workday_before_or_after(pending_start, 1), Decimal("2.00"), "Pending planned leave — demo scenario", "PENDING"),
        )
        for username, leave_code, start, end, days, reason, desired_status in scenarios:
            employee = employees[username]
            application, created = LeaveApplication.objects.get_or_create(
                employee=employee,
                leave_type=leave_types[leave_code],
                start_date=start,
                end_date=end,
                reason=reason,
                defaults={"total_days": days, "status": LeaveApplication.Status.PENDING},
            )
            if not created:
                continue
            if desired_status == "APPROVED":
                application.approve(approver)
            elif desired_status == "REJECTED":
                application.reject(approver, "Sample rejection for workflow demonstration.")

    def _seed_attendance(self, employees, shifts, today):
        workdays = []
        # Do not pre-populate a full shift for today; only seed completed workdays.
        cursor = today - timedelta(days=1)
        while len(workdays) < 10:
            if cursor.weekday() < 5:
                workdays.append(cursor)
            cursor -= timedelta(days=1)
        workdays.sort()

        approved_leave_dates = {
            workday_before_or_after(today, -4),
            workday_before_or_after(today, -3),
        }
        current_tz = timezone.get_current_timezone()
        for username, employee in employees.items():
            assignment = employee.assignments.filter(
                end_date__isnull=True, is_primary=True
            ).select_related("shift_template").first()
            if not assignment:
                raise CommandError(f"Employee {employee.employee_number} has no primary shift assignment.")
            shift = assignment.shift_template
            for day_index, workday in enumerate(workdays):
                if username == "hsi_manila_agent_01" and workday in approved_leave_dates:
                    status = AttendanceRecord.Status.LEAVE
                    time_in = time_out = None
                    late_minutes = overtime_minutes = 0
                elif username == "hsi_manila_agent_03" and workday == workdays[-1]:
                    status = AttendanceRecord.Status.ABSENT
                    time_in = time_out = None
                    late_minutes = overtime_minutes = 0
                else:
                    status = AttendanceRecord.Status.PRESENT
                    late_minutes = 12 if username == "hsi_manila_agent_04" and day_index == 4 else 0
                    overtime_minutes = 45 if username == "hsi_manila_agent_05" and day_index == 7 else 0
                    start_dt = timezone.make_aware(
                        datetime.combine(workday, shift.start_time), current_tz
                    )
                    end_day = workday + timedelta(days=1) if shift.end_time <= shift.start_time else workday
                    end_dt = timezone.make_aware(
                        datetime.combine(end_day, shift.end_time), current_tz
                    )
                    time_in = start_dt + timedelta(minutes=late_minutes)
                    time_out = end_dt + timedelta(minutes=overtime_minutes)

                AttendanceRecord.objects.get_or_create(
                    employee=employee,
                    attendance_date=workday,
                    segment_number=1,
                    defaults={
                        "assignment": assignment,
                        "clock_shift": shift,
                        "clock_in_mode": AttendanceRecord.ClockInMode.SCHEDULED,
                        "time_in": time_in,
                        "time_out": time_out,
                        "late_minutes": late_minutes,
                        "overtime_minutes": overtime_minutes,
                        "status": status,
                        "remarks": "Synthetic HSIS Manila demo attendance; not actual employee time data.",
                    },
                )
