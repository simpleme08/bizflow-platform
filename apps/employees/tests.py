import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from unittest.mock import patch

from apps.organization.models import Organization, OrganizationMembership
from apps.core.models import AuditEvent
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

    def test_employee_editor_does_not_reference_removed_manual_employee_number_input(self):
        self.client.login(username='manager', password='password')
        response = self.client.get('/employees/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "form.elements.namedItem('employee_number').disabled")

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
        self.employee_membership, _ = OrganizationMembership.objects.get_or_create(
            organization=self.org, user=employee_user,
            defaults={'role': OrganizationMembership.Role.EMPLOYEE},
        )
        self.employee = Employee.objects.create(employee_number='EMP-2', user=employee_user, organization=self.org, first_name='Ana', last_name='Santos')

    def test_regularization_updates_employee_and_history(self):
        self.client.login(username='hr', password='password')
        response = self.client.post(f'/api/employees/{self.employee.id}/lifecycle/', data='{"status":"REGULAR","effective_date":"2026-09-01","reason":"Passed probation"}', content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.status, Employee.Status.REGULAR)
        self.assertEqual(str(self.employee.regularization_date), '2026-09-01')
        self.assertEqual(EmploymentHistory.objects.filter(employee=self.employee, status='REGULAR').count(), 1)
        self.assertTrue(self.employee_membership.is_active)

    def test_suspension_disables_only_the_employee_organization_membership(self):
        other_org = Organization.objects.create(name='Other', slug='other-org')
        other_membership = OrganizationMembership.objects.create(
            organization=other_org, user=self.employee.user, role=OrganizationMembership.Role.EMPLOYEE
        )
        self.client.login(username='hr', password='password')
        response = self.client.post(
            f'/api/employees/{self.employee.id}/lifecycle/',
            data='{"status":"SUSPENDED","effective_date":"2026-09-05"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.employee_membership.refresh_from_db()
        other_membership.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertFalse(self.employee_membership.is_active)
        self.assertTrue(other_membership.is_active)
        self.assertTrue(self.employee.user.is_active)

    def test_reactivation_restores_the_employee_organization_membership(self):
        self.employee.is_active = False
        self.employee.status = Employee.Status.SUSPENDED
        self.employee.save(update_fields=('is_active', 'status', 'updated_at'))
        self.employee_membership.is_active = False
        self.employee_membership.save(update_fields=('is_active', 'updated_at'))
        self.client.login(username='hr', password='password')
        response = self.client.post(
            f'/api/employees/{self.employee.id}/lifecycle/',
            data='{"status":"REGULAR","effective_date":"2026-09-12"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.employee_membership.refresh_from_db()
        self.assertTrue(self.employee.is_active)
        self.assertTrue(self.employee_membership.is_active)
        self.assertTrue(self.employee.user.is_active)

    def test_termination_deactivates_employee(self):
        self.client.login(username='hr', password='password')
        response = self.client.post(f'/api/employees/{self.employee.id}/lifecycle/', data='{"status":"TERMINATED","effective_date":"2026-09-10","reason":"End of employment"}', content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.employee_membership.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertFalse(self.employee_membership.is_active)
        self.assertTrue(self.employee.user.is_active)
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


class EmployeeManagementApiTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.hr = User.objects.create_user(username='hr-manage', password='password')
        self.manager_user = User.objects.create_user(username='manager-manage', password='password')
        self.org = Organization.objects.create(name='Management Org', slug='management-org')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.manager_user, role='MANAGER')
        from apps.organization.models import Department, Position, EmploymentType
        self.department = Department.objects.create(organization=self.org, code='OPS', name='Operations')
        self.position = Position.objects.create(organization=self.org, code='OPS-1', title='Operations Associate')
        self.employment_type = EmploymentType.objects.create(organization=self.org, code='REG', name='Regular')
        self.payload = {
            'first_name': 'Alex',
            'last_name': 'Reyes',
            'work_email': 'alex.reyes@example.test',
            'hire_date': '2026-12-01',
            'department_id': str(self.department.id),
            'position_id': str(self.position.id),
            'employment_type_id': str(self.employment_type.id),
        }

    def test_hr_can_create_employee_and_employee_login_membership(self):
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        employee = Employee.objects.get(work_email='alex.reyes@example.test')
        self.assertEqual(employee.organization, self.org)
        self.assertEqual(employee.department, self.department)
        self.assertTrue(employee.user.has_usable_password())
        self.assertTrue(employee.user.account_security.force_password_change)
        self.assertNotIn('password', response.json())
        self.assertTrue(employee.user.is_active)
        self.assertTrue(employee.user.organization_memberships.filter(organization=self.org, role='EMPLOYEE', is_active=True).exists())
        self.assertTrue(AuditEvent.objects.filter(organization=self.org, actor=self.hr, action='EMPLOYEE_CREATED', entity_id=str(employee.id)).exists())

    def test_hr_can_assign_limited_role_and_role_permissions_are_applied(self):
        payload = {**self.payload, 'role': 'SME'}
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        employee = Employee.objects.get(work_email='alex.reyes@example.test')
        membership = employee.user.organization_memberships.get(organization=self.org)
        self.assertEqual(membership.role, 'SME')
        self.assertTrue(membership.has_permission('manage_scheduling'))
        self.assertTrue(membership.has_permission('manage_training'))
        self.assertFalse(membership.has_permission('approve_leave'))
        self.assertFalse(membership.has_permission('manage_payroll'))

    def test_hr_cannot_assign_privileged_roles(self):
        for role in ('OWNER', 'SUPER_USER', 'ADMIN', 'CEO', 'HR'):
            with self.subTest(role=role):
                payload = {**self.payload, 'employee_number': f'EMP-{role}', 'role': role}
                self.client.login(username='hr-manage', password='password')
                response = self.client.post('/api/employees/', data=json.dumps(payload), content_type='application/json')
                self.assertEqual(response.status_code, 400)
                self.assertFalse(Employee.objects.filter(employee_number=f'EMP-{role}').exists())

    def test_manager_cannot_create_or_edit_employee(self):
        self.client.login(username='manager-manage', password='password')
        create = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(create.status_code, 403)
        employee_user = get_user_model().objects.create_user(username='existing-employee')
        employee = Employee.objects.create(employee_number='EMP-EXIST-01', user=employee_user, organization=self.org, first_name='Existing', last_name='Person')
        update = self.client.patch(f'/api/employees/{employee.id}/manage/', data='{"first_name":"Changed"}', content_type='application/json')
        self.assertEqual(update.status_code, 403)

    def test_employee_number_is_generated_and_ignores_client_supplied_number(self):
        payload = {**self.payload, 'employee_number': 'MANUAL-NUMBER'}
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        employee = Employee.objects.get(work_email='alex.reyes@example.test')
        self.assertTrue(employee.employee_number.startswith('EMP-'))
        self.assertNotEqual(employee.employee_number, 'MANUAL-NUMBER')
        self.assertEqual(response.json()['employee']['employee_number'], employee.employee_number)
        self.assertEqual(response.json()['employee']['account_username'], employee.user.get_username())

    def test_staging_employee_account_uses_temporary_password_and_requires_change(self):
        from django.test import override_settings
        with override_settings(ENVIRONMENT='staging'):
            self.client.login(username='hr-manage', password='password')
            response = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        employee = Employee.objects.get(work_email='alex.reyes@example.test')
        temporary_password = response.json()['initial_password']
        self.assertGreaterEqual(len(temporary_password), 24)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertNotEqual(temporary_password, 'Password1')
        self.assertTrue(employee.user.check_password(temporary_password))
        self.assertTrue(employee.user.account_security.force_password_change)

    def test_shared_temporary_password_is_not_used_outside_staging(self):
        from django.test import override_settings
        with override_settings(ENVIRONMENT='development'):
            self.client.login(username='hr-manage', password='password')
            response = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        employee = Employee.objects.get(work_email='alex.reyes@example.test')
        self.assertFalse(employee.user.check_password('Password1'))
        self.assertTrue(employee.user.account_security.force_password_change)
        self.assertNotIn('initial_password', response.json())

    def test_new_employee_number_is_unique_for_each_created_employee(self):
        self.client.login(username='hr-manage', password='password')
        first = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        second_payload = {**self.payload, 'work_email': 'another@example.test'}
        second = self.client.post('/api/employees/', data=json.dumps(second_payload), content_type='application/json')
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(second.status_code, 201, second.content)
        self.assertNotEqual(first.json()['employee']['employee_number'], second.json()['employee']['employee_number'])

    def test_cross_organization_department_is_rejected(self):
        from apps.organization.models import Department
        other = Organization.objects.create(name='Other Management Org', slug='other-management-org')
        foreign_department = Department.objects.create(organization=other, code='FOREIGN', name='Foreign')
        payload = {**self.payload, 'department_id': str(foreign_department.id)}
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=__import__('json').dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Employee.objects.filter(work_email='alex.reyes@example.test').exists())

    def test_hr_can_save_personal_contact_and_employment_details(self):
        employee_user = get_user_model().objects.create_user(username='complete-profile')
        employee = Employee.objects.create(employee_number='EMP-COMPLETE-01', user=employee_user, organization=self.org, first_name='Before', last_name='Name')
        self.client.login(username='hr-manage', password='password')
        payload = {
            'birth_date': '1995-04-12',
            'sex': 'Female',
            'personal_email': 'complete@example.test',
            'mobile_number': '+639171234567',
            'address': 'Quezon City',
            'emergency_contact_name': 'Alex Reyes',
            'emergency_contact_phone': '+639181234567',
            'hire_date': '2026-12-01',
        }
        response = self.client.patch(
            f'/api/employees/{employee.id}/manage/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        employee.refresh_from_db()
        self.assertEqual(employee.birth_date.isoformat(), '1995-04-12')
        self.assertEqual(employee.sex, 'Female')
        self.assertEqual(employee.address, 'Quezon City')
        self.assertEqual(employee.emergency_contact_name, 'Alex Reyes')

    def test_hr_can_update_employee_profile_and_audit_it(self):
        employee_user = get_user_model().objects.create_user(username='update-target')
        employee = Employee.objects.create(employee_number='EMP-UPDATE-01', user=employee_user, organization=self.org, first_name='Before', last_name='Name')
        self.client.login(username='hr-manage', password='password')
        response = self.client.patch(
            f'/api/employees/{employee.id}/manage/',
            data='{"first_name":"After","department_id":null}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        employee.refresh_from_db()
        self.assertEqual(employee.first_name, 'After')
        self.assertTrue(AuditEvent.objects.filter(organization=self.org, actor=self.hr, action='EMPLOYEE_UPDATED', entity_id=str(employee.id)).exists())

    def test_full_profile_update_preserves_suspended_employee_lifecycle_and_access(self):
        employee_user = get_user_model().objects.create_user(
            username='suspended-profile',
            email='suspended@example.test',
        )
        employee = Employee.objects.create(
            employee_number='EMP-SUSPENDED-01',
            user=employee_user,
            organization=self.org,
            first_name='Suspended',
            last_name='Employee',
            work_email='suspended@example.test',
            status=Employee.Status.SUSPENDED,
            is_active=False,
        )
        membership = OrganizationMembership.objects.create(
            organization=self.org,
            user=employee_user,
            role=OrganizationMembership.Role.EMPLOYEE,
            is_active=False,
        )
        self.client.login(username='hr-manage', password='password')

        response = self.client.put(
            f'/api/employees/{employee.id}/manage/',
            data=json.dumps({
                'employee_number': 'EMP-SUSPENDED-01',
                'first_name': 'Updated',
                'last_name': 'Employee',
                'work_email': 'suspended@example.test',
                'personal_email': '',
                'mobile_number': '',
                'address': '',
                'emergency_contact_name': '',
                'emergency_contact_phone': '',
                'sex': '',
                'birth_date': None,
                'hire_date': None,
                'department_id': None,
                'position_id': None,
                'employment_type_id': None,
                'manager_id': None,
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        employee.refresh_from_db()
        membership.refresh_from_db()
        self.assertEqual(employee.status, Employee.Status.SUSPENDED)
        self.assertFalse(employee.is_active)
        self.assertFalse(membership.is_active)

    def test_employee_number_cannot_be_changed_after_creation(self):
        employee_user = get_user_model().objects.create_user(username='immutable-number')
        employee = Employee.objects.create(
            employee_number='EMP-IMMUTABLE-01',
            user=employee_user,
            organization=self.org,
            first_name='Before',
            last_name='Number',
        )
        self.client.login(username='hr-manage', password='password')

        response = self.client.patch(
            f'/api/employees/{employee.id}/manage/',
            data=json.dumps({'employee_number': 'EMP-CHANGED-01'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        employee.refresh_from_db()
        self.assertEqual(employee.employee_number, 'EMP-IMMUTABLE-01')
        self.assertFalse(Employee.objects.filter(employee_number='EMP-CHANGED-01').exists())

    def test_unauthenticated_user_cannot_create_employee(self):
        response = self.client.post('/api/employees/', data=__import__('json').dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 401)


    def test_duplicate_account_email_is_rejected(self):
        get_user_model().objects.create_user(username='same-email', email='alex.reyes@example.test')
        before = get_user_model().objects.count()
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(get_user_model().objects.count(), before)
        self.assertFalse(Employee.objects.filter(work_email='alex.reyes@example.test').exists())

    def test_profile_update_rejects_email_used_by_another_account(self):
        existing_user = get_user_model().objects.create_user(username='email-owner', email='taken@example.test')
        employee_user = get_user_model().objects.create_user(username='update-email-target', email='old@example.test')
        employee = Employee.objects.create(employee_number='EMP-EMAIL-01', user=employee_user, organization=self.org, first_name='Email', last_name='Target', work_email='old@example.test')
        self.client.login(username='hr-manage', password='password')
        response = self.client.patch(
            f'/api/employees/{employee.id}/manage/',
            data=json.dumps({'work_email': 'taken@example.test'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        employee.refresh_from_db()
        employee_user.refresh_from_db()
        self.assertEqual(employee.work_email, 'old@example.test')
        self.assertEqual(employee_user.email, 'old@example.test')

    def test_profile_update_requires_at_least_one_account_email(self):
        employee_user = get_user_model().objects.create_user(username='update-no-email', email='old@example.test')
        employee = Employee.objects.create(employee_number='EMP-EMAIL-02', user=employee_user, organization=self.org, first_name='No', last_name='Email', work_email='old@example.test')
        self.client.login(username='hr-manage', password='password')
        response = self.client.patch(
            f'/api/employees/{employee.id}/manage/',
            data=json.dumps({'work_email': '', 'personal_email': ''}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        employee.refresh_from_db()
        employee_user.refresh_from_db()
        self.assertEqual(employee.work_email, 'old@example.test')
        self.assertEqual(employee_user.email, 'old@example.test')

    @patch('apps.employees.views.AuditEvent.objects.create', side_effect=RuntimeError('audit unavailable'))
    def test_employee_creation_rolls_back_when_audit_write_fails(self, _audit_create):
        self.client.raise_request_exception = False
        self.client.login(username='hr-manage', password='password')
        response = self.client.post('/api/employees/', data=json.dumps(self.payload), content_type='application/json')
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Employee.objects.filter(work_email='alex.reyes@example.test').exists())
        self.assertFalse(get_user_model().objects.filter(email='alex.reyes@example.test').exists())
