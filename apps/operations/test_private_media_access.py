from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership
from apps.operations.models import EmployeeDocument


class EmployeePolicyDocumentAccessTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(name='Policy Access', slug='policy-access')
        self.user = User.objects.create_user(username='policy-employee', password='password')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        self.employee = Employee.objects.create(
            organization=self.organization,
            user=self.user,
            employee_number='POL-001',
            first_name='Policy',
            last_name='Employee',
        )
        self.document = EmployeeDocument.objects.create(
            organization=self.organization,
            title='Employee Handbook',
            status=EmployeeDocument.Status.PUBLISHED,
            file=SimpleUploadedFile('handbook.pdf', b'%PDF-1.4 test document'),
        )
        self.client.login(username='policy-employee', password='password')

    def test_active_employee_can_download_published_organization_policy(self):
        response = self.client.get(f'/api/employee-documents/{self.document.id}/file/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Content-Disposition'].split(';')[0], 'attachment')

    def test_inactive_employee_cannot_download_published_policy(self):
        self.employee.is_active = False
        self.employee.save(update_fields=('is_active', 'updated_at'))
        response = self.client.get(f'/api/employee-documents/{self.document.id}/file/')
        self.assertEqual(response.status_code, 403)
