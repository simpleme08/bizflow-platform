from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from apps.employees.models import Employee
from apps.organization.models import Organization
from apps.payroll.models import EmployeeSalary, PayrollPeriod, PayrollRecord, PayrollWageRate
from apps.payroll.services import PhilippinePayrollRules, PayrollCalculator
from apps.leave.models import LeaveApplication, LeaveType


class StatutoryRuleRegressionTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(slug='stat-regression', name='Stat Regression')
        self.employee = Employee.objects.create(
            employee_number='STAT-001',
            user=User.objects.create_user(username='stat-employee', password='TestPass123!'),
            organization=self.org,
            first_name='Stat', last_name='Employee',
            status=Employee.Status.REGULAR, is_active=True,
        )
        EmployeeSalary.objects.create(employee=self.employee, basic_salary=Decimal('25000.00'), effective_date=date(2026, 1, 1))

    def test_2025_sss_rate_and_caps_are_registry_defaults(self):
        ee, er = PhilippinePayrollRules.sss(Decimal('50000'))
        self.assertEqual(ee, Decimal('1750.00'))
        self.assertEqual(er, Decimal('3530.00'))

    def test_pagibig_employee_and_employer_cap(self):
        ee, er = PhilippinePayrollRules.pagibig(Decimal('10000'))
        self.assertEqual(ee, Decimal('200.00'))
        self.assertEqual(er, Decimal('200.00'))

    def test_bir_2023_onwards_annual_table(self):
        from apps.payroll.services import PhilippineWithholdingTax
        self.assertEqual(PhilippineWithholdingTax.annual_tax(Decimal('250000')), Decimal('0.00'))
        self.assertEqual(PhilippineWithholdingTax.annual_tax(Decimal('400000')), Decimal('22500.00'))

    def test_2025_philhealth_floor_and_ceiling(self):
        ee, er = PhilippinePayrollRules.philhealth(Decimal('5000'))
        self.assertEqual(ee, Decimal('250.00'))
        ee, er = PhilippinePayrollRules.philhealth(Decimal('150000'))
        self.assertEqual(ee, Decimal('2500.00'))

    def test_effective_wage_order_can_be_selected_by_date(self):
        PayrollWageRate.objects.create(organization=self.org, region_code='NCR', category='NON_AGRICULTURE', daily_rate=Decimal('695.00'), effective_from=date(2025, 7, 18), wage_order='NCR-26')
        PayrollWageRate.objects.create(organization=self.org, region_code='NCR', category='NON_AGRICULTURE', daily_rate=Decimal('755.00'), effective_from=date(2026, 7, 25), wage_order='NCR-27')
        old = PayrollPeriod.objects.create(organization=self.org, name='Old', start_date=date(2026, 7, 1), end_date=date(2026, 7, 24), frequency=PayrollPeriod.Frequency.MONTHLY)
        new = PayrollPeriod.objects.create(organization=self.org, name='New', start_date=date(2026, 7, 25), end_date=date(2026, 8, 24), frequency=PayrollPeriod.Frequency.MONTHLY)
        self.employee.payroll_profile = __import__('apps.payroll.models', fromlist=['PayrollProfile']).PayrollProfile.objects.create(employee=self.employee, wage_region='NCR', wage_category='NON_AGRICULTURE')
        self.assertEqual(PayrollCalculator._wage_rate_for_employee(self.employee, old).daily_rate, Decimal('695.00'))
        self.assertEqual(PayrollCalculator._wage_rate_for_employee(self.employee, new).daily_rate, Decimal('755.00'))

    def test_mwe_without_effective_regional_rate_blocks_preflight(self):
        self.employee.payroll_profile = None
        from apps.payroll.models import PayrollProfile
        PayrollProfile.objects.create(employee=self.employee, minimum_wage_earner=True, wage_region='NCR')
        period = PayrollPeriod.objects.create(
            organization=self.org, name='MWE test', start_date=date(2026, 9, 1), end_date=date(2026, 9, 30),
            frequency=PayrollPeriod.Frequency.MONTHLY,
        )
        result = PayrollCalculator.preflight(period, self.org)
        self.assertTrue(any('effective regional wage rate' in error for error in result['errors']))

    def test_second_semi_monthly_period_blocks_until_prior_period_is_approved(self):
        prior = PayrollPeriod.objects.create(
            organization=self.org,
            name='September 1-15',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
            status=PayrollPeriod.Status.CALCULATED,
        )
        current = PayrollPeriod.objects.create(
            organization=self.org,
            name='September 16-30',
            start_date=date(2026, 9, 16),
            end_date=date(2026, 9, 30),
            status=PayrollPeriod.Status.OPEN,
        )

        preflight = PayrollCalculator.preflight(current, self.org)

        self.assertFalse(preflight['ok'])
        self.assertTrue(any('September 1-15' in error and 'approved or paid' in error for error in preflight['errors']))
        with self.assertRaisesRegex(ValueError, 'prior semi-monthly payroll period'):
            PayrollCalculator.process_period(current, self.org)
        self.assertFalse(PayrollRecord.objects.filter(payroll_period=current).exists())
        current.refresh_from_db()
        self.assertEqual(current.status, PayrollPeriod.Status.OPEN)

    def test_second_semi_monthly_period_requires_an_existing_approved_first_period(self):
        current = PayrollPeriod.objects.create(
            organization=self.org,
            name='November 16-30',
            start_date=date(2026, 11, 16),
            end_date=date(2026, 11, 30),
            status=PayrollPeriod.Status.OPEN,
        )

        preflight = PayrollCalculator.preflight(current, self.org)

        self.assertFalse(preflight['ok'])
        self.assertTrue(any('first semi-monthly payroll period' in error for error in preflight['errors']))
        with self.assertRaisesRegex(ValueError, 'first semi-monthly payroll period'):
            PayrollCalculator.process_period(current, self.org)
        self.assertFalse(PayrollRecord.objects.filter(payroll_period=current).exists())

    def test_first_semi_monthly_period_cannot_be_processed_after_later_period(self):
        later = PayrollPeriod.objects.create(
            organization=self.org,
            name='December 16-31',
            start_date=date(2026, 12, 16),
            end_date=date(2026, 12, 31),
            status=PayrollPeriod.Status.CALCULATED,
        )
        current = PayrollPeriod.objects.create(
            organization=self.org,
            name='December 1-15',
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 15),
            status=PayrollPeriod.Status.OPEN,
        )

        preflight = PayrollCalculator.preflight(current, self.org)

        self.assertFalse(preflight['ok'])
        self.assertTrue(any('later semi-monthly payroll period' in error for error in preflight['errors']))
        with self.assertRaisesRegex(ValueError, 'later semi-monthly payroll period'):
            PayrollCalculator.process_period(current, self.org)
        self.assertFalse(PayrollRecord.objects.filter(payroll_period=current).exists())

    def test_second_semi_monthly_period_uses_only_remaining_statutory_contributions_after_approval(self):
        prior = PayrollPeriod.objects.create(
            organization=self.org,
            name='October 1-15',
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 15),
            status=PayrollPeriod.Status.APPROVED,
        )
        PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=prior,
            sss_employee=Decimal('625.00'),
            philhealth_employee=Decimal('312.50'),
            pagibig_employee=Decimal('100.00'),
            status=PayrollRecord.Status.APPROVED,
        )
        current = PayrollPeriod.objects.create(
            organization=self.org,
            name='October 16-31',
            start_date=date(2026, 10, 16),
            end_date=date(2026, 10, 31),
            status=PayrollPeriod.Status.OPEN,
        )

        preflight = PayrollCalculator.preflight(current, self.org)
        result = PayrollCalculator.calculate(self.employee, current)

        self.assertTrue(preflight['ok'], preflight['errors'])
        self.assertEqual(result['sss_employee'], Decimal('625.00'))
        self.assertEqual(result['philhealth_employee'], Decimal('312.50'))
        self.assertEqual(result['pagibig_employee'], Decimal('100.00'))

    def test_unpaid_leave_is_prorated_to_the_dates_in_each_payroll_period(self):
        leave_type = LeaveType.objects.create(name='Cross-period unpaid', code='CROSS-UL', annual_credits=Decimal('0.00'), is_paid=False)
        LeaveApplication.objects.create(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 8, 12), end_date=date(2026, 8, 17),
            total_days=Decimal('6.00'), reason='Crosses payroll periods',
            status=LeaveApplication.Status.APPROVED,
        )
        first_period = PayrollPeriod.objects.create(
            organization=self.org, name='August 1-15',
            start_date=date(2026, 8, 1), end_date=date(2026, 8, 15),
        )
        second_period = PayrollPeriod.objects.create(
            organization=self.org, name='August 16-31',
            start_date=date(2026, 8, 16), end_date=date(2026, 8, 31),
        )

        first_deduction = PayrollCalculator._unpaid_leave(self.employee, first_period, Decimal('25000.00') / Decimal('22'))
        second_deduction = PayrollCalculator._unpaid_leave(self.employee, second_period, Decimal('25000.00') / Decimal('22'))

        self.assertEqual(first_deduction, Decimal('4545.45'))
        self.assertEqual(second_deduction, Decimal('2272.73'))

    def test_unpaid_leave_proration_preserves_fractional_total_days(self):
        leave_type = LeaveType.objects.create(name='Fractional unpaid', code='FRAC-UL', annual_credits=Decimal('0.00'), is_paid=False)
        LeaveApplication.objects.create(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 8, 12), end_date=date(2026, 8, 17),
            total_days=Decimal('3.00'), reason='Half-day average across dates',
            status=LeaveApplication.Status.APPROVED,
        )
        period = PayrollPeriod.objects.create(
            organization=self.org, name='August 16-31',
            start_date=date(2026, 8, 16), end_date=date(2026, 8, 31),
        )

        deduction = PayrollCalculator._unpaid_leave(self.employee, period, Decimal('25000.00') / Decimal('22'))

        self.assertEqual(deduction, Decimal('1136.36'))

    def test_unpaid_leave_outside_payroll_period_is_not_deducted(self):
        leave_type = LeaveType.objects.create(name='Outside period unpaid', code='OUT-UL', annual_credits=Decimal('0.00'), is_paid=False)
        LeaveApplication.objects.create(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 7, 20), end_date=date(2026, 7, 21),
            total_days=Decimal('2.00'), reason='Outside payroll period',
            status=LeaveApplication.Status.APPROVED,
        )
        period = PayrollPeriod.objects.create(
            organization=self.org, name='August 1-15',
            start_date=date(2026, 8, 1), end_date=date(2026, 8, 15),
        )

        deduction = PayrollCalculator._unpaid_leave(self.employee, period, Decimal('25000.00') / Decimal('22'))

        self.assertEqual(deduction, Decimal('0.00'))

    def test_13th_month_audit_lists_calendar_year_basic_pay(self):
        period = PayrollPeriod.objects.create(
            organization=self.org, name='September', start_date=date(2026, 9, 1), end_date=date(2026, 9, 30),
            frequency=PayrollPeriod.Frequency.MONTHLY,
        )
        PayrollRecord.objects.create(employee=self.employee, payroll_period=period, basic_pay=Decimal('25000'), gross_pay=Decimal('25000'), net_pay=Decimal('23000'), status=PayrollRecord.Status.APPROVED)
        audit = PayrollCalculator.thirteenth_month_audit(self.employee, 2026)
        self.assertEqual(audit['earned_basic_salary'], '25000.00')
        self.assertEqual(audit['thirteenth_month'], '2083.33')
