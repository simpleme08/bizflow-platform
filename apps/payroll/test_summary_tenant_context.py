from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import PayrollPeriod, PayrollRecord


class PayrollSummaryTenantContextTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='multi-org-hr', password='safe-password')
        self.org_one = Organization.objects.create(name='Summary One', slug='summary-one')
        self.org_two = Organization.objects.create(name='Summary Two', slug='summary-two')
        OrganizationMembership.objects.create(
            user=self.user, organization=self.org_one, role=OrganizationMembership.Role.HR,
        )
        OrganizationMembership.objects.create(
            user=self.user, organization=self.org_two, role=OrganizationMembership.Role.HR,
        )

        employee_one_user = User.objects.create_user(username='summary-employee-one')
        employee_two_user = User.objects.create_user(username='summary-employee-two')
        employee_one = Employee.objects.create(
            organization=self.org_one, user=employee_one_user, employee_number='SUM-001',
            first_name='One', last_name='Employee',
        )
        employee_two = Employee.objects.create(
            organization=self.org_two, user=employee_two_user, employee_number='SUM-002',
            first_name='Two', last_name='Employee',
        )
        self.period_one = PayrollPeriod.objects.create(
            organization=self.org_one, name='Org One Period',
            start_date='2026-11-01', end_date='2026-11-15',
        )
        self.period_two = PayrollPeriod.objects.create(
            organization=self.org_two, name='Org Two Period',
            start_date='2026-11-01', end_date='2026-11-15',
        )
        PayrollRecord.objects.create(
            employee=employee_one, payroll_period=self.period_one,
            gross_pay=Decimal('10000.00'), net_pay=Decimal('9000.00'),
        )
        PayrollRecord.objects.create(
            employee=employee_two, payroll_period=self.period_two,
            gross_pay=Decimal('20000.00'), net_pay=Decimal('18000.00'),
        )
        self.client.force_login(self.user)

    def select_organization(self, organization):
        session = self.client.session
        session['active_organization_id'] = str(organization.id)
        session.save()

    def test_multi_org_user_must_select_an_organization(self):
        response = self.client.get('/api/payroll/summary/')
        self.assertEqual(response.status_code, 403)

    def test_summary_uses_explicitly_selected_organization(self):
        self.select_organization(self.org_two)
        response = self.client.get('/api/payroll/summary/')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['period']['id'], str(self.period_two.id))
        self.assertEqual(payload['period']['name'], 'Org Two Period')
        self.assertEqual(payload['net_pay'], '18000.00')

    def test_period_id_from_another_organization_is_not_accessible(self):
        self.select_organization(self.org_two)
        response = self.client.get(f'/api/payroll/summary/?period_id={self.period_one.id}')
        self.assertEqual(response.status_code, 404)
