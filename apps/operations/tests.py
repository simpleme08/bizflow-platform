from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from unittest.mock import patch

from apps.employees.models import Employee
from apps.talent.models import OffboardingRecord
from apps.organization.models import Organization, OrganizationMembership

from .models import (Announcement, ApprovalRequest, CompensationChange, DocumentAcknowledgement, EmployeeDocument, OffboardingTask, Project, TimesheetEntry, EmployeeRelationsCase, EmployeeRelationsCaseNote, EmployeeRelationsIntake)


class PrivatePolicyDocumentTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.hr_user = User.objects.create_user(username='policy-hr', password='password')
        self.employee_user = User.objects.create_user(username='policy-employee', password='password')
        self.other_user = User.objects.create_user(username='policy-other', password='password')
        self.organization = Organization.objects.create(name='Policy Org', slug='policy-org')
        self.other_organization = Organization.objects.create(name='Other Policy Org', slug='other-policy-org')
        OrganizationMembership.objects.create(organization=self.organization, user=self.hr_user, role='HR')
        OrganizationMembership.objects.create(organization=self.organization, user=self.employee_user, role='EMPLOYEE')
        OrganizationMembership.objects.create(organization=self.other_organization, user=self.other_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(
            employee_number='POL-001',
            user=self.employee_user,
            organization=self.organization,
            first_name='Policy',
            last_name='Employee',
        )
        self.other_employee = Employee.objects.create(
            employee_number='POL-002',
            user=self.other_user,
            organization=self.other_organization,
            first_name='Other',
            last_name='Employee',
        )
        self.document = EmployeeDocument.objects.create(
            organization=self.organization,
            title='Employee Handbook',
            category='Policy',
            body='Company policies',
            status=EmployeeDocument.Status.PUBLISHED,
        )
        self.document.file.save(
            'handbook.pdf',
            SimpleUploadedFile('handbook.pdf', b'%PDF-1.7 private policy content'),
            save=True,
        )
        self.addCleanup(self.document.file.delete)

    def file_url(self, document=None):
        document = document or self.document
        return f'/api/employee-documents/{document.id}/file/'

    def test_active_employee_can_download_published_policy_file(self):
        self.client.login(username='policy-employee', password='password')
        response = self.client.get(self.file_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.7 private policy content')

    def test_employee_from_another_organization_cannot_download_policy_file(self):
        self.client.login(username='policy-other', password='password')
        response = self.client.get(self.file_url())
        self.assertEqual(response.status_code, 404)

    def test_unpublished_policy_file_is_not_available(self):
        self.document.status = EmployeeDocument.Status.DRAFT
        self.document.save(update_fields=('status', 'updated_at'))
        self.client.login(username='policy-employee', password='password')
        response = self.client.get(self.file_url())
        self.assertEqual(response.status_code, 404)

    def test_user_without_employee_profile_cannot_download_policy_file(self):
        self.client.login(username='policy-hr', password='password')
        response = self.client.get(self.file_url())
        self.assertEqual(response.status_code, 403)

    def test_legacy_external_url_is_not_returned_by_employee_hub(self):
        self.document.file.delete(save=False)
        self.document.file_url = 'https://public.example.invalid/legacy-policy.pdf'
        self.document.save(update_fields=('file', 'file_url', 'updated_at'))
        self.client.login(username='policy-employee', password='password')
        response = self.client.get('/api/operations/employee/')
        self.assertEqual(response.status_code, 200)
        document = response.json()['documents'][0]
        self.assertNotIn('file_url', document)
        self.assertIsNone(document['download_url'])
        self.assertTrue(document['legacy_attachment_needs_reupload'])

    def test_hr_can_upload_validated_private_policy_file(self):
        self.client.login(username='policy-hr', password='password')
        response = self.client.post('/api/operations/', {
            'kind': 'document',
            'title': 'Security Policy',
            'category': 'Policy',
            'body': 'Internal security requirements',
            'status': 'PUBLISHED',
            'requires_acknowledgement': 'true',
            'file': SimpleUploadedFile('security.pdf', b'%PDF-1.7 test document'),
        })
        self.assertEqual(response.status_code, 201)
        document = EmployeeDocument.objects.get(id=response.json()['id'])
        self.assertTrue(document.file)
        self.assertTrue(document.requires_acknowledgement)
        self.assertTrue(document.file.name.startswith('organization-documents/'))
        self.addCleanup(document.file.delete)

    def test_hr_cannot_upload_file_with_mismatched_extension(self):
        self.client.login(username='policy-hr', password='password')
        response = self.client.post('/api/operations/', {
            'kind': 'document',
            'title': 'Unsafe Upload',
            'status': 'DRAFT',
            'file': SimpleUploadedFile('payload.pdf', b'<html>not a pdf</html>'),
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(EmployeeDocument.objects.filter(title='Unsafe Upload').exists())

    def test_unauthenticated_user_cannot_download_policy_file(self):
        response = self.client.get(self.file_url())
        self.assertEqual(response.status_code, 401)


class OperationsTenantRelationshipValidationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='tenant-owner')
        self.other_user = User.objects.create_user(username='tenant-outsider')
        self.organization = Organization.objects.create(name='Tenant One', slug='tenant-one')
        self.other_organization = Organization.objects.create(name='Tenant Two', slug='tenant-two')
        OrganizationMembership.objects.create(organization=self.organization, user=self.user, role='HR')
        OrganizationMembership.objects.create(organization=self.other_organization, user=self.other_user, role='HR')
        self.employee = Employee.objects.create(
            employee_number='TEN-001', user=self.user, organization=self.organization,
            first_name='Tenant', last_name='One',
        )
        self.other_employee = Employee.objects.create(
            employee_number='TEN-002', user=self.other_user, organization=self.other_organization,
            first_name='Tenant', last_name='Two',
        )
        self.document = EmployeeDocument.objects.create(
            organization=self.organization, title='Policy', status=EmployeeDocument.Status.PUBLISHED,
        )
        self.other_project = Project.objects.create(
            organization=self.other_organization, code='OTHER', name='Other tenant project',
        )

    def test_document_acknowledgement_cannot_cross_organizations(self):
        acknowledgement = DocumentAcknowledgement(document=self.document, employee=self.other_employee)
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            acknowledgement.full_clean()

    def test_timesheet_cannot_reference_another_organizations_project(self):
        entry = TimesheetEntry(
            employee=self.employee, project=self.other_project,
            work_date='2026-11-24', hours='8.00',
        )
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            entry.full_clean()

    def test_compensation_change_cannot_use_another_organizations_approval(self):
        approval = ApprovalRequest.objects.create(
            organization=self.other_organization,
            requester=self.other_user,
            category='Compensation',
            title='Other tenant approval',
        )
        change = CompensationChange(
            employee=self.employee,
            effective_date='2026-11-24',
            proposed_salary='50000.00',
            reason='Annual adjustment',
            approval=approval,
        )
        with self.assertRaisesMessage(ValidationError, 'employee organization'):
            change.full_clean()

    def test_offboarding_task_assignee_must_belong_to_employee_organization(self):
        offboarding = OffboardingRecord.objects.create(
            employee=self.employee,
            last_working_day='2026-11-30',
        )
        task = OffboardingTask(
            offboarding=offboarding,
            title='Recover company equipment',
            assigned_to=self.other_user,
        )
        with self.assertRaisesMessage(ValidationError, 'active membership'):
            task.full_clean()

class TimesheetApprovalScopeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Timesheet Scope', slug='timesheet-scope')
        self.other_org = Organization.objects.create(name='Other Scope', slug='other-scope')
        self.manager_user = User.objects.create_user(username='scope-manager', password='password')
        self.hr_user = User.objects.create_user(username='scope-hr', password='password')
        self.employee_user = User.objects.create_user(username='scope-employee', password='password')
        self.peer_user = User.objects.create_user(username='scope-peer', password='password')
        self.outsider_user = User.objects.create_user(username='scope-outsider', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.manager_user, role='MANAGER')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr_user, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        OrganizationMembership.objects.create(organization=self.org, user=self.peer_user, role='EMPLOYEE')
        OrganizationMembership.objects.create(organization=self.other_org, user=self.outsider_user, role='HR')
        self.manager = Employee.objects.create(employee_number='TS-MGR', user=self.manager_user, organization=self.org, first_name='Team', last_name='Manager')
        self.employee = Employee.objects.create(employee_number='TS-EMP', user=self.employee_user, organization=self.org, manager=self.manager, first_name='Direct', last_name='Report')
        self.peer = Employee.objects.create(employee_number='TS-PEER', user=self.peer_user, organization=self.org, first_name='Peer', last_name='Worker')
        self.project = Project.objects.create(organization=self.org, code='TS', name='Timesheet project')

    def make_entry(self, employee):
        return TimesheetEntry.objects.create(employee=employee, project=self.project, work_date='2026-11-24', hours='8.00', status=TimesheetEntry.Status.SUBMITTED)

    def decide(self, user, entry):
        self.client.login(username=user, password='password')
        return self.client.post(f'/api/operations/timesheets/{entry.id}/decision/', data='{"decision":"approve"}', content_type='application/json')

    def test_manager_can_approve_direct_report(self):
        entry = self.make_entry(self.employee)
        response = self.decide('scope-manager', entry)
        self.assertEqual(response.status_code, 200)

    def test_manager_cannot_approve_peer(self):
        entry = self.make_entry(self.peer)
        response = self.decide('scope-manager', entry)
        self.assertEqual(response.status_code, 403)
        entry.refresh_from_db()
        self.assertEqual(entry.status, TimesheetEntry.Status.SUBMITTED)

    def test_hr_can_approve_organization_wide(self):
        entry = self.make_entry(self.peer)
        response = self.decide('scope-hr', entry)
        self.assertEqual(response.status_code, 200)

    def test_employee_cannot_approve_timesheets(self):
        entry = self.make_entry(self.peer)
        response = self.decide('scope-employee', entry)
        self.assertEqual(response.status_code, 403)

    def test_manager_cannot_approve_own_timesheet(self):
        entry = self.make_entry(self.manager)
        response = self.decide('scope-manager', entry)
        self.assertEqual(response.status_code, 403)

class ApprovalDecisionSafetyTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(name='Approval Safety', slug='approval-safety')
        self.requester = User.objects.create_user(username='approval-requester', password='password')
        self.approver = User.objects.create_user(username='approval-approver', password='password')
        self.other_approver = User.objects.create_user(username='approval-other', password='password')
        for user in (self.requester, self.approver, self.other_approver):
            OrganizationMembership.objects.create(organization=self.organization, user=user, role='HR')

    def make_approval(self, requester=None, approver=None):
        return ApprovalRequest.objects.create(
            organization=self.organization,
            requester=requester or self.requester,
            approver=approver or self.approver,
            category='Compensation',
            title='Compensation review',
        )

    def decide(self, user, approval, decision='approve'):
        self.client.force_login(user)
        return self.client.post(
            f'/api/operations/approvals/{approval.id}/decision/',
            data={'decision': decision, 'note': 'Reviewed'},
            content_type='application/json',
        )

    def test_only_assigned_approver_can_decide(self):
        approval = self.make_approval()
        response = self.decide(self.other_approver, approval)
        self.assertEqual(response.status_code, 403)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        self.assertIsNone(approval.decided_at)

    def test_requester_cannot_approve_own_request_even_if_assigned(self):
        approval = self.make_approval(requester=self.requester, approver=self.requester)
        response = self.decide(self.requester, approval)
        self.assertEqual(response.status_code, 403)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        self.assertIsNone(approval.decided_at)

    def test_assigned_approver_can_decide_once_and_repeat_is_rejected(self):
        approval = self.make_approval()
        first = self.decide(self.approver, approval)
        second = self.decide(self.approver, approval, decision='reject')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.assertEqual(approval.approver, self.approver)
        self.assertIsNotNone(approval.decided_at)


class MainlineApprovalAuditRegressionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='mainline-ops-owner', password='password')
        self.organization = Organization.objects.create(name='Mainline Operations', slug='mainline-operations')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.OWNER,
        )
        self.client.force_login(self.user)

    def test_employee_without_management_permission_cannot_be_assigned_as_approver(self):
        employee_approver = get_user_model().objects.create_user(username='ordinary-employee-approver', password='password')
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


class ConfidentialEmployeeRelationsCaseTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Relations Org', slug='relations-org')
        self.other_org = Organization.objects.create(name='Other Relations', slug='other-relations')
        self.hr = User.objects.create_user(username='relations-hr', password='password')
        self.assigned_hr = User.objects.create_user(username='relations-assigned', password='password')
        self.unassigned_hr = User.objects.create_user(username='relations-unassigned', password='password')
        self.employee_user = User.objects.create_user(username='relations-employee', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.assigned_hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.unassigned_hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='ER-001', first_name='Case', last_name='Employee')
        self.client.force_login(self.hr)

    def test_case_is_visible_only_to_opener_owner_and_assigned_users(self):
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'create', 'employee_id': str(self.employee.id), 'category': 'GRIEVANCE',
            'priority': 'HIGH', 'summary': 'Confidential employee concern',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        case_id = response.json()['id']
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'grant_access', 'case_id': case_id, 'user_id': str(self.assigned_hr.id),
            'access_level': 'INVESTIGATOR',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.client.logout()
        self.client.login(username='relations-unassigned', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['cases'], [])
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'note', 'case_id': case_id, 'body': 'I should not see this case.',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 404)
        self.client.logout()
        self.client.login(username='relations-assigned', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['cases']), 1)

    def test_user_losing_hr_permission_loses_case_access(self):
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'create', 'employee_id': str(self.employee.id), 'category': 'GRIEVANCE',
            'summary': 'Role change test',
        }, content_type='application/json')
        case_id = response.json()['id']
        membership = OrganizationMembership.objects.get(organization=self.org, user=self.hr)
        membership.role = OrganizationMembership.Role.EMPLOYEE
        membership.save(update_fields=('role', 'updated_at'))
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['cases'], [])
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'note', 'case_id': case_id, 'body': 'Former HR access should be denied.',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_observer_can_read_case_but_cannot_add_notes(self):
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'create', 'employee_id': str(self.employee.id), 'category': 'GRIEVANCE',
            'summary': 'Observer access case',
        }, content_type='application/json')
        case_id = response.json()['id']
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'grant_access', 'case_id': case_id, 'user_id': str(self.assigned_hr.id),
            'access_level': 'OBSERVER',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.client.logout()
        self.client.login(username='relations-assigned', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['cases']), 1)
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'note', 'case_id': case_id, 'body': 'Observer should not add notes.',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(EmployeeRelationsCaseNote.objects.count(), 0)

    def test_case_notes_are_private_and_audited(self):
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'create', 'employee_id': str(self.employee.id), 'category': 'SAFETY',
            'summary': 'Safety concern',
        }, content_type='application/json')
        case_id = response.json()['id']
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'note', 'case_id': case_id, 'body': 'Interview notes - restricted',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        note = EmployeeRelationsCaseNote.objects.get()
        self.assertTrue(note.is_private)
        self.assertEqual(note.body, 'Interview notes - restricted')

    def test_case_cannot_reference_employee_from_another_tenant(self):
        other_user = get_user_model().objects.create_user(username='relations-other-employee')
        OrganizationMembership.objects.create(organization=self.other_org, user=other_user, role='EMPLOYEE')
        other_employee = Employee.objects.create(organization=self.other_org, user=other_user, employee_number='ER-OTHER', first_name='Other', last_name='Tenant')
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'create', 'employee_id': str(other_employee.id), 'category': 'GRIEVANCE',
            'summary': 'Cross tenant test',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(EmployeeRelationsCase.objects.count(), 0)

    @patch('apps.operations.relations_views.record_audit', side_effect=RuntimeError('audit unavailable'))
    def test_case_creation_rolls_back_when_audit_fails(self, mocked_audit):
        with self.assertRaises(RuntimeError):
            self.client.post('/api/employee-relations/', data={
                'kind': 'create', 'employee_id': str(self.employee.id), 'category': 'GRIEVANCE',
                'summary': 'Must roll back',
            }, content_type='application/json')
        self.assertEqual(EmployeeRelationsCase.objects.count(), 0)


    def test_employee_report_is_private_and_hr_converts_it_to_assigned_case(self):
        self.client.logout()
        self.client.login(username='relations-employee', password='password')
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'report', 'category': 'HARASSMENT', 'priority': 'HIGH',
            'summary': 'Private concern requiring HR review',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        intake_id = response.json()['id']
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['my_reports'][0]['status'], 'NEW')
        self.assertEqual(response.json()['cases'], [])
        self.client.logout()
        self.client.login(username='relations-hr', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['intakes'][0]['summary'], 'Private concern requiring HR review')
        response = self.client.post('/api/employee-relations/', data={
            'kind': 'convert_intake', 'intake_id': intake_id,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        case_id = response.json()['case_id']
        self.client.logout()
        self.client.login(username='relations-employee', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['my_reports'][0]['status'], 'CONVERTED')
        self.assertEqual(response.json()['cases'], [])
        self.client.logout()
        self.client.login(username='relations-hr', password='password')
        response = self.client.get('/api/employee-relations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['cases']), 1)
        self.assertEqual(str(EmployeeRelationsIntake.objects.get(id=intake_id).converted_case_id), case_id)
