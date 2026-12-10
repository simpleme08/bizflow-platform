import json
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership
from .models import ReportRun, SavedReportDefinition


class SavedReportWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Reports Org', slug='reports-org')
        self.hr = User.objects.create_user(username='reports-hr', password='password')
        self.employee_user = User.objects.create_user(username='reports-employee', password='password')
        self.admin = User.objects.create_user(username='reports-admin', password='password')
        self.sme = User.objects.create_user(username='reports-sme', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        OrganizationMembership.objects.create(organization=self.org, user=self.admin, role='ADMIN')
        OrganizationMembership.objects.create(organization=self.org, user=self.sme, role='SME')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='RPT-001', first_name='Report', last_name='Employee')
        AttendanceRecord.objects.create(employee=self.employee, attendance_date=date(2026, 12, 1), clock_in_mode=AttendanceRecord.ClockInMode.UNSCHEDULED, late_minutes=7, overtime_minutes=12)

    def test_report_definition_and_csv_export_are_tenant_scoped(self):
        self.client.login(username='reports-hr', password='password')
        response = self.client.post('/api/reports/saved/', data=json.dumps({
            'name': 'December attendance',
            'dataset': 'ATTENDANCE',
            'columns': ['employee_number', 'employee_name', 'date', 'late_minutes'],
            'filters': {'start': '2026-12-01', 'end': '2026-12-31'},
            'is_shared': True,
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        report_id = response.json()['id']
        response = self.client.post('/api/reports/export/', data=json.dumps({'saved_report_id': report_id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response['Content-Type'])
        self.assertIn('RPT-001', response.content.decode('utf-8-sig'))
        self.assertEqual(ReportRun.objects.get().row_count, 1)

    def test_payroll_report_requires_payroll_permission_even_when_shared(self):
        report = SavedReportDefinition.objects.create(
            organization=self.org, created_by=self.hr, name='Payroll detail',
            dataset=SavedReportDefinition.Dataset.PAYROLL,
            columns=['employee_number', 'gross_pay', 'net_pay'], filters={}, is_shared=True,
        )
        self.client.login(username='reports-admin', password='password')
        response = self.client.post('/api/reports/export/', data=json.dumps({'saved_report_id': str(report.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 404)


    def test_sme_cannot_create_list_or_export_leave_reports(self):
        leave_report = SavedReportDefinition.objects.create(
            organization=self.org, created_by=self.hr, name='Shared leave detail',
            dataset=SavedReportDefinition.Dataset.LEAVE,
            columns=['employee_number', 'employee_name', 'leave_type', 'start_date', 'end_date', 'total_days', 'status'],
            filters={}, is_shared=True,
        )
        self.client.login(username='reports-sme', password='password')

        listing = self.client.get('/api/reports/saved/')
        self.assertEqual(listing.status_code, 200)
        self.assertNotIn('Shared leave detail', str(listing.json()['reports']))

        creation = self.client.post('/api/reports/saved/', data=json.dumps({
            'name': 'SME leave export', 'dataset': 'LEAVE',
            'columns': ['employee_number', 'employee_name'], 'filters': {},
        }), content_type='application/json')
        self.assertEqual(creation.status_code, 403)
        self.assertFalse(SavedReportDefinition.objects.filter(name='SME leave export').exists())

        export = self.client.post('/api/reports/export/', data=json.dumps({
            'saved_report_id': str(leave_report.id),
        }), content_type='application/json')
        self.assertEqual(export.status_code, 404)

    def test_employee_cannot_access_report_builder(self):
        self.client.login(username='reports-employee', password='password')
        response = self.client.get('/api/reports/saved/')
        self.assertEqual(response.status_code, 403)

    def test_invalid_report_columns_are_rejected(self):
        item = SavedReportDefinition(
            organization=self.org, created_by=self.hr, name='Bad report',
            dataset=SavedReportDefinition.Dataset.ATTENDANCE,
            columns=['bank_account_number'], filters={},
        )
        with self.assertRaisesMessage(ValidationError, 'unsupported or duplicate'):
            item.full_clean()


    def test_summary_hides_payroll_metrics_without_payroll_permission(self):
        self.client.login(username='reports-admin', password='password')
        response = self.client.get('/api/reports/')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['payroll']['total_records'])
        self.assertIsNone(response.json()['exceptions']['payroll_review_or_blocked_periods'])

    def test_non_payroll_user_does_not_see_shared_payroll_report_in_listing(self):
        SavedReportDefinition.objects.create(
            organization=self.org, created_by=self.hr, name='Shared payroll',
            dataset=SavedReportDefinition.Dataset.PAYROLL,
            columns=['employee_number', 'gross_pay'], filters={}, is_shared=True,
        )
        self.client.login(username='reports-admin', password='password')
        response = self.client.get('/api/reports/saved/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Shared payroll', str(response.json()['reports']))

    def test_non_boolean_share_flag_is_rejected(self):
        self.client.login(username='reports-hr', password='password')
        response = self.client.post('/api/reports/saved/', data=json.dumps({
            'name': 'Accidentally shared', 'dataset': 'ATTENDANCE',
            'columns': ['employee_number'], 'filters': {}, 'is_shared': 'false',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SavedReportDefinition.objects.filter(name='Accidentally shared').exists())

    def test_report_definition_is_not_visible_across_tenants(self):
        other = Organization.objects.create(name='Other Reports', slug='other-reports')
        other_owner = get_user_model().objects.create_user(username='other-report-owner', password='password')
        OrganizationMembership.objects.create(organization=other, user=other_owner, role='HR')
        report = SavedReportDefinition.objects.create(
            organization=other, created_by=other_owner, name='Other tenant',
            dataset=SavedReportDefinition.Dataset.ATTENDANCE,
            columns=['employee_number'], filters={}, is_shared=True,
        )
        self.client.login(username='reports-hr', password='password')
        response = self.client.post('/api/reports/export/', data=json.dumps({'saved_report_id': str(report.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 404)
