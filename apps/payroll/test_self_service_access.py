from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import PayrollPeriod, PayrollRecord


class PayslipMembershipTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username='payslip-employee', password='password')
        self.organization = Organization.objects.create(name='Payslip Co', slug='payslip-co')
        self.membership = OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        self.employee = Employee.objects.create(
            employee_number='PAY-001', user=self.user, organization=self.organization,
            first_name='Payslip', last_name='Employee',
        )
        period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='September 2026',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
        )
        self.record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=period,
            basic_pay=Decimal('10000.00'),
            gross_pay=Decimal('10000.00'),
            net_pay=Decimal('9000.00'),
            status=PayrollRecord.Status.APPROVED,
        )

    def test_deactivated_membership_cannot_download_a_payslip(self):
        self.membership.is_active = False
        self.membership.save(update_fields=('is_active', 'updated_at'))
        self.client.force_login(self.user)

        response = self.client.get(f'/api/payroll/{self.record.id}/payslip/')

        self.assertEqual(response.status_code, 403)
