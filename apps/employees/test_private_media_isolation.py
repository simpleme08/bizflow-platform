from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.employees.models import Employee, EmployeeDocument
from apps.organization.models import Organization, OrganizationMembership


class EmployeeDocumentTenantIsolationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(
            name='Document Tenant A',
            slug='document-tenant-a',
        )
        self.other_organization = Organization.objects.create(
            name='Document Tenant B',
            slug='document-tenant-b',
        )
        self.viewer = User.objects.create_user(username='document-tenant-viewer')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.viewer,
            role=OrganizationMembership.Role.EMPLOYEE,
            is_active=True,
        )
        employee_user = User.objects.create_user(username='document-tenant-owner')
        self.employee = Employee.objects.create(
            employee_number='DOC-TENANT-A-001',
            user=employee_user,
            organization=self.organization,
            first_name='Tenant',
            last_name='Employee',
        )
        self.document = EmployeeDocument.objects.create(
            employee=self.employee,
            document_type='Identity',
            name='Private identity document',
        )

        other_employee_user = User.objects.create_user(username='document-other-owner')
        other_employee = Employee.objects.create(
            employee_number='DOC-TENANT-B-001',
            user=other_employee_user,
            organization=self.other_organization,
            first_name='Other',
            last_name='Employee',
        )
        self.other_document = EmployeeDocument.objects.create(
            employee=other_employee,
            document_type='Identity',
            name='Other tenant identity document',
        )

    def document_url(self, document, employee):
        return (
            f'/api/employees/{employee.id}/documents/'
            f'{document.id}/file/'
        )

    def test_employee_without_hr_permission_cannot_download_another_employees_document(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            self.document_url(self.document, self.employee)
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_document_from_another_organization_is_not_found(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            self.document_url(
                self.other_document,
                self.other_document.employee,
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_organization_membership_cannot_download_employee_document(self):
        membership = self.viewer.organization_memberships.get(
            organization=self.organization
        )
        membership.is_active = False
        membership.save(update_fields=('is_active', 'updated_at'))
        self.client.force_login(self.viewer)

        response = self.client.get(
            self.document_url(self.document, self.employee)
        )

        self.assertEqual(response.status_code, 403)
