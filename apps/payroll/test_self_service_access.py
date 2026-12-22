from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from unittest.mock import patch

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .completion import apply_record_adjustments
from .models import PayrollAdjustment, PayrollPeriod, PayrollRecord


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


    def test_payslip_does_not_add_applied_adjustments_twice_to_totals(self):
        PayrollAdjustment.objects.create(
            payroll_record=self.record,
            kind=PayrollAdjustment.Kind.EARNING,
            description='Approved allowance',
            amount=Decimal('500.00'),
            approved=True,
        )
        PayrollAdjustment.objects.create(
            payroll_record=self.record,
            kind=PayrollAdjustment.Kind.DEDUCTION,
            description='Approved deduction',
            amount=Decimal('200.00'),
            approved=True,
        )
        self.record = apply_record_adjustments(self.record)
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))

        self.client.force_login(self.user)
        with patch('apps.payroll.payslip_views.canvas.Canvas') as canvas_factory:
            response = self.client.get(f'/api/payroll/{self.record.id}/payslip/')

        self.assertEqual(response.status_code, 200)
        rendered_amounts = [
            call.args[2]
            for call in canvas_factory.return_value.drawRightString.call_args_list
        ]
        self.assertIn('PHP 10,500.00', rendered_amounts)
        self.assertIn('PHP 200.00', rendered_amounts)
        self.assertNotIn('PHP 11,000.00', rendered_amounts)
        self.assertNotIn('PHP 400.00', rendered_amounts)

    def test_deactivated_membership_cannot_download_a_payslip(self):
        self.membership.is_active = False
        self.membership.save(update_fields=('is_active', 'updated_at'))
        self.client.force_login(self.user)

        response = self.client.get(f'/api/payroll/{self.record.id}/payslip/')

        self.assertEqual(response.status_code, 403)
