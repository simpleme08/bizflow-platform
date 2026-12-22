from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from unittest.mock import patch

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership

from .hardening import PayrollConfidence
from .models import PayrollPeriod, PayrollRecord


class PayrollAuthoritySeparationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(name='Authority Test Co', slug='authority-test')
        self.other_organization = Organization.objects.create(name='Other Authority Co', slug='other-authority')
        self.processor = User.objects.create_user(username='processor', password='password')
        self.approver = User.objects.create_user(username='approver', password='password')
        self.payer = User.objects.create_user(username='payer', password='password')
        OrganizationMembership.objects.create(organization=self.organization, user=self.processor, role=OrganizationMembership.Role.HR)
        OrganizationMembership.objects.create(organization=self.organization, user=self.approver, role=OrganizationMembership.Role.CEO)
        OrganizationMembership.objects.create(organization=self.organization, user=self.payer, role=OrganizationMembership.Role.OWNER)
        employee_user = User.objects.create_user(username='authority-employee', password='password')
        self.employee = Employee.objects.create(employee_number='AUTH-001', user=employee_user, organization=self.organization, first_name='Test', last_name='Employee')
        self.period = PayrollPeriod.objects.create(organization=self.organization, name='Authority Test Period', start_date=date(2026, 8, 1), end_date=date(2026, 8, 15), status=PayrollPeriod.Status.CALCULATED, processed_by=self.processor)
        self.record = PayrollRecord.objects.create(employee=self.employee, payroll_period=self.period, basic_pay=Decimal('10000.00'), gross_pay=Decimal('10000.00'), net_pay=Decimal('10000.00'))

    def test_processor_cannot_approve_own_payroll(self):
        self.client.login(username='processor', password='password')
        response = self.client.post(f'/api/payroll/{self.record.id}/approve/')
        self.assertEqual(response.status_code, 403)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.DRAFT)

    def test_non_approver_cannot_approve_payroll(self):
        self.client.login(username='processor', password='password')
        response = self.client.post(f'/api/payroll/{self.record.id}/approve/')
        self.assertEqual(response.status_code, 403)

    def test_approver_can_approve_but_cannot_pay(self):
        self.client.login(username='approver', password='password')
        response = self.client.post(f'/api/payroll/{self.record.id}/approve/')
        self.assertEqual(response.status_code, 200)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.APPROVED)
        self.period.refresh_from_db()
        self.assertEqual(self.period.approved_by_id, self.approver.id)
        response = self.client.post(f'/api/payroll/{self.record.id}/pay/')
        self.assertEqual(response.status_code, 403)

    def test_payment_authority_must_be_distinct_from_processor_and_approver(self):
        self.client.login(username='approver', password='password')
        self.assertEqual(self.client.post(f'/api/payroll/{self.record.id}/approve/').status_code, 200)
        self.client.logout()
        self.client.login(username='payer', password='password')
        response = self.client.post(f'/api/payroll/{self.record.id}/pay/')
        self.assertEqual(response.status_code, 200)
        self.record.refresh_from_db()
        self.period.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.PAID)
        self.assertEqual(self.period.paid_by_id, self.payer.id)
        self.assertEqual(self.period.status, PayrollPeriod.Status.PAID)

    def test_cannot_pay_an_approved_record_before_the_entire_period_is_approved(self):
        User = get_user_model()
        second_user = User.objects.create_user(username='authority-employee-two', password='password')
        second_employee = Employee.objects.create(
            employee_number='AUTH-002', user=second_user, organization=self.organization,
            first_name='Second', last_name='Employee',
        )
        PayrollRecord.objects.create(
            employee=second_employee,
            payroll_period=self.period,
            basic_pay=Decimal('12000.00'),
            gross_pay=Decimal('12000.00'),
            net_pay=Decimal('12000.00'),
        )
        self.record.status = PayrollRecord.Status.APPROVED
        self.record.save(update_fields=('status', 'updated_at'))
        self.period.approved_by = self.approver
        self.period.save(update_fields=('approved_by', 'updated_at'))

        self.client.login(username='payer', password='password')
        response = self.client.post(f'/api/payroll/{self.record.id}/pay/')

        self.assertEqual(response.status_code, 409)
        self.record.refresh_from_db()
        self.period.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.APPROVED)
        self.assertEqual(self.period.status, PayrollPeriod.Status.CALCULATED)

    def test_cross_tenant_record_cannot_be_approved(self):
        User = get_user_model()
        foreign_employee_user = User.objects.create_user(username='foreign-employee', password='password')
        foreign_employee = Employee.objects.create(
            employee_number='FOREIGN-001', user=foreign_employee_user, organization=self.other_organization,
            first_name='Foreign', last_name='Employee',
        )
        foreign_period = PayrollPeriod.objects.create(
            organization=self.other_organization, name='Foreign Period', start_date=date(2026, 8, 1),
            end_date=date(2026, 8, 15), status=PayrollPeriod.Status.CALCULATED,
        )
        foreign_record = PayrollRecord.objects.create(
            employee=foreign_employee, payroll_period=foreign_period, basic_pay=Decimal('10000.00'),
            gross_pay=Decimal('10000.00'), net_pay=Decimal('10000.00'),
        )
        self.client.login(username='approver', password='password')
        response = self.client.post(f'/api/payroll/{foreign_record.id}/approve/')
        self.assertEqual(response.status_code, 404)
        foreign_record.refresh_from_db()
        self.assertEqual(foreign_record.status, PayrollRecord.Status.DRAFT)

    def test_cross_tenant_record_cannot_be_paid(self):
        User = get_user_model()
        foreign_employee_user = User.objects.create_user(username='foreign-paid-employee', password='password')
        foreign_employee = Employee.objects.create(
            employee_number='FOREIGN-002', user=foreign_employee_user, organization=self.other_organization,
            first_name='Foreign', last_name='Paid',
        )
        foreign_period = PayrollPeriod.objects.create(
            organization=self.other_organization, name='Foreign Paid Period', start_date=date(2026, 8, 1),
            end_date=date(2026, 8, 15), status=PayrollPeriod.Status.APPROVED,
        )
        foreign_record = PayrollRecord.objects.create(
            employee=foreign_employee, payroll_period=foreign_period, status=PayrollRecord.Status.APPROVED,
            basic_pay=Decimal('10000.00'), gross_pay=Decimal('10000.00'), net_pay=Decimal('10000.00'),
        )
        self.client.login(username='payer', password='password')
        response = self.client.post(f'/api/payroll/{foreign_record.id}/pay/')
        self.assertEqual(response.status_code, 404)
        foreign_record.refresh_from_db()
        self.assertEqual(foreign_record.status, PayrollRecord.Status.APPROVED)

    @override_settings(ENVIRONMENT='production')
    def test_production_approval_is_blocked_when_confidence_is_not_ready(self):
        PayrollPeriod.objects.filter(pk=self.period.pk).update(confidence_status='REVIEW')
        self.client.login(username='approver', password='password')

        response = self.client.post(f'/api/payroll/{self.record.id}/approve/')

        self.assertEqual(response.status_code, 409)
        self.assertIn('confidence status', response.json()['detail'].lower())
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.DRAFT)

    @override_settings(ENVIRONMENT='production')
    @patch('apps.payroll.hardening.PayrollCalculator.process_period')
    @patch('apps.payroll.hardening.PayrollConfidence.preflight')
    def test_production_processing_is_blocked_when_confidence_is_review(self, preflight, process_period):
        preflight.return_value = {
            'confidence': 'REVIEW',
            'errors': [],
            'warnings': ['Statutory rules require review.'],
        }

        with self.assertRaisesMessage(ValueError, 'blocked until the statutory rule engine'):
            PayrollConfidence.process_period(self.period, self.organization, actor=self.processor)

        process_period.assert_not_called()
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.DRAFT)

    def test_approval_rolls_back_when_audit_write_fails(self):
        self.client.login(username='approver', password='password')
        with patch('apps.payroll.hardening_views.record_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaisesMessage(RuntimeError, 'audit unavailable'):
                self.client.post(f'/api/payroll/{self.record.id}/approve/')

        self.record.refresh_from_db()
        self.period.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.DRAFT)
        self.assertEqual(self.period.status, PayrollPeriod.Status.CALCULATED)
        self.assertIsNone(self.period.approved_by_id)

    def test_payment_rolls_back_when_audit_write_fails(self):
        self.client.login(username='approver', password='password')
        self.assertEqual(self.client.post(f'/api/payroll/{self.record.id}/approve/').status_code, 200)
        self.client.logout()
        self.client.login(username='payer', password='password')

        with patch('apps.payroll.hardening_views.record_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaisesMessage(RuntimeError, 'audit unavailable'):
                self.client.post(f'/api/payroll/{self.record.id}/pay/')

        self.record.refresh_from_db()
        self.period.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.APPROVED)
        self.assertEqual(self.period.status, PayrollPeriod.Status.APPROVED)
        self.assertIsNone(self.period.paid_by_id)

    def test_duplicate_payment_is_rejected_without_changing_paid_record(self):
        self.client.login(username='approver', password='password')
        self.assertEqual(self.client.post(f'/api/payroll/{self.record.id}/approve/').status_code, 200)
        self.client.logout()
        self.client.login(username='payer', password='password')
        self.assertEqual(self.client.post(f'/api/payroll/{self.record.id}/pay/').status_code, 200)
        response = self.client.post(f'/api/payroll/{self.record.id}/pay/')
        self.assertEqual(response.status_code, 409)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, PayrollRecord.Status.PAID)
