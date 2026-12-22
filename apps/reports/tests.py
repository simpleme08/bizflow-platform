from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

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
