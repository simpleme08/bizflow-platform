from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import ApprovalRequest, ProfileChangeRequest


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
