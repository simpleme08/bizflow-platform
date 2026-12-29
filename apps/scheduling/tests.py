from django.test import TestCase, Client as TestClient
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth.models import User
from datetime import date, timedelta

from apps.core.models import AuditEvent
from apps.attendance.models import AttendanceRecord
from apps.organization.models import Organization, OrganizationMembership
from apps.employees.models import Employee, EmployeeAssignment
from apps.workforce.models import ShiftTemplate, Client, ClientSite, ScheduleRule, CoverShift, ScheduleException


class ShiftSchedulingTests(TestCase):
    def setUp(self):
        self.client = TestClient()
        self.organization = Organization.objects.create(slug='test-org', name='Test Organization')
        self.user = User.objects.create_user(username='manager', password='TestPass123!')
        self.membership = OrganizationMembership.objects.create(user=self.user, organization=self.organization, role=OrganizationMembership.Role.MANAGER)
        self.client.login(username='manager', password='TestPass123!')
        self.manager_profile = Employee.objects.create(
            employee_number='MGR-001',
            user=self.user,
            organization=self.organization,
            first_name='Manager',
            last_name='User',
            is_active=True,
            status=Employee.Status.REGULAR,
        )
        self.shift_day = ShiftTemplate.objects.create(name='Day Shift', start_time='08:00', end_time='17:00')
        self.shift_night = ShiftTemplate.objects.create(name='Night Shift', start_time='22:00', end_time='07:00')
        self.client_obj = Client.objects.create(organization=self.organization, code='TEST', name='Test Client')
        self.site = ClientSite.objects.create(client=self.client_obj, name='Test Site')
        self.employee = Employee.objects.create(employee_number='EMP-001', user=User.objects.create_user(username='emp1', password='EmpPass123!'), organization=self.organization, manager=self.manager_profile, first_name='John', last_name='Doe', is_active=True, status=Employee.Status.REGULAR)

    def test_scheduling_page_requires_login(self):
        self.client.logout()
        response = self.client.get('/scheduling/')
        self.assertEqual(response.status_code, 401)

    def test_get_shifts_returns_global_templates(self):
        response = self.client.get('/api/scheduling/shifts/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['shifts']), 2)
        self.assertEqual(data['shifts'][0]['name'], 'Day Shift')

    def test_get_shifts_does_not_expose_other_organization_templates(self):
        other_org = Organization.objects.create(slug='other-org', name='Other Organization')
        other_shift = ShiftTemplate.objects.create(organization=other_org, name='Other Tenant Shift', start_time='09:00', end_time='18:00')
        response = self.client.get('/api/scheduling/shifts/')
        self.assertEqual(response.status_code, 200)
        shift_ids = {item['id'] for item in response.json()['shifts']}
        self.assertNotIn(str(other_shift.id), shift_ids)


    def test_employee_cannot_list_client_sites_through_scheduling_api(self):
        employee_user = User.objects.create_user(username='client-list-employee', password='EmpPass123!')
        OrganizationMembership.objects.create(user=employee_user, organization=self.organization, role=OrganizationMembership.Role.EMPLOYEE)
        self.client.login(username='client-list-employee', password='EmpPass123!')
        response = self.client.get('/api/scheduling/clients/')
        self.assertEqual(response.status_code, 403)

    def test_get_employees_returns_active_only(self):
        Employee.objects.create(employee_number='EMP-002', user=User.objects.create_user(username='emp2', password='EmpPass123!'), organization=self.organization, first_name='Jane', last_name='Smith', is_active=False, status=Employee.Status.SEPARATED)
        response = self.client.get('/api/scheduling/employees/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data['employees']), 1)
        self.assertEqual(data['employees'][0]['name'], 'John Doe')

    def test_assign_shift_creates_assignment(self):
        response = self.client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(self.employee.id), 'shift_id': str(self.shift_day.id), 'client_id': str(self.client_obj.id), 'site_id': str(self.site.id), 'start_date': '2026-09-01', 'end_date': None, 'is_primary': True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'created')
        assignment = EmployeeAssignment.objects.filter(employee=self.employee).first()
        self.assertIsNotNone(assignment)
        self.assertEqual(assignment.shift_template, self.shift_day)
        self.assertEqual(assignment.client, self.client_obj)
        self.assertTrue(assignment.is_primary)

    def test_duplicate_overlapping_shift_assignment_is_rejected(self):
        EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 30),
        )
        response = self.client.post(
            '/api/scheduling/assign/',
            content_type='application/json',
            data={
                'employee_id': str(self.employee.id),
                'shift_id': str(self.shift_day.id),
                'start_date': '2026-09-15',
                'end_date': '2026-10-15',
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(EmployeeAssignment.objects.filter(employee=self.employee).count(), 1)

    def test_assign_shift_rejects_string_for_primary_flag(self):
        response = self.client.post(
            '/api/scheduling/assign/',
            content_type='application/json',
            data={
                'employee_id': str(self.employee.id),
                'shift_id': str(self.shift_day.id),
                'start_date': '2026-10-01',
                'is_primary': 'false',
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(EmployeeAssignment.objects.filter(employee=self.employee).exists())

    def test_cross_organization_shift_cannot_be_assigned(self):
        other_org = Organization.objects.create(slug='other-org', name='Other Organization')
        other_shift = ShiftTemplate.objects.create(organization=other_org, name='Other Tenant Shift', start_time='09:00', end_time='18:00')
        response = self.client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(self.employee.id), 'shift_id': str(other_shift.id), 'start_date': '2026-09-01'})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(EmployeeAssignment.objects.filter(employee=self.employee).exists())

    def test_delete_assignment_removes_shift(self):
        future_start_date = timezone.localdate() + timedelta(days=1)
        assignment = EmployeeAssignment.objects.create(employee=self.employee, shift_template=self.shift_day, client=self.client_obj, start_date=future_start_date)
        response = self.client.delete('/api/scheduling/delete/', content_type='application/json', data={'assignment_id': str(assignment.id)})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EmployeeAssignment.objects.filter(id=assignment.id).exists())
        self.assertTrue(AuditEvent.objects.filter(organization=self.organization, actor=self.user, action='scheduling.assignment_deleted', entity_id=str(assignment.id)).exists())

    def test_past_assignment_cannot_be_deleted(self):
        assignment = EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            start_date=date(2026, 11, 29),
        )
        response = self.client.delete(
            '/api/scheduling/delete/',
            content_type='application/json',
            data={'assignment_id': str(assignment.id)},
        )

        self.assertEqual(response.status_code, 409)
        self.assertTrue(EmployeeAssignment.objects.filter(id=assignment.id).exists())
        self.assertFalse(AuditEvent.objects.filter(action='scheduling.assignment_deleted', entity_id=str(assignment.id)).exists())

    def test_assignment_with_attendance_history_cannot_be_deleted(self):
        assignment = EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            start_date=date(2026, 12, 1),
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=date(2026, 12, 2),
            segment_number=1,
            clock_in_mode=AttendanceRecord.ClockInMode.UNSCHEDULED,
            time_in=None,
            time_out=None,
            status=AttendanceRecord.Status.PRESENT,
        )
        response = self.client.delete(
            '/api/scheduling/delete/',
            content_type='application/json',
            data={'assignment_id': str(assignment.id)},
        )

        self.assertEqual(response.status_code, 409)
        self.assertTrue(EmployeeAssignment.objects.filter(id=assignment.id).exists())

    def test_scheduling_mutations_require_csrf(self):
        csrf_client = TestClient(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='manager', password='TestPass123!'))
        response = csrf_client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(self.employee.id), 'shift_id': str(self.shift_day.id), 'start_date': '2026-09-01'})
        self.assertEqual(response.status_code, 403)

    def test_non_manager_cannot_assign_shifts(self):
        employee_user = User.objects.create_user(username='emp3', password='EmpPass123!')
        OrganizationMembership.objects.create(user=employee_user, organization=self.organization, role=OrganizationMembership.Role.EMPLOYEE)
        self.client.login(username='emp3', password='EmpPass123!')
        response = self.client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(self.employee.id), 'shift_id': str(self.shift_day.id), 'start_date': '2026-09-01'})
        self.assertEqual(response.status_code, 403)

    def test_ineligible_employee_is_not_assignable(self):
        self.employee.status = Employee.Status.SUSPENDED
        self.employee.is_active = False
        self.employee.save(update_fields=('status', 'is_active', 'updated_at'))
        response = self.client.get('/api/scheduling/employees/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['employees'], [])
        response = self.client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(self.employee.id), 'shift_id': str(self.shift_day.id), 'start_date': '2026-09-01'})
        self.assertEqual(response.status_code, 409)

    def test_cross_organization_assignment_is_rejected(self):
        other_org = Organization.objects.create(slug='other-org', name='Other Organization')
        other_employee = Employee.objects.create(employee_number='OTHER-001', user=User.objects.create_user(username='other', password='EmpPass123!'), organization=other_org, first_name='Other', last_name='Employee', is_active=True, status=Employee.Status.REGULAR)
        response = self.client.post('/api/scheduling/assign/', content_type='application/json', data={'employee_id': str(other_employee.id), 'shift_id': str(self.shift_day.id), 'start_date': '2026-09-01'})
        self.assertEqual(response.status_code, 400)


    def test_hr_and_sme_can_load_assignable_employees(self):
        for role, username in (
            (OrganizationMembership.Role.HR, 'hr-schedule-list'),
            (OrganizationMembership.Role.SME, 'sme-schedule-list'),
        ):
            with self.subTest(role=role):
                user = User.objects.create_user(username=username, password='TestPass123!')
                OrganizationMembership.objects.create(
                    user=user,
                    organization=self.organization,
                    role=role,
                )
                self.client.force_login(user)
                response = self.client.get('/api/scheduling/employees/')
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(
                    [row['id'] for row in response.json()['employees']],
                    [str(self.employee.id), str(self.manager_profile.id)],
                )

    def test_employee_selection_does_not_reset_after_change(self):
        # Regression guard for the scheduling page's former change handler:
        # form.reset() cleared the employee dropdown immediately after selection.
        from pathlib import Path
        template_path = Path(__file__).resolve().parents[2] / 'templates' / 'scheduling' / 'schedule.html'
        template = template_path.read_text(encoding='utf-8')
        self.assertIn('const selectedEmployeeId = employeeSelect.value;', template)
        self.assertIn('employeeSelect.value = selectedEmployeeId;', template)


    def test_resolved_schedule_uses_effective_employee_assignment(self):
        from apps.workforce.scheduling import resolve_schedule
        EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            client=self.client_obj,
            client_site=self.site,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 31),
            is_primary=True,
        )
        resolved = resolve_schedule(self.employee, date(2026, 10, 15))
        self.assertEqual(resolved['kind'], 'SCHEDULED')
        self.assertEqual(resolved['shift'], self.shift_day)
        self.assertEqual(resolved['client'], self.client_obj)
        self.assertEqual(resolved['client_site'], self.site)

    def test_recurring_rule_rest_day_overrides_legacy_assignment(self):
        from apps.workforce.scheduling import resolve_schedule
        EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 31),
            is_primary=True,
        )
        ScheduleRule.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            effective_from=date(2026, 10, 1),
            effective_to=date(2026, 10, 31),
            weekdays=[0],
            rest_days=[],
        )
        resolved = resolve_schedule(self.employee, date(2026, 10, 13))
        self.assertEqual(resolved['kind'], 'REST')
        self.assertIsNone(resolved['shift'])

    def test_employee_can_view_only_their_own_ess_schedule(self):
        OrganizationMembership.objects.create(
            user=self.employee.user,
            organization=self.organization,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=self.shift_day,
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 31),
            is_primary=True,
        )
        self.client.force_login(self.employee.user)
        response = self.client.get(
            '/api/ess/schedule/',
            {'start_date': '2026-10-15', 'end_date': '2026-10-16'},
        )
        self.assertEqual(response.status_code, 200, response.content)
        schedule = response.json()['schedule']
        self.assertEqual(len(schedule), 2)
        self.assertEqual(schedule[0]['shift'], 'Day Shift')
        self.assertEqual(schedule[0]['start_time'], '08:00')

    def test_ess_schedule_rejects_invalid_or_oversized_ranges(self):
        OrganizationMembership.objects.create(
            user=self.employee.user,
            organization=self.organization,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        self.client.force_login(self.employee.user)
        invalid = self.client.get('/api/ess/schedule/', {'start_date': '2026-10-20', 'end_date': '2026-10-01'})
        self.assertEqual(invalid.status_code, 400)
        oversized = self.client.get('/api/ess/schedule/', {'start_date': '2025-01-01', 'end_date': '2027-01-02'})
        self.assertEqual(oversized.status_code, 400)


class BulkShiftAssignmentImportTests(TestCase):
    def setUp(self):
        from io import BytesIO
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.BytesIO = BytesIO
        self.Workbook = Workbook
        self.SimpleUploadedFile = SimpleUploadedFile
        self.organization = Organization.objects.create(slug='bulk-shifts', name='Bulk Shift Org')
        self.user = User.objects.create_user(username='hr-bulk', password='TestPass123!')
        OrganizationMembership.objects.create(user=self.user, organization=self.organization, role=OrganizationMembership.Role.HR)
        self.employee = Employee.objects.create(
            employee_number='EMP-BULK-01',
            user=User.objects.create_user(username='bulk-employee'),
            organization=self.organization,
            first_name='Alex',
            last_name='Worker',
            is_active=True,
            status=Employee.Status.REGULAR,
        )
        self.shift = ShiftTemplate.objects.create(name='Bulk Day Shift', start_time='08:00', end_time='17:00')

    def workbook_upload(self, rows, filename='assignments.xlsx'):
        workbook = self.Workbook()
        sheet = workbook.active
        sheet.append(['Employee Number', 'Shift Name', 'Start Date', 'End Date', 'Client Code', 'Site Name', 'Primary'])
        for row in rows:
            sheet.append(row)
        buffer = self.BytesIO()
        workbook.save(buffer)
        return self.SimpleUploadedFile(filename, buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def test_hr_can_download_template_and_import_shift_assignments(self):
        self.client.login(username='hr-bulk', password='TestPass123!')
        template_response = self.client.get('/api/scheduling/assignment-template/')
        self.assertEqual(template_response.status_code, 200)
        self.assertIn('spreadsheetml', template_response['Content-Type'])
        response = self.client.post('/api/scheduling/assignment-import/', {
            'file': self.workbook_upload([['EMP-BULK-01', 'Bulk Day Shift', date(2026, 10, 12), None, None, None, 'TRUE']])
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['imported'], 1)
        assignment = EmployeeAssignment.objects.get(employee=self.employee)
        self.assertEqual(assignment.shift_template, self.shift)
        self.assertEqual(assignment.start_date, date(2026, 10, 12))
        self.assertTrue(assignment.is_primary)

    def test_sme_can_import_shift_assignments(self):
        sme = User.objects.create_user(username='sme-bulk', password='TestPass123!')
        OrganizationMembership.objects.create(user=sme, organization=self.organization, role=OrganizationMembership.Role.SME)
        self.client.login(username='sme-bulk', password='TestPass123!')
        response = self.client.post('/api/scheduling/assignment-import/', {
            'file': self.workbook_upload([['EMP-BULK-01', 'Bulk Day Shift', date(2026, 10, 13), None, None, None, 'FALSE']])
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['imported'], 1)

    def test_invalid_row_prevents_all_assignments_from_being_saved(self):
        self.client.login(username='hr-bulk', password='TestPass123!')
        response = self.client.post('/api/scheduling/assignment-import/', {
            'file': self.workbook_upload([
                ['EMP-BULK-01', 'Bulk Day Shift', date(2026, 10, 14), None, None, None, 'TRUE'],
                ['UNKNOWN-EMP', 'Bulk Day Shift', date(2026, 10, 15), None, None, None, 'FALSE'],
            ])
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(response.json()['errors']), 1)
        self.assertFalse(EmployeeAssignment.objects.filter(employee=self.employee).exists())

    def test_import_rejects_workbooks_over_1000_rows(self):
        self.client.login(username='hr-bulk', password='TestPass123!')
        rows = [['EMP-BULK-01', 'Bulk Day Shift', date(2026, 10, 20), None, None, None, 'FALSE'] for _ in range(1001)]
        response = self.client.post('/api/scheduling/assignment-import/', {'file': self.workbook_upload(rows)})
        self.assertEqual(response.status_code, 400)
        self.assertIn('1,000 assignment rows', response.json()['detail'])
        self.assertFalse(EmployeeAssignment.objects.filter(employee=self.employee).exists())

    def test_employee_cannot_download_shift_assignment_template(self):
        employee_user = User.objects.create_user(username='template-employee', password='TestPass123!')
        OrganizationMembership.objects.create(user=employee_user, organization=self.organization, role=OrganizationMembership.Role.EMPLOYEE)
        self.client.login(username='template-employee', password='TestPass123!')
        response = self.client.get('/api/scheduling/assignment-template/')
        self.assertEqual(response.status_code, 403)

    def test_employee_cannot_import_shift_assignments(self):
        employee_user = User.objects.create_user(username='employee-bulk', password='TestPass123!')
        OrganizationMembership.objects.create(user=employee_user, organization=self.organization, role=OrganizationMembership.Role.EMPLOYEE)
        self.client.login(username='employee-bulk', password='TestPass123!')
        response = self.client.post('/api/scheduling/assignment-import/', {
            'file': self.workbook_upload([['EMP-BULK-01', 'Bulk Day Shift', date(2026, 10, 16), None, None, None, 'FALSE']])
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EmployeeAssignment.objects.filter(employee=self.employee).exists())

class SchedulingDecisionHardeningTests(TestCase):
    def setUp(self):
        self.client = TestClient()
        self.organization = Organization.objects.create(slug='decision-org', name='Decision Organization')
        self.manager_user = User.objects.create_user(username='decision-manager', password='TestPass123!')
        self.membership = OrganizationMembership.objects.create(
            user=self.manager_user,
            organization=self.organization,
            role=OrganizationMembership.Role.MANAGER,
        )
        self.manager_profile = Employee.objects.create(
            employee_number='MGR-DECISION',
            user=self.manager_user,
            organization=self.organization,
            first_name='Decision',
            last_name='Manager',
            is_active=True,
            status=Employee.Status.REGULAR,
        )
        self.client.login(username='decision-manager', password='TestPass123!')
        self.shift_day = ShiftTemplate.objects.create(
            organization=self.organization,
            name='Decision Day Shift',
            start_time='08:00',
            end_time='17:00',
        )
        self.employee_user = User.objects.create_user(username='decision-employee', password='EmpPass123!')
        self.employee = Employee.objects.create(
            employee_number='EMP-DECISION',
            user=self.employee_user,
            organization=self.organization,
            manager=self.manager_profile,
            first_name='Decision',
            last_name='Employee',
            is_active=True,
            status=Employee.Status.REGULAR,
        )

    def test_schedule_exception_creation_rejects_string_rest_day(self):
        response = self.client.post(
            '/api/scheduling/exceptions/',
            data={
                'employee_id': str(self.employee.id),
                'work_date': '2026-11-28',
                'shift_id': str(self.shift_day.id),
                'is_rest_day': 'false',
                'reason': 'Strict boolean test',
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ScheduleException.objects.filter(employee=self.employee, work_date=date(2026, 11, 28)).exists())

    def test_schedule_exception_decision_rejects_string_boolean(self):
        exception = ScheduleException.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 24),
            shift_template=self.shift_day,
            reason='Test exception',
        )
        response = self.client.post(
            f'/api/scheduling/exceptions/{exception.id}/decision/',
            data={'approved': 'false'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        exception.refresh_from_db()
        self.assertFalse(exception.approved)

    def test_schedule_exception_can_be_decided_only_once(self):
        exception = ScheduleException.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 26),
            shift_template=self.shift_day,
            reason='One-time decision test',
        )

        approved = self.client.post(
            f'/api/scheduling/exceptions/{exception.id}/decision/',
            data={'approved': True, 'decision_note': 'Approved by manager'},
            content_type='application/json',
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()['status'], ScheduleException.Status.APPROVED)

        exception.refresh_from_db()
        self.assertEqual(exception.status, ScheduleException.Status.APPROVED)
        self.assertTrue(exception.approved)
        self.assertEqual(exception.decided_by, self.manager_user)
        self.assertIsNotNone(exception.decided_at)
        self.assertEqual(exception.decision_note, 'Approved by manager')

        repeated = self.client.post(
            f'/api/scheduling/exceptions/{exception.id}/decision/',
            data={'approved': False},
            content_type='application/json',
        )
        self.assertEqual(repeated.status_code, 409)
        exception.refresh_from_db()
        self.assertEqual(exception.status, ScheduleException.Status.APPROVED)
        self.assertTrue(exception.approved)

    def test_rejected_schedule_exception_has_terminal_rejected_state(self):
        exception = ScheduleException.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 27),
            shift_template=self.shift_day,
            reason='Rejected decision test',
        )
        response = self.client.post(
            f'/api/scheduling/exceptions/{exception.id}/decision/',
            data={'approved': False, 'decision_note': 'Insufficient coverage'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], ScheduleException.Status.REJECTED)
        exception.refresh_from_db()
        self.assertEqual(exception.status, ScheduleException.Status.REJECTED)
        self.assertFalse(exception.approved)
        self.assertEqual(exception.decided_by, self.manager_user)
        self.assertIsNotNone(exception.decided_at)
        self.assertEqual(exception.decision_note, 'Insufficient coverage')

    def test_decided_schedule_exception_is_immutable_at_model_level(self):
        exception = ScheduleException.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 28),
            shift_template=self.shift_day,
            reason='Immutable decision test',
            status=ScheduleException.Status.REJECTED,
            decided_by=self.manager_user,
            decided_at=timezone.now(),
            decision_note='Rejected once',
        )

        exception.status = ScheduleException.Status.APPROVED
        exception.approved = True
        with self.assertRaises(ValidationError):
            exception.save()

        exception.refresh_from_db()
        self.assertEqual(exception.status, ScheduleException.Status.REJECTED)
        self.assertFalse(exception.approved)
        self.assertEqual(exception.decision_note, 'Rejected once')

        exception.reason = 'Edited after rejection'
        with self.assertRaises(ValidationError):
            exception.save()

    def test_cover_shift_decision_rejects_string_boolean(self):
        cover = CoverShift.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 25),
            shift_template=self.shift_day,
            requested_by=self.employee_user,
            reason='Test cover shift',
        )
        response = self.client.post(
            f'/api/scheduling/cover-shifts/{cover.id}/decision/',
            data={'approved': 'false'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        cover.refresh_from_db()
        self.assertEqual(cover.status, CoverShift.Status.PENDING)

    def test_cover_shift_cannot_be_decided_twice(self):
        cover = CoverShift.objects.create(
            employee=self.employee,
            work_date=date(2026, 11, 26),
            shift_template=self.shift_day,
            requested_by=self.employee_user,
            reason='Test cover shift',
        )
        first = self.client.post(
            f'/api/scheduling/cover-shifts/{cover.id}/decision/',
            data={'approved': True},
            content_type='application/json',
        )
        second = self.client.post(
            f'/api/scheduling/cover-shifts/{cover.id}/decision/',
            data={'approved': False},
            content_type='application/json',
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        cover.refresh_from_db()
        self.assertEqual(cover.status, CoverShift.Status.APPROVED)

    def test_sme_can_access_and_use_shift_scheduling_without_attendance_edit_permission(self):
        self.membership.role = OrganizationMembership.Role.SME
        self.membership.save(update_fields=('role', 'updated_at'))

        self.assertTrue(self.membership.has_permission('manage_scheduling'))
        self.assertFalse(self.membership.has_permission('manage_attendance'))
        self.assertEqual(self.client.get('/scheduling/').status_code, 200)
        self.assertEqual(self.client.get('/api/scheduling/shifts/').status_code, 200)

        response = self.client.post(
            '/api/scheduling/assign/',
            data={
                'employee_id': str(self.employee.id),
                'shift_id': str(self.shift_day.id),
                'start_date': '2026-11-27',
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(EmployeeAssignment.objects.filter(employee=self.employee, shift_template=self.shift_day).exists())

    def test_manager_scheduling_is_limited_to_direct_reports(self):
        coworker = Employee.objects.create(
            employee_number='EMP-OUTSIDE-TEAM',
            user=User.objects.create_user(username='coworker', password='EmpPass123!'),
            organization=self.organization,
            first_name='Casey',
            last_name='Coworker',
            is_active=True,
            status=Employee.Status.REGULAR,
        )

        listed = self.client.get('/api/scheduling/employees/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([row['id'] for row in listed.json()['employees']], [str(self.employee.id)])

        assign = self.client.post(
            '/api/scheduling/assign/',
            content_type='application/json',
            data={'employee_id': str(coworker.id), 'shift_id': str(self.shift_day.id), 'start_date': '2026-12-15'},
        )
        self.assertEqual(assign.status_code, 400)
        self.assertFalse(EmployeeAssignment.objects.filter(employee=coworker).exists())

        schedule = self.client.get(
            '/api/scheduling/employee-schedule/',
            {'employee_id': str(coworker.id), 'start_date': '2026-12-01', 'end_date': '2026-12-31'},
        )
        self.assertEqual(schedule.status_code, 400)

        calendar = self.client.get(
            '/api/scheduling/calendar/',
            {'employee_id': str(coworker.id), 'start_date': '2026-12-01', 'end_date': '2026-12-31'},
        )
        self.assertEqual(calendar.status_code, 400)

        assignment = EmployeeAssignment.objects.create(
            employee=coworker,
            shift_template=self.shift_day,
            start_date=date(2026, 12, 15),
        )
        deleted = self.client.delete(
            '/api/scheduling/delete/',
            content_type='application/json',
            data={'assignment_id': str(assignment.id)},
        )
        self.assertEqual(deleted.status_code, 404)
        self.assertTrue(EmployeeAssignment.objects.filter(pk=assignment.pk).exists())

    def test_manager_cannot_create_schedule_rules_exceptions_or_cover_for_non_report(self):
        coworker = Employee.objects.create(
            employee_number='EMP-OUTSIDE-TEAM-2',
            user=User.objects.create_user(username='coworker2', password='EmpPass123!'),
            organization=self.organization,
            first_name='Taylor',
            last_name='Coworker',
            is_active=True,
            status=Employee.Status.REGULAR,
        )
        payloads = (
            ('/api/scheduling/rules/', {
                'employee_id': str(coworker.id),
                'shift_id': str(self.shift_day.id),
                'effective_from': '2026-12-01',
            }),
            ('/api/scheduling/exceptions/', {
                'employee_id': str(coworker.id),
                'work_date': '2026-12-10',
                'is_rest_day': True,
            }),
            ('/api/scheduling/cover-shifts/', {
                'employee_id': str(coworker.id),
                'shift_id': str(self.shift_day.id),
                'work_date': '2026-12-10',
            }),
        )
        for path, payload in payloads:
            with self.subTest(path=path):
                response = self.client.post(path, data=payload, content_type='application/json')
                self.assertEqual(response.status_code, 400)

class ClockScheduleResolutionTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(slug='clock-schedule-org', name='Clock Schedule Org')
        self.user = User.objects.create_user(username='clock-schedule-employee')
        OrganizationMembership.objects.create(
            user=self.user,
            organization=self.organization,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        self.employee = Employee.objects.create(
            employee_number='CLOCK-SCHED-001',
            user=self.user,
            organization=self.organization,
            first_name='Clock',
            last_name='Employee',
            is_active=True,
            status=Employee.Status.REGULAR,
        )
        self.shift = ShiftTemplate.objects.create(
            name='Recurring Clock Shift',
            start_time='08:00',
            end_time='17:00',
        )
        self.today = timezone.localdate()

    def test_clock_state_uses_recurring_schedule_rule(self):
        from apps.attendance.views import _clock_state

        ScheduleRule.objects.create(
            employee=self.employee,
            shift_template=self.shift,
            effective_from=self.today,
            weekdays=[self.today.weekday()],
        )

        state = _clock_state(self.employee)

        self.assertEqual(state['shift_name'], self.shift.name)
        self.assertTrue(state['assignment_available'])
        self.assertEqual(state['clocking_note'], 'Scheduled shift')

    def test_clock_state_uses_approved_cover_shift(self):
        from apps.attendance.views import _clock_state

        CoverShift.objects.create(
            employee=self.employee,
            work_date=self.today,
            shift_template=self.shift,
            requested_by=self.user,
            status=CoverShift.Status.APPROVED,
            approved_by=self.user,
            approved_at=timezone.now(),
        )

        state = _clock_state(self.employee)

        self.assertEqual(state['shift_name'], self.shift.name)
        self.assertTrue(state['assignment_available'])
        self.assertEqual(state['clocking_note'], 'Approved cover shift')

