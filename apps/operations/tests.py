from django.contrib.auth import get_user_model
from django.test import TestCase
from unittest.mock import patch

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import Announcement, ApprovalRequest, ProfileChangeRequest


class ApprovalSeparationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username='operations-owner', password='password')
        self.organization = Organization.objects.create(name='Operations Co', slug='operations-co')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.OWNER,
        )
        self.employee = Employee.objects.create(
            employee_number='OPS-001',
            user=self.user,
            organization=self.organization,
            first_name='Operations',
            last_name='Owner',
        )
        self.client.force_login(self.user)

    def test_requester_cannot_decide_own_approval(self):
        approval = ApprovalRequest.objects.create(
            organization=self.organization,
            requester=self.user,
            approver=self.user,
            category='COMPENSATION',
            title='Own approval',
        )

        response = self.client.post(
            f'/api/operations/approvals/{approval.id}/decision/',
            data='{"decision": "approve"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)

    def test_employee_cannot_decide_own_profile_change_request(self):
        request = ProfileChangeRequest.objects.create(
            employee=self.employee,
            requested_changes={'first_name': 'Changed'},
        )

        response = self.client.post(
            f'/api/operations/profile-requests/{request.id}/decision/',
            data='{"decision": "approve"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
        request.refresh_from_db()
        self.assertEqual(request.status, ProfileChangeRequest.Status.PENDING)

    @patch('apps.operations.views.record_audit', side_effect=RuntimeError('audit unavailable'))
    def test_approval_decision_rolls_back_when_audit_write_fails(self, mocked_audit):
        approver = get_user_model().objects.create_user(username='approval-approver', password='password')
        ApprovalRequest.objects.create(
            organization=self.organization,
            requester=get_user_model().objects.create_user(username='approval-requester'),
            approver=approver,
            category='COMPENSATION',
            title='Salary change',
        )
        approval = ApprovalRequest.objects.get(title='Salary change')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=approver,
            role=OrganizationMembership.Role.OWNER,
        )
        self.client.force_login(approver)

        with self.assertRaises(RuntimeError):
            self.client.post(
                f'/api/operations/approvals/{approval.id}/decision/',
                data='{"decision": "approve"}',
                content_type='application/json',
            )

        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)

    def test_employee_without_management_permission_cannot_be_assigned_as_approver(self):
        employee_approver = get_user_model().objects.create_user(
            username='ordinary-employee-approver', password='password',
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=employee_approver,
            role=OrganizationMembership.Role.EMPLOYEE,
        )

        response = self.client.post(
            '/api/operations/',
            data={
                'kind': 'approval',
                'approver_id': str(employee_approver.id),
                'category': 'COMPENSATION',
                'title': 'Salary change',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ApprovalRequest.objects.filter(title='Salary change').exists())

    @patch('apps.operations.views.record_audit', side_effect=RuntimeError('audit unavailable'))
    def test_operations_creation_rolls_back_when_audit_write_fails(self, mocked_audit):
        with self.assertRaises(RuntimeError):
            self.client.post(
                '/api/operations/',
                data='{"kind":"announcement","title":"Policy update","message":"Read the policy"}',
                content_type='application/json',
            )
        self.assertFalse(Announcement.objects.filter(title='Policy update').exists())
