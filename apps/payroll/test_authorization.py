from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import PayrollPeriod, PayrollRecord


class PayrollAuthorizationBoundaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(name='Payroll Owner Org', slug='payroll-owner-org')
        self.other_organization = Organization.objects.create(name='Payroll Other Org', slug='payroll-other-org')
        self.owner = User.objects.create_user(username='payroll-owner', password='test-password')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMembership.Role.OWNER,
        )
        employee_user = User.objects.create_user(username='other-employee', password='test-password')
        self.employee = Employee.objects.create(
            employee_number='OTHER-0001',
            user=employee_user,
            organization=self.other_organization,
            first_name='Other',
            last_name='Employee',
        )

        self.open_period = PayrollPeriod.objects.create(
            organization=self.other_organization,
            name='Other Open Period',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
            status=PayrollPeriod.Status.OPEN,
        )
        self.calculated_period = PayrollPeriod.objects.create(
            organization=self.other_organization,
            name='Other Calculated Period',
            start_date=date(2026, 9, 16),
            end_date=date(2026, 9, 30),
            status=PayrollPeriod.Status.CALCULATED,
        )
        self.approved_period = PayrollPeriod.objects.create(
            organization=self.other_organization,
            name='Other Approved Period',
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 15),
            status=PayrollPeriod.Status.APPROVED,
        )
        self.draft_record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=self.calculated_period,
            basic_pay=Decimal('1000.00'),
            gross_pay=Decimal('1000.00'),
            net_pay=Decimal('1000.00'),
            status=PayrollRecord.Status.DRAFT,
        )
        self.approved_record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=self.approved_period,
            basic_pay=Decimal('1000.00'),
            gross_pay=Decimal('1000.00'),
            net_pay=Decimal('1000.00'),
            status=PayrollRecord.Status.APPROVED,
        )

    def login_as_role(self, role, username):
        user = get_user_model().objects.create_user(username=username, password='test-password')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=user,
            role=role,
        )
        self.client.force_login(user)
        return user

    def test_hr_cannot_approve_or_mark_payroll_paid(self):
        self.login_as_role(OrganizationMembership.Role.HR, 'payroll-hr')
        approve = self.client.post(f'/api/payroll/{self.draft_record.id}/approve/')
        pay = self.client.post(f'/api/payroll/{self.approved_record.id}/pay/')
        self.assertEqual(approve.status_code, 403)
        self.assertEqual(pay.status_code, 403)

    def test_ceo_cannot_process_or_mark_payroll_paid(self):
        self.login_as_role(OrganizationMembership.Role.CEO, 'payroll-ceo')
        process = self.client.post('/api/payroll/process/', {'period_id': str(self.open_period.id)})
        pay = self.client.post(f'/api/payroll/{self.approved_record.id}/pay/')
        self.assertEqual(process.status_code, 403)
        self.assertEqual(pay.status_code, 403)

    def test_admin_manager_sme_and_employee_cannot_process_payroll(self):
        denied_roles = (
            OrganizationMembership.Role.ADMIN,
            OrganizationMembership.Role.MANAGER,
            OrganizationMembership.Role.TEAM_LEADER,
            OrganizationMembership.Role.SME,
            OrganizationMembership.Role.EMPLOYEE,
        )
        for index, role in enumerate(denied_roles):
            with self.subTest(role=role):
                self.login_as_role(role, f'payroll-denied-{index}')
                response = self.client.post('/api/payroll/process/', {'period_id': str(self.open_period.id)})
                self.assertEqual(response.status_code, 403)
                self.client.logout()

    def test_owner_cannot_process_or_approve_or_pay_another_organizations_records(self):
        self.client.force_login(self.owner)

        process = self.client.post('/api/payroll/process/', {'period_id': str(self.open_period.id)})
        approve = self.client.post(f'/api/payroll/{self.draft_record.id}/approve/')
        pay = self.client.post(f'/api/payroll/{self.approved_record.id}/pay/')

        self.assertEqual(process.status_code, 404)
        self.assertEqual(approve.status_code, 404)
        self.assertEqual(pay.status_code, 404)

        self.assertEqual(self.open_period.status, PayrollPeriod.Status.OPEN)
        self.assertEqual(self.draft_record.status, PayrollRecord.Status.DRAFT)
        self.assertEqual(self.approved_record.status, PayrollRecord.Status.APPROVED)
