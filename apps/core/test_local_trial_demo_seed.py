import os
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import LeaveApplication
from apps.organization.models import Organization, OrganizationMembership
from apps.payroll.models import PayrollPeriod, PayrollRecord
from apps.training.models import (
    EmployeeCompetency,
    TrainingCertificate,
    TrainingCourse,
    TrainingEnrollment,
    TrainingSession,
)


class LocalTrialDemoSeedTests(TransactionTestCase):
    def run_seed(self):
        with override_settings(ENVIRONMENT="development"):
            with patch.dict(
                os.environ,
                {
                    "BIZFLOW_DEMO_PASSWORD": "LocalTrialDemo!2026",
                    "BIZFLOW_DEMO_RESET_PASSWORDS": "false",
                },
                clear=False,
            ):
                call_command("seed_local_trial_demo", verbosity=0)

    def test_refuses_production_environment_before_writing_data(self):
        organization_count = Organization.objects.count()
        user_count = get_user_model().objects.count()
        with override_settings(ENVIRONMENT="production"):
            with patch.dict(os.environ, {"DJANGO_ENV": "production"}, clear=False):
                with self.assertRaises(CommandError):
                    call_command("seed_local_trial_demo", verbosity=0)

        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertEqual(get_user_model().objects.count(), user_count)

    def test_refuses_to_reuse_an_orphaned_demo_username(self):
        get_user_model().objects.create_user(username="demo_hr", password="Unverified!2026")

        with self.assertRaises(CommandError):
            self.run_seed()

        self.assertFalse(Organization.objects.filter(slug="default").exists())

    def test_refuses_to_reassign_an_existing_demo_employee_from_another_organization(self):
        User = get_user_model()
        other_organization = Organization.objects.create(
            name="Existing Organization", slug="existing-organization"
        )
        employee_user = User.objects.create_user(username="demo.juan")
        Employee.objects.create(
            employee_number="EMP-000001",
            user=employee_user,
            organization=other_organization,
            first_name="Existing",
            last_name="Employee",
            is_active=True,
        )

        with self.assertRaises(CommandError):
            self.run_seed()

        self.assertFalse(Organization.objects.filter(slug="default").exists())
        self.assertTrue(
            Employee.objects.filter(
                employee_number="EMP-000001", organization=other_organization
            ).exists()
        )

    def test_rolls_back_all_seed_writes_when_a_later_step_fails(self):
        organization_count = Organization.objects.count()
        user_count = get_user_model().objects.count()
        with patch(
            "apps.core.management.commands.seed_local_trial_demo.Command._seed_attendance",
            side_effect=RuntimeError("simulated attendance failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated attendance failure"):
                self.run_seed()

        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertEqual(get_user_model().objects.count(), user_count)

    def test_refuses_remote_database_before_writing_data(self):
        from django.conf import settings

        organization_count = Organization.objects.count()
        user_count = get_user_model().objects.count()
        database = settings.DATABASES["default"].copy()
        database["HOST"] = "db.example.com"
        with override_settings(
            ENVIRONMENT="development",
            DATABASES={"default": database},
        ):
            with self.assertRaises(CommandError):
                call_command("seed_local_trial_demo", verbosity=0)

        self.assertEqual(Organization.objects.count(), organization_count)
        self.assertEqual(get_user_model().objects.count(), user_count)

    def test_seeds_expected_payroll_attendance_leave_and_preserves_passwords_on_rerun(self):
        User = get_user_model()
        organization = Organization.objects.create(
            name="Default Organization", slug="default"
        )
        existing_hr = User.objects.create_user(
            username="demo_hr", password="KeepThisPassword!2026"
        )
        OrganizationMembership.objects.create(
            organization=organization,
            user=existing_hr,
            role=OrganizationMembership.Role.HR,
        )

        self.run_seed()

        organization = Organization.objects.get(slug="default")
        approved_period = PayrollPeriod.objects.get(
            organization=organization,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
        )
        draft_period = PayrollPeriod.objects.get(
            organization=organization,
            start_date=date(2026, 9, 16),
            end_date=date(2026, 9, 30),
        )
        self.assertEqual(approved_period.status, PayrollPeriod.Status.APPROVED)
        self.assertIsNotNone(approved_period.approved_by_id)
        self.assertIsNone(approved_period.paid_by_id)
        self.assertEqual(draft_period.status, PayrollPeriod.Status.OPEN)
        employee_count = Employee.objects.filter(
            organization=organization, is_active=True
        ).count()
        manager_employee = Employee.objects.get(employee_number="DEMO-MANAGER")
        self.assertEqual(manager_employee.direct_reports.count(), 3)
        clock_employee = Employee.objects.get(employee_number="DEMO-EMPLOYEE")
        self.assertTrue(
            clock_employee.assignments.filter(
                start_date__lte=timezone.localdate(), end_date__isnull=True
            ).exists()
        )
        self.assertFalse(
            AttendanceRecord.objects.filter(
                employee=clock_employee, attendance_date=timezone.localdate()
            ).exists()
        )
        self.assertEqual(
            manager_employee.user.organization_memberships.get(organization=organization).role,
            "MANAGER",
        )
        course = TrainingCourse.objects.get(
            organization=organization, title="Workplace Safety Essentials"
        )
        self.assertEqual(course.instructor.username, "demo_sme")
        self.assertEqual(course.status, TrainingCourse.Status.PUBLISHED)
        completed_session = TrainingSession.objects.get(
            course=course, location="Demo Training Room - Completed"
        )
        limited_session = TrainingSession.objects.get(
            course=course, location="Demo Training Room - Limited"
        )
        open_session = TrainingSession.objects.get(
            course=course, location="Demo Training Room - Open"
        )
        self.assertEqual(
            TrainingEnrollment.objects.get(
                session=completed_session,
                employee__employee_number="EMP-000001",
            ).status,
            TrainingEnrollment.Status.COMPLETED,
        )
        self.assertTrue(
            TrainingCertificate.objects.filter(
                enrollment__session=completed_session,
                enrollment__employee__employee_number="EMP-000001",
            ).exists()
        )
        self.assertTrue(
            EmployeeCompetency.objects.filter(
                employee__employee_number="EMP-000001",
                competency__name="Workplace Safety",
            ).exists()
        )
        self.assertEqual(limited_session.capacity, 1)
        self.assertEqual(
            limited_session.enrollments.filter(status=TrainingEnrollment.Status.ENROLLED).count(),
            1,
        )
        self.assertEqual(open_session.capacity, 5)
        self.assertFalse(open_session.enrollments.exists())
        self.assertEqual(
            PayrollRecord.objects.filter(
                payroll_period=approved_period, status=PayrollRecord.Status.APPROVED
            ).count(),
            employee_count,
        )
        self.assertEqual(
            PayrollRecord.objects.filter(
                payroll_period=draft_period, status=PayrollRecord.Status.DRAFT
            ).count(),
            employee_count,
        )
        self.assertEqual(
            AttendanceRecord.objects.filter(
                employee__organization=organization,
                attendance_date__range=(date(2026, 9, 16), date(2026, 9, 30)),
            ).count(),
            employee_count * 11,
        )
        self.assertEqual(
            LeaveApplication.objects.filter(
                employee__organization=organization,
                status=LeaveApplication.Status.PENDING,
            ).count(),
            3,
        )
        self.assertTrue(existing_hr.check_password("KeepThisPassword!2026"))

        checker = get_user_model().objects.get(username="demo_superuser")
        approved_period.status = PayrollPeriod.Status.PAID
        approved_period.paid_by = checker
        approved_period.save(update_fields=("status", "paid_by", "updated_at"))
        for record in approved_period.records.all():
            record.status = PayrollRecord.Status.PAID
            record.save(update_fields=("status",))

        attendance_count = AttendanceRecord.objects.filter(
            employee__organization=organization
        ).count()
        payroll_count = PayrollRecord.objects.filter(
            payroll_period__organization=organization
        ).count()
        training_counts = (
            TrainingCourse.objects.filter(organization=organization).count(),
            TrainingSession.objects.filter(course__organization=organization).count(),
            TrainingEnrollment.objects.filter(session__course__organization=organization).count(),
            TrainingCertificate.objects.filter(enrollment__session__course__organization=organization).count(),
            EmployeeCompetency.objects.filter(employee__organization=organization).count(),
        )

        self.run_seed()

        self.assertEqual(
            AttendanceRecord.objects.filter(employee__organization=organization).count(),
            attendance_count,
        )
        self.assertEqual(
            PayrollRecord.objects.filter(payroll_period__organization=organization).count(),
            payroll_count,
        )
        self.assertEqual(
            (
                TrainingCourse.objects.filter(organization=organization).count(),
                TrainingSession.objects.filter(course__organization=organization).count(),
                TrainingEnrollment.objects.filter(session__course__organization=organization).count(),
                TrainingCertificate.objects.filter(enrollment__session__course__organization=organization).count(),
                EmployeeCompetency.objects.filter(employee__organization=organization).count(),
            ),
            training_counts,
        )
        self.assertEqual(
            LeaveApplication.objects.filter(
                employee__organization=organization,
                status=LeaveApplication.Status.PENDING,
            ).count(),
            3,
        )
        approved_period.refresh_from_db()
        self.assertEqual(approved_period.status, PayrollPeriod.Status.PAID)
        self.assertEqual(
            approved_period.records.filter(status=PayrollRecord.Status.PAID).count(),
            employee_count,
        )
        existing_hr.refresh_from_db()
        self.assertTrue(existing_hr.check_password("KeepThisPassword!2026"))
