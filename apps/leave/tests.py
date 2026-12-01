from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, Client

from apps.employees.models import Employee
from apps.leave.models import EmployeeLeaveBalance, LeaveType, LeaveApplication
from apps.organization.models import Organization, OrganizationMembership


class LeaveLifecycleIntegrationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.organization = Organization.objects.create(slug='leave-org', name='Leave Org')
        self.user = User.objects.create_user(username='employee', password='Pass12345!')
        OrganizationMembership.objects.create(user=self.user, organization=self.organization, role=OrganizationMembership.Role.EMPLOYEE)
        self.approver = User.objects.create_user(username='leave-approver', password='Pass12345!')
        OrganizationMembership.objects.create(user=self.approver, organization=self.organization, role=OrganizationMembership.Role.MANAGER)
        self.employee = Employee.objects.create(employee_number='EMP-LEAVE', user=self.user, organization=self.organization, first_name='Leave', last_name='Employee', status=Employee.Status.REGULAR, is_active=True)
        self.leave_type = LeaveType.objects.create(code='VL', name='Vacation Leave', annual_credits=10)
        EmployeeLeaveBalance.objects.create(employee=self.employee, leave_type=self.leave_type, year=2026, credits=10)
        self.client.login(username='employee', password='Pass12345!')

    def test_suspended_employee_cannot_submit_leave(self):
        self.employee.status = Employee.Status.SUSPENDED
        self.employee.is_active = False
        self.employee.save(update_fields=('status', 'is_active', 'updated_at'))
        response = self.client.post('/api/leave/me/', data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-09-15', 'end_date': '2026-09-16', 'reason': 'Rest'}, content_type='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertFalse(LeaveApplication.objects.filter(employee=self.employee).exists())

    def test_leave_cannot_start_on_separation_date(self):
        self.employee.separation_date = __import__('datetime').date(2026, 9, 15)
        self.employee.save(update_fields=('separation_date', 'updated_at'))
        response = self.client.post('/api/leave/me/', data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-09-15', 'end_date': '2026-09-16', 'reason': 'Rest'}, content_type='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertFalse(LeaveApplication.objects.filter(employee=self.employee).exists())

    def test_active_employee_can_submit_leave(self):
        response = self.client.post('/api/leave/me/', data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-09-15', 'end_date': '2026-09-16', 'reason': 'Rest'}, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], LeaveApplication.Status.PENDING)

    def test_leave_request_cannot_cross_calendar_years(self):
        response = self.client.post('/api/leave/me/', data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-12-31', 'end_date': '2027-01-02', 'reason': 'New year'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('cannot cross calendar years', response.json()['detail'])
        self.assertFalse(LeaveApplication.objects.filter(employee=self.employee).exists())

    def test_overlapping_pending_leave_request_is_rejected(self):
        LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-09-15',
            end_date='2026-09-16',
            total_days=2,
            reason='Existing request',
        )
        response = self.client.post(
            '/api/leave/me/',
            data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-09-16', 'end_date': '2026-09-17', 'reason': 'Overlap'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(LeaveApplication.objects.filter(employee=self.employee).count(), 1)

    def test_pending_leave_requests_count_against_available_balance(self):
        LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-10-01',
            end_date='2026-10-08',
            total_days=8,
            reason='Existing request',
        )
        response = self.client.post(
            '/api/leave/',
            data={'leave_type_id': str(self.leave_type.id), 'start_date': '2026-10-20', 'end_date': '2026-10-22', 'reason': 'Additional leave'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(LeaveApplication.objects.filter(employee=self.employee).count(), 1)

    def test_overlapping_pending_leave_cannot_be_approved_after_another_is_approved(self):
        first = LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-09-15',
            end_date='2026-09-17',
            total_days=3,
            reason='First request',
        )
        second = LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-09-16',
            end_date='2026-09-18',
            total_days=3,
            reason='Overlapping request',
        )
        first.approve(self.approver)
        with self.assertRaisesMessage(ValidationError, 'overlaps an already approved'):
            second.approve(self.approver)
        second.refresh_from_db()
        self.assertEqual(second.status, LeaveApplication.Status.PENDING)
        balance = EmployeeLeaveBalance.objects.get(employee=self.employee, leave_type=self.leave_type, year=2026)
        self.assertEqual(balance.used, 3)

    def test_approved_leave_cannot_be_approved_twice(self):
        application = LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-09-15',
            end_date='2026-09-16',
            total_days=2,
            reason='Rest',
        )
        application.approve(self.approver)
        with self.assertRaises(ValidationError):
            application.approve(self.approver)
        balance = EmployeeLeaveBalance.objects.get(employee=self.employee, leave_type=self.leave_type, year=2026)
        self.assertEqual(balance.used, 2)

    def test_employee_cannot_approve_their_own_leave_request(self):
        membership = OrganizationMembership.objects.get(user=self.user, organization=self.organization)
        membership.role = OrganizationMembership.Role.MANAGER
        membership.save(update_fields=('role', 'updated_at'))
        application = LeaveApplication.objects.create(
            employee=self.employee,
            leave_type=self.leave_type,
            start_date='2026-09-15',
            end_date='2026-09-16',
            total_days=2,
            reason='Rest',
        )

        response = self.client.post(
            f'/api/leave/{application.id}/decision/',
            data='{"decision": "approve"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        application.refresh_from_db()
        self.assertEqual(application.status, LeaveApplication.Status.PENDING)
