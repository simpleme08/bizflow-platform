from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import LeaveApplication, LeaveType
from apps.organization.models import Organization, OrganizationMembership


class ReportsLeaveDateRangeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="reports-hr",
            password="ReportsTest123!",
        )
        self.organization = Organization.objects.create(
            name="Reports Test Org",
            slug="reports-test-org",
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.HR,
            is_active=True,
        )
        self.employee = Employee.objects.create(
            employee_number="REPORTS-001",
            user=self.user,
            organization=self.organization,
            first_name="Report",
            last_name="Tester",
            is_active=True,
        )
        self.leave_type = LeaveType.objects.create(
            name="Annual Leave",
            code="REPORTS-AL",
            annual_credits="15.00",
        )
        self.client.force_login(self.user)

    def create_leave(self, start_date, end_date):
        return LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date=start_date,
            end_date=end_date,
            total_days="1.00",
            reason="Test leave",
        )

    def test_start_filter_includes_leave_already_in_progress(self):
        self.create_leave(date(2026, 12, 1), date(2026, 12, 12))
        self.create_leave(date(2026, 11, 10), date(2026, 11, 20))

        response = self.client.get(
            "/api/reports/",
            {"start": "2026-12-10"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["leave"]["total"], 1)

    def test_end_filter_includes_leave_that_starts_before_end_and_continues_after(self):
        self.create_leave(date(2026, 12, 10), date(2026, 12, 20))
        self.create_leave(date(2026, 12, 21), date(2026, 12, 24))

        response = self.client.get(
            "/api/reports/",
            {"end": "2026-12-15"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["leave"]["total"], 1)

    def test_reports_do_not_include_another_organizations_leave(self):
        other_user = get_user_model().objects.create_user(username="other-reports-user")
        other_organization = Organization.objects.create(
            name="Other Reports Org",
            slug="other-reports-org",
        )
        other_employee = Employee.objects.create(
            employee_number="OTHER-REPORTS-001",
            user=other_user,
            organization=other_organization,
            first_name="Other",
            last_name="Employee",
            is_active=True,
        )
        LeaveApplication.objects.create(
            employee=other_employee,
            leave_type=self.leave_type,
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 12),
            total_days="1.00",
            reason="Other tenant leave",
        )

        response = self.client.get("/api/reports/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["leave"]["total"], 0)

    def test_attendance_summary_counts_employee_days_not_segments(self):
        first_day = date(2026, 12, 10)
        second_day = date(2026, 12, 11)
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=first_day,
            segment_number=1,
            status=AttendanceRecord.Status.PRESENT,
            late_minutes=10,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=first_day,
            segment_number=2,
            status=AttendanceRecord.Status.ABSENT,
            overtime_minutes=15,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=second_day,
            segment_number=1,
            status=AttendanceRecord.Status.ABSENT,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=second_day,
            segment_number=2,
            status=AttendanceRecord.Status.ABSENT,
        )

        response = self.client.get('/api/reports/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['attendance'], {
            'total': 2,
            'present': 1,
            'absent': 1,
            'late_minutes': 10,
            'overtime_minutes': 15,
        })

    def test_sme_without_payroll_permission_does_not_receive_payroll_metrics(self):
        membership = self.organization.memberships.get(user=self.user)
        membership.role = OrganizationMembership.Role.SME
        membership.save(update_fields=("role", "updated_at"))

        response = self.client.get("/api/reports/")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("payroll", response.json())
        self.assertNotIn("payroll_review_or_blocked_periods", response.json()["exceptions"])

    def test_employee_without_report_permission_is_denied(self):
        membership = self.organization.memberships.get(user=self.user)
        membership.role = OrganizationMembership.Role.EMPLOYEE
        membership.save(update_fields=("role", "updated_at"))

        response = self.client.get("/api/reports/")

        self.assertEqual(response.status_code, 403)
