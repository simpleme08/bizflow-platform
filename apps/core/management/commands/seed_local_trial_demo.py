from datetime import date, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.attendance.services import AttendanceCalculator
from apps.employees.models import Employee, EmployeeAssignment
from apps.leave.models import EmployeeLeaveBalance, LeaveApplication, LeaveType
from apps.organization.models import Organization
from apps.payroll.models import EmployeeSalary, PayrollPeriod, PayrollRecord
from apps.training.models import (
    EmployeeCompetency,
    TrainingCertificate,
    TrainingCompetency,
    TrainingCourse,
    TrainingEnrollment,
    TrainingSession,
)
from apps.workforce.models import ShiftTemplate


DEMO_PEOPLE = {
    "EMP-000001": "demo.juan",
    "EMP-000002": "demo.maria",
    "EMP-000003": "demo.carlo",
    "EMP-000004": "demo.liza",
    "EMP-000005": "demo.paolo",
    "EMP-000006": "demo.nina",
    "EMP-000007": "demo.ramon",
    "EMP-000008": "demo.sofia",
    "DEMO-EMPLOYEE": "demo_employee",
    "DEMO-MANAGER": "demo_manager",
}
DEMO_ROLES = {"demo_superuser", "demo_hr", "demo_sme", "demo_manager", "demo_employee"}
WORKDAYS = tuple(
    day for offset in range(30)
    if (day := date(2026, 9, 1) + timedelta(days=offset)).weekday() < 5
)


