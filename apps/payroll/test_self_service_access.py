from datetime import date, datetime, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .completion import apply_record_adjustments
from .models import EmployeeSalary, EmployeeSalaryHistory, PayrollAdjustment, PayrollPeriod, PayrollRecord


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
        self.period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='September 2026',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
        )
        self.record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=self.period,
            basic_pay=Decimal('10000.00'),
            gross_pay=Decimal('10000.00'),
            net_pay=Decimal('9000.00'),
            status=PayrollRecord.Status.DRAFT,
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

    def test_payslip_uses_salary_effective_for_the_pay_period_and_distinct_workdays(self):
        EmployeeSalary.objects.create(
            employee=self.employee,
            basic_salary=Decimal('50000.00'),
            effective_date=date(2026, 10, 1),
        )
        EmployeeSalaryHistory.objects.create(
            employee=self.employee,
            basic_salary=Decimal('30000.00'),
            effective_date=date(2026, 9, 1),
        )
        for segment, day, start, end in (
            (1, date(2026, 9, 2), time(8, 0), time(12, 0)),
            (2, date(2026, 9, 2), time(13, 0), time(17, 0)),
            (1, date(2026, 9, 3), time(8, 0), time(12, 0)),
        ):
            AttendanceRecord.objects.create(
                employee=self.employee,
                segment_number=segment,
                attendance_date=day,
                time_in=timezone.make_aware(datetime.combine(day, start)),
                time_out=timezone.make_aware(datetime.combine(day, end)),
            )
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        self.client.force_login(self.user)

        with patch('apps.payroll.payslip_views.canvas.Canvas') as canvas_factory:
            response = self.client.get(f'/api/payroll/{self.record.id}/payslip/')

        self.assertEqual(response.status_code, 200)
        self.assertIn('private, no-store', response['Cache-Control'])
        rendered_text = [
            call.args[2]
            for call in canvas_factory.return_value.drawString.call_args_list
            if len(call.args) >= 3
        ]
        self.assertIn('PHP 30,000.00', rendered_text)
        self.assertNotIn('PHP 50,000.00', rendered_text)
        self.assertIn('2', rendered_text)
        self.assertIn('12.00', rendered_text)
        self.assertIn('Not yet paid', rendered_text)

    def test_deactivated_membership_cannot_download_a_payslip(self):
        self.membership.is_active = False
        self.membership.save(update_fields=('is_active', 'updated_at'))
        self.client.force_login(self.user)

        response = self.client.get(f'/api/payroll/{self.record.id}/payslip/')

        self.assertEqual(response.status_code, 403)
