from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.organization.models import Organization, OrganizationMembership
from apps.workforce.models import ShiftTemplate

from .models import Employee, EmployeeAssignment, EmployeeDocument, EmploymentHistory


class EmployeeDirectoryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='manager', password='password')
        self.organization = Organization.objects.create(name='Acme', slug='acme')
        OrganizationMembership.objects.create(organization=self.organization, user=self.user, role='MANAGER')
        employee_user = User.objects.create_user(username='juan', password='password')
        OrganizationMembership.objects.create(organization=self.organization, user=employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(employee_number='EMP-1', user=employee_user, organization=self.organization, first_name='Juan', last_name='Cruz')
        shift = ShiftTemplate.objects.create(name='Day', start_time='08:00', end_time='17:00')
        EmployeeAssignment.objects.create(employee=self.employee, shift_template=shift, start_date='2026-01-01', is_primary=True)

    def test_directory_returns_organization_employees(self):
        self.client.login(username='manager', password='password')
        response = self.client.get('/api/employees/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['employees'][0]['name'], 'Juan Cruz')
        self.assertEqual(response.json()['employees'][0]['assignments'][0]['shift'], 'Day')

    def test_hr_can_access_employee_directory_and_profile(self):
        User = get_user_model()
        hr = User.objects.create_user(username='hr-directory', password='password')
        OrganizationMembership.objects.create(organization=self.organization, user=hr, role='HR')
        self.client.login(username='hr-directory', password='password')

        directory = self.client.get('/api/employees/')
        self.assertEqual(directory.status_code, 200)
        self.assertEqual(directory.json()['employees'][0]['name'], 'Juan Cruz')

        profile = self.client.get(f'/api/employees/{self.employee.id}/')
        self.assertEqual(profile.status_code, 200)
        self.assertIn('documents', profile.json())
        self.assertIn('history', profile.json())

    def test_self_profile_is_available(self):
        self.client.login(username='juan', password='password')
        response = self.client.get(f'/api/employees/{self.employee.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('personal_email', response.json()['employee'])

    def test_general_directory_viewer_cannot_see_sensitive_employee_documents_or_history(self):
        EmployeeDocument.objects.create(
            employee=self.employee,
            document_type='Government ID',
            name='Private identity document',
            status='ACTIVE',
        )
        EmploymentHistory.objects.create(
            employee=self.employee,
            status=EmploymentHistory.Status.REGULAR,
            effective_date='2026-01-01',
            reason='Sensitive HR reason',
        )
        self.client.login(username='manager', password='password')
        response = self.client.get(f'/api/employees/{self.employee.id}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['documents'], [])
        self.assertEqual(response.json()['history'], [])

    def test_manager_cannot_change_lifecycle(self):
        self.client.login(username='manager', password='password')
        response = self.client.post(f'/api/employees/{self.employee.id}/lifecycle/', data='{"status":"REGULAR","effective_date":"2026-09-01"}', content_type='application/json')
        self.assertEqual(response.status_code, 403)


class EmployeeLifecycleTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.hr = User.objects.create_user(username='hr', password='password')
        self.org = Organization.objects.create(name='Acme', slug='acme')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        employee_user = User.objects.create_user(username='employee', password='password')
        self.employee = Employee.objects.create(employee_number='EMP-2', user=employee_user, organization=self.org, first_name='Ana', last_name='Santos')

    def test_regularization_updates_employee_and_history(self):
        self.client.login(username='hr', password='password')
        response = self.client.post(f'/api/employees/{self.employee.id}/lifecycle/', data='{"status":"REGULAR","effective_date":"2026-09-01","reason":"Passed probation"}', content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.status, Employee.Status.REGULAR)
        self.assertEqual(str(self.employee.regularization_date), '2026-09-01')
        self.assertEqual(EmploymentHistory.objects.filter(employee=self.employee, status='REGULAR').count(), 1)

    def test_termination_deactivates_employee(self):
        self.client.login(username='hr', password='password')
        response = self.client.post(f'/api/employees/{self.employee.id}/lifecycle/', data='{"status":"TERMINATED","effective_date":"2026-09-10","reason":"End of employment"}', content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertEqual(self.employee.status, Employee.Status.TERMINATED)
        self.assertEqual(str(self.employee.separation_date), '2026-09-10')

    def test_other_organization_is_not_visible(self):
        other = Organization.objects.create(name='Other', slug='other')
        other_user = get_user_model().objects.create_user(username='otheremployee', password='password')
        other_employee = Employee.objects.create(employee_number='EMP-3', user=other_user, organization=other, first_name='Other', last_name='Person')
        self.client.login(username='hr', password='password')
        response = self.client.get(f'/api/employees/{other_employee.id}/')
        self.assertEqual(response.status_code, 404)


class EmployeeDocumentDownloadTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.employee_user = User.objects.create_user(username='document-owner', password='password')
        self.manager_user = User.objects.create_user(username='document-manager', password='password')
        self.hr_user = User.objects.create_user(username='document-hr', password='password')
        self.organization = Organization.objects.create(name='Document Org', slug='document-org')
        OrganizationMembership.objects.create(
            organization=self.organization, user=self.employee_user, role='EMPLOYEE'
        )
        OrganizationMembership.objects.create(
            organization=self.organization, user=self.manager_user, role='MANAGER'
        )
        OrganizationMembership.objects.create(
            organization=self.organization, user=self.hr_user, role='HR'
        )
        self.employee = Employee.objects.create(
            employee_number='DOC-001',
            user=self.employee_user,
            organization=self.organization,
            first_name='Alex',
            last_name='Employee',
        )
        self.document = EmployeeDocument.objects.create(
            employee=self.employee,
            document_type='Government ID',
            name='Identity document',
        )
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.document.file.save(
            'identity.txt',
            SimpleUploadedFile('identity.txt', b'private employee document'),
            save=True,
        )
        self.addCleanup(lambda: self.document.file.delete(save=False))

    def document_url(self, document=None, employee=None):
        document = document or self.document
        employee = employee or self.employee
        return f'/api/employees/{employee.id}/documents/{document.id}/file/'

    def test_employee_can_download_own_document_without_exposing_storage_url(self):
        self.client.login(username='document-owner', password='password')
        response = self.client.get(self.document_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertNotIn('supabase', response.get('Location', '').lower())
        self.assertEqual(b''.join(response.streaming_content), b'private employee document')

    def test_hr_can_download_employee_document(self):
        self.client.login(username='document-hr', password='password')
        response = self.client.get(self.document_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'private employee document')

    def test_manager_cannot_download_employee_document(self):
        self.client.login(username='document-manager', password='password')
        response = self.client.get(self.document_url())
        self.assertEqual(response.status_code, 403)

    def test_document_from_another_organization_is_not_found(self):
        other_org = Organization.objects.create(name='Other Document Org', slug='other-document-org')
        other_user = get_user_model().objects.create_user(username='other-document-owner')
        other_employee = Employee.objects.create(
            employee_number='DOC-002',
            user=other_user,
            organization=other_org,
            first_name='Other',
            last_name='Employee',
        )
        other_document = EmployeeDocument.objects.create(
            employee=other_employee,
            document_type='Government ID',
            name='Other identity document',
        )
        self.client.login(username='document-manager', password='password')
        response = self.client.get(self.document_url(other_document, other_employee))
        self.assertEqual(response.status_code, 404)

    def test_inactive_document_cannot_be_downloaded(self):
        self.document.status = 'ARCHIVED'
        self.document.save(update_fields=('status', 'updated_at'))
        self.client.login(username='document-owner', password='password')
        response = self.client.get(self.document_url())
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_user_cannot_download_document(self):
        response = self.client.get(self.document_url())
        self.assertEqual(response.status_code, 401)
