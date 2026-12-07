from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.db import transaction
from django.test import RequestFactory, TestCase

from .context import ACTIVE_ORGANIZATION_SESSION_KEY, current_membership

from .models import Department, Organization, OrganizationMembership, Position


class OrganizationMembershipTests(TestCase):
	def setUp(self):
		self.organization = Organization.objects.create(name='Acme Corporation', slug='acme')
		self.user = get_user_model().objects.create_user(username='owner', password='test-password')

	def test_membership_connects_user_to_organization(self):
		membership = OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.OWNER,
		)

		self.assertEqual(self.user.organization_memberships.get(), membership)
		self.assertEqual(self.organization.memberships.get(), membership)

	def test_user_can_only_have_one_membership_per_organization(self):
		OrganizationMembership.objects.create(organization=self.organization, user=self.user)

		with self.assertRaises(IntegrityError):
			OrganizationMembership.objects.create(organization=self.organization, user=self.user)

	def test_roles_expose_expected_capabilities(self):
		membership = OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.HR,
		)

		self.assertTrue(membership.has_permission('manage_employees'))
		self.assertTrue(membership.has_permission('manage_payroll'))
		self.assertFalse(membership.has_permission('manage_organization'))

	def test_sme_role_is_limited_to_operations_and_reports(self):
		membership = OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.SME,
		)

		self.assertTrue(membership.has_permission('view_employees'))
		self.assertTrue(membership.has_permission('view_attendance'))
		self.assertTrue(membership.has_permission('manage_scheduling'))
		self.assertFalse(membership.has_permission('manage_attendance'))
		self.assertTrue(membership.has_permission('view_reports'))
		self.assertFalse(membership.has_permission('approve_leave'))
		self.assertFalse(membership.has_permission('view_payroll'))
		self.assertFalse(membership.has_permission('manage_payroll'))
		self.assertFalse(membership.has_permission('approve_payroll'))
		self.assertFalse(membership.has_permission('pay_payroll'))

	def test_sme_workspace_exposes_operational_modules_and_denies_sensitive_modules(self):
		OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.SME,
		)
		self.client.login(username='owner', password='test-password')

		self.assertEqual(self.client.get('/workspace/').status_code, 200)
		self.assertEqual(self.client.get('/scheduling/').status_code, 200)
		self.assertEqual(self.client.get('/attendance/').status_code, 200)
		self.assertEqual(self.client.get('/reports/').status_code, 200)
		self.assertEqual(self.client.get('/payroll/').status_code, 403)
		self.assertEqual(self.client.get('/leave/').status_code, 403)

	def test_employee_role_is_limited_to_self_service(self):
		membership = OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.EMPLOYEE,
		)

		self.assertTrue(membership.has_permission('submit_leave'))
		self.assertFalse(membership.has_permission('manage_attendance'))

	def test_super_user_can_view_every_operational_module(self):
		membership = OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.SUPER_USER,
		)

		self.assertTrue(membership.has_permission('view_employees'))
		self.assertTrue(membership.has_permission('view_attendance'))
		self.assertTrue(membership.has_permission('manage_organization'))

	def test_structure_codes_are_unique_per_organization(self):
		Department.objects.create(organization=self.organization, code='HR', name='Human Resources')
		with self.assertRaises(IntegrityError):
			with transaction.atomic():
				Department.objects.create(organization=self.organization, code='HR', name='Another HR')
		Position.objects.create(organization=self.organization, code='DEV', title='Developer')
		self.assertEqual(self.organization.positions.get(code='DEV').title, 'Developer')

	def test_current_user_endpoint_returns_role_and_permissions(self):
		OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.TEAM_LEADER,
		)
		self.client.login(username='owner', password='test-password')

		response = self.client.get('/api/me/')

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()['role'], 'TEAM_LEADER')
		self.assertFalse(response.json()['is_maintenance_user'])
		self.assertIn('manage_attendance', response.json()['permissions'])

	def test_current_membership_fails_closed_for_malformed_header(self):
		OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.OWNER,
		)
		request = RequestFactory().get('/', HTTP_X_ORGANIZATION_ID='not-a-uuid')
		request.user = self.user
		request.session = {}
		self.assertIsNone(current_membership(request))

	def test_current_membership_fails_closed_for_malformed_session_selector(self):
		OrganizationMembership.objects.create(
			organization=self.organization,
			user=self.user,
			role=OrganizationMembership.Role.OWNER,
		)
		request = RequestFactory().get('/')
		request.user = self.user
		request.session = {ACTIVE_ORGANIZATION_SESSION_KEY: 'not-a-uuid'}
		self.assertIsNone(current_membership(request))


class HRISFeaturePermissionTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name='Feature Permission Org', slug='feature-permission-org')

    def _membership(self, username, role):
        user = get_user_model().objects.create_user(username=username, password='password')
        return OrganizationMembership.objects.create(organization=self.organization, user=user, role=role)

    def test_sme_self_service_does_not_expand_into_hr_or_attendance_approval(self):
        membership = self._membership('feature-sme', OrganizationMembership.Role.SME)
        self.assertTrue(membership.has_permission('manage_scheduling'))
        self.assertTrue(membership.has_permission('view_attendance'))
        self.assertTrue(membership.has_permission('view_self_training'))
        self.assertTrue(membership.has_permission('view_self_benefits'))
        self.assertTrue(membership.has_permission('view_self_performance'))
        self.assertTrue(membership.has_permission('report_employee_relations'))
        self.assertFalse(membership.has_permission('manage_attendance'))
        self.assertFalse(membership.has_permission('approve_leave'))
        self.assertFalse(membership.has_permission('view_payroll'))
        self.assertFalse(membership.has_permission('manage_training'))
        self.assertFalse(membership.has_permission('manage_employee_relations'))

    def test_manager_can_nominate_and_submit_direct_report_feedback_only(self):
        membership = self._membership('feature-manager', OrganizationMembership.Role.MANAGER)
        self.assertTrue(membership.has_permission('nominate_training'))
        self.assertTrue(membership.has_permission('submit_team_performance_feedback'))
        self.assertTrue(membership.has_permission('view_interviews'))
        self.assertFalse(membership.has_permission('manage_training'))
        self.assertFalse(membership.has_permission('manage_employee_relations'))

    def test_employee_can_submit_confidential_intake_but_not_read_case_management(self):
        membership = self._membership('feature-employee', OrganizationMembership.Role.EMPLOYEE)
        self.assertTrue(membership.has_permission('report_employee_relations'))
        self.assertTrue(membership.has_permission('view_self_training'))
        self.assertFalse(membership.has_permission('manage_employee_relations'))
        self.assertFalse(membership.has_permission('manage_benefits'))
        self.assertFalse(membership.has_permission('manage_performance'))

    def test_hr_can_manage_confidential_cases_and_benefits_but_not_self_approve(self):
        membership = self._membership('feature-hr', OrganizationMembership.Role.HR)
        self.assertTrue(membership.has_permission('manage_employee_relations'))
        self.assertTrue(membership.has_permission('manage_benefits'))
        self.assertTrue(membership.has_permission('manage_performance'))
        self.assertTrue(membership.has_permission('manage_training'))
        self.assertFalse(membership.has_permission('pay_payroll'))
