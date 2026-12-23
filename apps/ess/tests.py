from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import LeaveApplication, LeaveType
from apps.organization.models import Organization, OrganizationMembership


class EmployeeSelfServiceSummaryTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='ess-employee',
            password='test-password',
        )
        self.organization = Organization.objects.create(
            name='ESS Summary Co',
            slug='ess-summary',
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=user,
            role=OrganizationMembership.Role.EMPLOYEE,
            is_active=True,
        )
        self.employee = Employee.objects.create(
            employee_number='EMP-ESS-000001',
            user=user,
            organization=self.organization,
            first_name='Alex',
            last_name='Reyes',
        )
        self.client.force_login(user)

    def test_summary_counts_distinct_attendance_days_and_all_leave_records(self):
        today = date(2026, 12, 23)
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=today,
            segment_number=1,
            status=AttendanceRecord.Status.PRESENT,
            late_minutes=12,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=today,
            segment_number=2,
            status=AttendanceRecord.Status.PRESENT,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=today - timedelta(days=1),
            status=AttendanceRecord.Status.PRESENT,
        )

        leave_type = LeaveType.objects.create(name='Vacation', code='VAC')
        for index in range(21):
            LeaveApplication.objects.create(
                employee=self.employee,
                leave_type=leave_type,
                start_date=today + timedelta(days=index + 1),
                end_date=today + timedelta(days=index + 1),
                total_days=Decimal('1.00'),
                reason='ESS summary test',
                status=LeaveApplication.Status.PENDING,
            )
        LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=leave_type,
            start_date=today + timedelta(days=30),
            end_date=today + timedelta(days=31),
            total_days=Decimal('2.50'),
            reason='Approved ESS summary test',
            status=LeaveApplication.Status.APPROVED,
        )

        response = self.client.get('/api/ess/')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['attendance_summary'], {
            'present_days': 2,
            'late_days': 1,
        })
        self.assertEqual(data['leave_summary'], {
            'pending_count': 21,
            'approved_days': '2.50',
        })
        self.assertEqual(len(data['leave']), 20)