class Command(BaseCommand):
    help = "Seed the disposable local BizFlow trial dataset."

    @transaction.atomic
    def handle(self, *args, **options):
        self._validate_target()
        self._validate_existing_demo_data()
        call_command("seed_demo")
        organization = Organization.objects.get(slug="default")
        User = get_user_model()
        hr_user = User.objects.get(username="demo_hr")
        checker = User.objects.get(username="demo_superuser")

        manager_created = self._seed_manager(organization, User.objects.get(username="demo_manager"))
        # The base seed ran before the manager profile existed on the first pass.
        # Run it once more only on that first pass to include the new manager record.
        if manager_created:
            call_command("seed_demo")
        self._seed_training(organization, User.objects.get(username="demo_sme"))
        self._seed_payroll(organization, hr_user, checker)
        self._seed_attendance(organization)
        self._seed_leave(organization)

        self.stdout.write(self.style.SUCCESS(
            "Local trial demo ready: 10 employees, September attendance, "
            "approved and draft payroll periods, pending leave requests, and L&D scenarios."
        ))

    def _validate_target(self):
        if getattr(settings, "ENVIRONMENT", "").lower() != "development":
            raise CommandError("Local trial seeding is allowed only in development mode.")

        database = settings.DATABASES["default"]
        engine = database.get("ENGINE", "")
        host = (database.get("HOST") or "").lower()
        if engine != "django.db.backends.sqlite3" and host not in ("", "localhost", "127.0.0.1", "::1"):
            raise CommandError(
                "Local trial seeding requires SQLite or a database hosted on this computer."
            )

    def _validate_existing_demo_data(self):
        organization = Organization.objects.filter(slug="default").first()
        if organization:
            if organization.name != "Default Organization":
                raise CommandError(
                    "The default organization is not the disposable demo organization; refusing to seed."
                )
            for employee in Employee.objects.filter(organization=organization).select_related("user"):
                expected_username = DEMO_PEOPLE.get(employee.employee_number)
                if not expected_username or not employee.user_id or employee.user.username != expected_username:
                    raise CommandError(
                        "Default Organization contains non-demo employee data; use a fresh local database."
                    )

        User = get_user_model()
        usernames = set(DEMO_PEOPLE.values()) | DEMO_ROLES
        for user in User.objects.filter(username__in=usernames).prefetch_related("organization_memberships"):
            try:
                employee_profile = user.employee_profile
            except Employee.DoesNotExist:
                employee_profile = None
            if employee_profile and (
                organization is None or employee_profile.organization_id != organization.id
            ):
                raise CommandError(
                    f"Demo account {user.username} is already linked to an employee in another organization."
                )
            if organization is None:
                raise CommandError(
                    f"Demo account {user.username} already exists without the local demo organization; refusing to reuse it."
                )
            if not user.organization_memberships.filter(organization=organization).exists():
                raise CommandError(
                    f"Demo account {user.username} is not a member of the default demo organization; refusing to reuse it."
                )
            if user.organization_memberships.exclude(organization=organization).exists():
                raise CommandError(
                    f"Demo account {user.username} already belongs to another organization; refusing to reuse it."
                )
            if user.username == "demo_superuser" and not (user.is_staff and user.is_superuser):
                raise CommandError(
                    "The existing demo_superuser account is not already a Django superuser; refusing to elevate it."
                )

    def _seed_manager(self, organization, manager_user):
        manager, created = Employee.objects.update_or_create(
            employee_number="DEMO-MANAGER",
            defaults={
                "user": manager_user,
                "organization": organization,
                "first_name": "Miguel",
                "last_name": "Torres",
                "status": Employee.Status.REGULAR,
                "is_active": True,
            },
        )
        day_shift = ShiftTemplate.objects.get(name="Day Shift")
        EmployeeAssignment.objects.update_or_create(
            employee=manager,
            shift_template=day_shift,
            start_date=date(2026, 1, 1),
            defaults={"is_primary": True},
        )
        EmployeeSalary.objects.update_or_create(
            employee=manager,
            defaults={"basic_salary": Decimal("60000.00"), "effective_date": date(2026, 1, 1)},
        )
        for employee in organization.employees.filter(
            employee_number__in=("EMP-000001", "EMP-000003", "EMP-000005")
        ):
            if employee.manager_id and employee.manager_id != manager.id:
                raise CommandError(
                    f"{employee.employee_number} already has a different manager; refusing to overwrite."
                )
            employee.manager = manager
            employee.save(update_fields=("manager", "updated_at"))
        return created


    def _seed_training(self, organization, instructor):
        competency = TrainingCompetency.objects.filter(
            organization=organization, name="Workplace Safety"
        ).first()
        if competency is None:
            competency = TrainingCompetency(
                organization=organization,
                name="Workplace Safety",
                description="Applies safe work practices and responds appropriately to common workplace hazards.",
            )
            competency.full_clean()
            competency.save()

        course = TrainingCourse.objects.filter(
            organization=organization, title="Workplace Safety Essentials"
        ).first()
        if course is None:
            course = TrainingCourse(
                organization=organization,
                title="Workplace Safety Essentials",
                category="Safety & Compliance",
                description="A practical introduction to safe work practices and incident response.",
                learning_objectives="Identify common hazards, follow reporting procedures, and apply basic response steps.",
                duration_minutes=120,
                mandatory=True,
                certificate_valid_days=365,
                status=TrainingCourse.Status.PUBLISHED,
                instructor=instructor,
                created_by=instructor,
            )
            course.full_clean()
            course.save()
        course.competencies.add(competency)
        if course.status != TrainingCourse.Status.PUBLISHED:
            return

        now = timezone.now()
        completed_session = TrainingSession.objects.filter(
            course=course, location="Demo Training Room - Completed"
        ).first()
        if completed_session is None:
            completed_ends_at = now - timedelta(days=7)
            completed_session = TrainingSession(
                course=course,
                starts_at=completed_ends_at - timedelta(hours=2),
                ends_at=completed_ends_at,
                capacity=10,
                location="Demo Training Room - Completed",
                delivery_mode="IN_PERSON",
                status=TrainingSession.Status.COMPLETED,
            )
            completed_session.full_clean()
            completed_session.save()

        limited_session = TrainingSession.objects.filter(
            course=course, location="Demo Training Room - Limited"
        ).first()
        if limited_session is None:
            starts_at = timezone.make_aware(datetime.combine(
                timezone.localdate() + timedelta(days=1),
                datetime.min.time().replace(hour=9),
            ))
            limited_session = TrainingSession(
                course=course,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(hours=2),
                capacity=1,
                location="Demo Training Room - Limited",
                delivery_mode="IN_PERSON",
                status=TrainingSession.Status.SCHEDULED,
            )
            limited_session.full_clean()
            limited_session.save()

        open_session = TrainingSession.objects.filter(
            course=course, location="Demo Training Room - Open"
        ).first()
        if open_session is None:
            starts_at = timezone.make_aware(datetime.combine(
                timezone.localdate() + timedelta(days=3),
                datetime.min.time().replace(hour=9),
            ))
            open_session = TrainingSession(
                course=course,
                starts_at=starts_at,
                ends_at=starts_at + timedelta(hours=2),
                capacity=5,
                location="Demo Training Room - Open",
                delivery_mode="IN_PERSON",
                status=TrainingSession.Status.SCHEDULED,
            )
            open_session.full_clean()
            open_session.save()

        juan = organization.employees.get(employee_number="EMP-000001")
        completed_enrollment = TrainingEnrollment.objects.filter(
            session=completed_session, employee=juan
        ).first()
        if completed_enrollment is None and completed_session.status == TrainingSession.Status.COMPLETED:
            completed_enrollment = TrainingEnrollment(
                session=completed_session,
                employee=juan,
                status=TrainingEnrollment.Status.COMPLETED,
                enrolled_at=completed_session.starts_at,
                completed_at=completed_session.ends_at,
                attendance_minutes=course.duration_minutes,
                assessment_score=Decimal("92.00"),
                feedback="Completed the safety assessment successfully.",
            )
            completed_enrollment.full_clean()
            completed_enrollment.save()

        if completed_enrollment and completed_enrollment.status == TrainingEnrollment.Status.COMPLETED:
            certificate = TrainingCertificate.objects.filter(
                enrollment=completed_enrollment
            ).first()
            if certificate is None:
                certificate = TrainingCertificate(
                    enrollment=completed_enrollment,
                    certificate_number=f"BF-{str(organization.pk).replace('-', '')[:8]}-TR-001",
                    issued_at=completed_enrollment.completed_at,
                    expires_at=completed_enrollment.completed_at + timedelta(days=365),
                )
                certificate.full_clean()
                certificate.save()

            award = EmployeeCompetency.objects.filter(
                employee=juan, competency=competency
            ).first()
            if award is None:
                award = EmployeeCompetency(
                    employee=juan,
                    competency=competency,
                    proficiency=4,
                    verified_at=completed_enrollment.completed_at,
                    verified_by=instructor,
                    source_enrollment=completed_enrollment,
                )
                award.full_clean()
                award.save()

        maria = organization.employees.get(employee_number="EMP-000002")
        if (
            limited_session.status == TrainingSession.Status.SCHEDULED
            and not TrainingEnrollment.objects.filter(session=limited_session, employee=maria).exists()
        ):
            enrollment = TrainingEnrollment(
                session=limited_session,
                employee=maria,
                status=TrainingEnrollment.Status.ENROLLED,
                enrolled_at=now,
            )
            enrollment.full_clean()
            enrollment.save()

    def _seed_payroll(self, organization, processor, checker):
        period_specs = (
            (date(2026, 9, 1), date(2026, 9, 15), "September 1-15, 2026 — Approved", PayrollPeriod.Status.APPROVED),
            (date(2026, 9, 16), date(2026, 9, 30), "September 16-30, 2026 — Draft", PayrollPeriod.Status.OPEN),
        )
        status_rank = {
            PayrollPeriod.Status.OPEN: 0,
            PayrollPeriod.Status.CALCULATED: 1,
            PayrollPeriod.Status.APPROVED: 2,
            PayrollPeriod.Status.PAID: 3,
        }
        employees = list(organization.employees.filter(is_active=True).select_related("salary"))

        for start, end, name, desired_status in period_specs:
            period, created = PayrollPeriod.objects.get_or_create(
                organization=organization,
                start_date=start,
                end_date=end,
                defaults={
                    "name": name,
                    "frequency": PayrollPeriod.Frequency.SEMI_MONTHLY,
                    "status": desired_status,
                    "processed_by": processor,
                    "approved_by": checker if desired_status == PayrollPeriod.Status.APPROVED else None,
                    "confidence_status": "READY",
                    "confidence_summary": {"demo": True, "synthetic": True, "attendance_complete": True},
                },
            )
            if not created and status_rank[period.status] < status_rank[desired_status]:
                period.status = desired_status
                period.name = name
                period.processed_by = period.processed_by or processor
                period.approved_by = checker
                period.confidence_status = "READY"
                period.confidence_summary = {"demo": True, "synthetic": True, "attendance_complete": True}
                period.save(update_fields=(
                    "status", "name", "processed_by", "approved_by",
                    "confidence_status", "confidence_summary", "updated_at",
                ))

            record_status = (
                PayrollRecord.Status.PAID
                if period.status == PayrollPeriod.Status.PAID
                else PayrollRecord.Status.APPROVED
                if period.status == PayrollPeriod.Status.APPROVED
                else PayrollRecord.Status.DRAFT
            )
            for employee in employees:
                monthly_salary = employee.salary.basic_salary if hasattr(employee, "salary") else Decimal("30000.00")
                basic = (monthly_salary / Decimal("2")).quantize(Decimal("0.01"))
                overtime = Decimal("500.00") if employee.employee_number in ("EMP-000001", "EMP-000007") else Decimal("250.00")
                late = Decimal("100.00") if employee.employee_number in ("EMP-000001", "EMP-000003") else Decimal("0.00")
                other = Decimal("200.00")
                values = {
                    "basic_pay": basic,
                    "overtime_pay": overtime,
                    "gross_pay": basic + overtime,
                    "late_deduction": late,
                    "other_deductions": other,
                    "net_pay": basic + overtime - late - other,
                    "status": record_status,
                    "calculation_rule_version": "DEMO-2026",
                    "calculation_snapshot": {"demo": True, "synthetic": True, "period": f"{start.isoformat()}:{end.isoformat()}"},
                }
                record = PayrollRecord.objects.filter(employee=employee, payroll_period=period).first()
                if record is None:
                    PayrollRecord.objects.create(employee=employee, payroll_period=period, **values)
                elif record.status == PayrollRecord.Status.DRAFT:
                    if record_status == PayrollRecord.Status.DRAFT:
                        for field, value in values.items():
                            setattr(record, field, value)
                        record.save()
                    elif record_status in (PayrollRecord.Status.APPROVED, PayrollRecord.Status.PAID):
                        record.status = record_status
                        record.save(update_fields=("status",))
                elif record.status == PayrollRecord.Status.APPROVED and record_status == PayrollRecord.Status.PAID:
                    record.status = PayrollRecord.Status.PAID
                    record.save(update_fields=("status",))

    def _seed_attendance(self, organization):
        employees = organization.employees.filter(is_active=True)
        for employee in employees:
            assignment = (
                employee.assignments.filter(start_date__lte=date(2026, 9, 30))
                .filter(end_date__isnull=True)
                .select_related("shift_template")
                .order_by("-is_primary", "-start_date")
                .first()
            )
            if assignment is None:
                raise CommandError(
                    f"{employee.employee_number} has no active shift assignment; attendance was not seeded."
                )
            shift = assignment.shift_template
            for attendance_day in WORKDAYS:
                start_at = datetime.combine(attendance_day, shift.start_time)
                end_day = attendance_day + timedelta(days=1) if shift.end_time <= shift.start_time else attendance_day
                end_at = datetime.combine(end_day, shift.end_time)
                late_minutes = 5 if employee.employee_number in ("EMP-000001", "EMP-000003") and attendance_day.day % 5 == 0 else 0
                overtime_minutes = 30 if employee.employee_number == "EMP-000007" and attendance_day.day % 4 == 0 else 0
                record, _ = AttendanceRecord.objects.update_or_create(
                    employee=employee,
                    attendance_date=attendance_day,
                    segment_number=1,
                    defaults={
                        "assignment": assignment,
                        "clock_shift": shift,
                        "clock_in_mode": AttendanceRecord.ClockInMode.SCHEDULED,
                        "time_in": timezone.make_aware(start_at) + timedelta(minutes=late_minutes),
                        "time_out": timezone.make_aware(end_at) + timedelta(minutes=overtime_minutes),
                        "status": AttendanceRecord.Status.PRESENT,
                        "late_minutes": late_minutes,
                        "overtime_minutes": overtime_minutes,
                        "remarks": "Synthetic local trial attendance.",
                    },
                )
                AttendanceCalculator.update_record(record)

    def _seed_leave(self, organization):
        leave_type = LeaveType.objects.get(code="VL")
        employees = {
            employee.employee_number: employee
            for employee in organization.employees.filter(is_active=True)
        }
        requests = (
            ("EMP-000001", date(2027, 1, 4), date(2027, 1, 5), "Family vacation — pending approval."),
            ("EMP-000003", date(2027, 1, 11), date(2027, 1, 12), "Personal leave — pending approval."),
            ("EMP-000005", date(2027, 1, 18), date(2027, 1, 18), "Personal appointment — pending approval."),
        )
        for employee_number, start, end, reason in requests:
            employee = employees[employee_number]
            EmployeeLeaveBalance.objects.get_or_create(
                employee=employee,
                leave_type=leave_type,
                year=2027,
                defaults={"credits": leave_type.annual_credits, "used": Decimal("0.00")},
            )
            LeaveApplication.objects.update_or_create(
                employee=employee,
                leave_type=leave_type,
                start_date=start,
                end_date=end,
                defaults={
                    "total_days": Decimal((end - start).days + 1),
                    "reason": reason,
                    "status": LeaveApplication.Status.PENDING,
                    "approver": None,
                    "approved_at": None,
                    "remarks": "",
                },
            )
