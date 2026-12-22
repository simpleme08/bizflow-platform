from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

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
