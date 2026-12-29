import csv
from datetime import date
from io import StringIO
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.core.models import AuditEvent
from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .models import PayrollPeriod, PayrollRecord


class PayrollRemittanceExportTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(
            name='Remittance Test Co',
            slug='remittance-test',
        )
        self.user = User.objects.create_user(
            username='remittance-hr',
            password='test-password',
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.HR,
        )
        employee_user = User.objects.create_user(
            username='remittance-employee',
            password='test-password',
        )
        self.employee = Employee.objects.create(
            employee_number='REM-001',
            user=employee_user,
            organization=self.organization,
            first_name='Test',
            last_name='Employee',
        )
        self.period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='Remittance Test Period',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
            status=PayrollPeriod.Status.OPEN,
        )
        self.record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=self.period,
            basic_pay=Decimal('25000.00'),
            gross_pay=Decimal('25000.00'),
            net_pay=Decimal('22000.00'),
            sss_employee=Decimal('625.00'),
            sss_employer=Decimal('1250.00'),
        )
        self.url = f'/api/payroll/remittance/{self.period.id}/sss/'

    def test_remittance_export_is_blocked_until_period_is_approved(self):
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 409)
        self.assertIn('approved or paid', response.json()['detail'])
        self.assertFalse(AuditEvent.objects.filter(action='payroll.remittance_exported').exists())

    def test_approved_period_with_draft_record_is_blocked(self):
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 409)
        self.assertIn('every payroll record', response.json()['detail'].lower())

    def test_approved_period_exports_only_finalized_records_without_caching(self):
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIn('private, no-store', response['Cache-Control'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('625.00', response.content.decode())
        audit_event = AuditEvent.objects.get(action='payroll.remittance_exported')
        self.assertEqual(audit_event.organization, self.organization)
        self.assertEqual(audit_event.actor, self.user)
        self.assertEqual(audit_event.entity_id, str(self.period.id))
        self.assertEqual(audit_event.details, {'export_type': 'sss'})


    def test_bir_export_requires_every_payroll_period_in_the_month_to_be_finalized_and_aggregates_them(self):
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        second_period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='September 16-30',
            start_date=date(2026, 9, 16),
            end_date=date(2026, 9, 30),
            status=PayrollPeriod.Status.OPEN,
        )
        second_record = PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=second_period,
            basic_pay=Decimal('30000.00'),
            gross_pay=Decimal('30000.00'),
            net_pay=Decimal('29000.00'),
            withholding_tax=Decimal('500.00'),
        )
        self.client.login(username='remittance-hr', password='test-password')
        url = f'/api/payroll/remittance/{second_period.id}/bir-1601c/'

        blocked = self.client.get(url)

        self.assertEqual(blocked.status_code, 409)
        self.assertIn('month', blocked.json()['detail'].lower())

        second_period.status = PayrollPeriod.Status.APPROVED
        second_period.save(update_fields=('status', 'updated_at'))
        second_record.status = PayrollRecord.Status.APPROVED
        second_record.save(update_fields=('status', 'updated_at'))

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual(rows[1][1], '55000.00')
        self.assertEqual(rows[1][10], '500.00')



    def test_bir_export_requires_contiguous_coverage_from_the_first_day_of_the_month(self):
        second_period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='October 16-31',
            start_date=date(2026, 10, 16),
            end_date=date(2026, 10, 31),
            status=PayrollPeriod.Status.APPROVED,
        )
        PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=second_period,
            status=PayrollRecord.Status.APPROVED,
            basic_pay=Decimal('25000.00'),
            gross_pay=Decimal('25000.00'),
            net_pay=Decimal('22000.00'),
        )
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(
            f'/api/payroll/remittance/{second_period.id}/bir-1601c/'
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('complete calendar month', response.json()['detail'].lower())


    def test_bir_export_requires_the_month_end_payroll_period(self):
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(
            f'/api/payroll/remittance/{self.period.id}/bir-1601c/'
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('month-end', response.json()['detail'].lower())


    def test_bir_export_applies_the_remaining_annual_thirteenth_month_exemption(self):
        prior_period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='August 16-31',
            start_date=date(2026, 8, 16),
            end_date=date(2026, 8, 31),
            status=PayrollPeriod.Status.APPROVED,
        )
        PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=prior_period,
            status=PayrollRecord.Status.APPROVED,
            basic_pay=Decimal('25000.00'),
            gross_pay=Decimal('105000.00'),
            net_pay=Decimal('105000.00'),
            thirteenth_month=Decimal('80000.00'),
        )
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.thirteenth_month = Decimal('10000.00')
        self.record.gross_pay = Decimal('35000.00')
        self.record.save(update_fields=('status', 'thirteenth_month', 'gross_pay', 'updated_at'))
        second_period = PayrollPeriod.objects.create(
            organization=self.organization,
            name='September 16-30',
            start_date=date(2026, 9, 16),
            end_date=date(2026, 9, 30),
            status=PayrollPeriod.Status.APPROVED,
        )
        PayrollRecord.objects.create(
            employee=self.employee,
            payroll_period=second_period,
            status=PayrollRecord.Status.APPROVED,
            basic_pay=Decimal('25000.00'),
            gross_pay=Decimal('35000.00'),
            net_pay=Decimal('35000.00'),
            thirteenth_month=Decimal('10000.00'),
        )
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(
            f'/api/payroll/remittance/{second_period.id}/bir-1601c/'
        )

        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual(rows[1][1], '70000.00')
        self.assertEqual(rows[1][4], '20000.00')
        self.assertEqual(rows[1][8], '10625.00')

    def test_foreign_organization_remittance_export_is_not_found(self):
        User = get_user_model()
        foreign_org = Organization.objects.create(
            name='Foreign Remittance Co',
            slug='foreign-remittance',
        )
        foreign_user = User.objects.create_user(
            username='foreign-remittance-employee',
            password='test-password',
        )
        foreign_employee = Employee.objects.create(
            employee_number='FOREIGN-REM-001',
            user=foreign_user,
            organization=foreign_org,
            first_name='Foreign',
            last_name='Employee',
        )
        foreign_period = PayrollPeriod.objects.create(
            organization=foreign_org,
            name='Foreign Period',
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 15),
            status=PayrollPeriod.Status.APPROVED,
        )
        PayrollRecord.objects.create(
            employee=foreign_employee,
            payroll_period=foreign_period,
            status=PayrollRecord.Status.APPROVED,
            basic_pay=Decimal('18000.00'),
            gross_pay=Decimal('18000.00'),
            net_pay=Decimal('16000.00'),
        )
        self.period.status = PayrollPeriod.Status.APPROVED
        self.period.save(update_fields=('status', 'updated_at'))
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        self.client.login(username='remittance-hr', password='test-password')

        response = self.client.get(
            f'/api/payroll/remittance/{foreign_period.id}/sss/'
        )

        self.assertEqual(response.status_code, 404)
