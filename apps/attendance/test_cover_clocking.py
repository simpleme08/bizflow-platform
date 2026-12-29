import json
from datetime import date, datetime, time
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from PIL import Image
from openpyxl import Workbook

from apps.attendance.models import AttendanceRecord
from apps.attendance.services import AttendanceCalculator
from apps.attendance.views import TIMEKEEPING_HEADERS
from apps.employees.models import Employee, EmployeeAssignment
from apps.organization.models import Organization, OrganizationMembership
from apps.workforce.models import CoverShift, ScheduleException, ScheduleRule, ShiftTemplate


class FlexibleClockingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='cover-agent', password='clock-password')
        self.organization = Organization.objects.create(name='Cover Operations', slug='cover-operations')
        OrganizationMembership.objects.create(organization=self.organization, user=self.user, role=OrganizationMembership.Role.EMPLOYEE, is_active=True)
        self.employee = Employee.objects.create(employee_number='COVER-0001', user=self.user, organization=self.organization, first_name='Cover', last_name='Agent', is_active=True)
        self.shift = ShiftTemplate.objects.create(name='Night Cover', start_time=time(22), end_time=time(7))
        self.client.login(username='cover-agent', password='clock-password')

    def photo(self, name='clock-proof.jpg'):
        image = Image.new('RGB', (20, 20), 'white')
        buffer = BytesIO(); image.save(buffer, format='JPEG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')

    def test_employee_can_clock_in_without_preassigned_shift(self):
        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'clock_in_mode': 'COVER', 'photo': self.photo()})
        self.assertEqual(response.status_code, 200)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertIsNone(record.assignment_id)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.COVER)
        self.assertIn('schedule reconciliation', record.remarks.lower())

    def test_unassigned_clock_in_can_clock_out(self):
        self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'clock_in_mode': 'COVER', 'photo': self.photo()})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.post('/clock/login/', {'username': 'cover-agent', 'password': 'clock-password'})
        response = self.client.post('/clock/action/', {'action': 'CLOCK_OUT', 'photo': self.photo('out.jpg')})
        self.assertEqual(response.status_code, 200)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertIsNotNone(record.time_out)
        self.assertTrue(record.clock_out_photo)

    def test_cover_punch_can_use_clock_shift_for_metrics(self):
        record = AttendanceRecord(employee=self.employee, clock_shift=self.shift, clock_in_mode=AttendanceRecord.ClockInMode.COVER, attendance_date=date(2026, 8, 10), time_in=timezone.make_aware(datetime(2026, 8, 10, 22, 10)), time_out=timezone.make_aware(datetime(2026, 8, 11, 7, 30)))
        record.full_clean()
        metrics = AttendanceCalculator.calculate(record)
        self.assertEqual(metrics['late_minutes'], 10)
        self.assertEqual(metrics['overtime_minutes'], 30)

    def test_scheduled_mode_requires_assignment_or_resolved_shift(self):
        record = AttendanceRecord(employee=self.employee, attendance_date=date(2026, 8, 10), clock_in_mode=AttendanceRecord.ClockInMode.SCHEDULED)
        with self.assertRaises(ValidationError):
            record.full_clean()

        record.clock_shift = self.shift
        record.full_clean()


    def test_approved_cover_shift_clock_in_uses_resolved_shift_without_reconciliation_flag(self):
        CoverShift.objects.create(
            employee=self.employee,
            work_date=timezone.localdate(),
            shift_template=self.shift,
            requested_by=self.user,
            approved_by=self.user,
            approved_at=timezone.now(),
            status=CoverShift.Status.APPROVED,
        )

        response = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'photo': self.photo(),
        })

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.COVER)
        self.assertEqual(record.clock_shift, self.shift)
        self.assertIsNone(record.assignment_id)
        self.assertIsNotNone(record.cover_shift_id)
        self.assertEqual(record.remarks, '')




    def test_manual_attendance_retains_approved_cover_shift(self):
        cover = CoverShift.objects.create(
            employee=self.employee,
            work_date=timezone.localdate(),
            shift_template=self.shift,
            requested_by=self.user,
            approved_by=self.user,
            approved_at=timezone.now(),
            status=CoverShift.Status.APPROVED,
        )
        hr_user = get_user_model().objects.create_user(username='cover-hr', password='clock-password')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=hr_user,
            role=OrganizationMembership.Role.HR,
        )
        self.client.force_login(hr_user)

        response = self.client.post('/api/attendance/', data=json.dumps({
            'employee_id': str(self.employee.id),
            'attendance_date': timezone.localdate().isoformat(),
            'status': AttendanceRecord.Status.PRESENT,
            'remarks': 'Approved cover shift',
        }), content_type='application/json')

        self.assertEqual(response.status_code, 201, response.content)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertEqual(record.cover_shift_id, cover.id)
        self.assertEqual(record.clock_shift, self.shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.COVER)

    def test_timekeeping_import_retains_approved_cover_shift(self):
        cover = CoverShift.objects.create(
            employee=self.employee,
            work_date=timezone.localdate(),
            shift_template=self.shift,
            requested_by=self.user,
            approved_by=self.user,
            approved_at=timezone.now(),
            status=CoverShift.Status.APPROVED,
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(TIMEKEEPING_HEADERS)
        sheet.append((self.employee.employee_number, timezone.localdate(), None, None, 'PRESENT', 'Approved cover shift'))
        buffer = BytesIO()
        workbook.save(buffer)
        hr_user = get_user_model().objects.create_user(username='cover-import-hr', password='clock-password')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=hr_user,
            role=OrganizationMembership.Role.HR,
        )
        self.client.force_login(hr_user)

        upload = SimpleUploadedFile('timekeeping.xlsx', buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response = self.client.post('/api/attendance/import/', {'file': upload})

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertEqual(record.cover_shift_id, cover.id)
        self.assertEqual(record.clock_shift, self.shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.COVER)

    def test_recurring_schedule_clock_in_passes_attendance_model_validation(self):
        ScheduleRule.objects.create(
            employee=self.employee,
            shift_template=self.shift,
            effective_from=timezone.localdate(),
            weekdays=[timezone.localdate().weekday()],
        )

        response = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'photo': self.photo(),
        })

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertIsNone(record.assignment_id)
        self.assertEqual(record.clock_shift, self.shift)
        record.full_clean()

    def test_approved_working_schedule_exception_is_scheduled_clock_in(self):
        ScheduleException.objects.create(
            employee=self.employee,
            work_date=timezone.localdate(),
            shift_template=self.shift,
            reason='Approved temporary workday',
            status=ScheduleException.Status.APPROVED,
            approved_by=self.user,
            decided_by=self.user,
            decided_at=timezone.now(),
        )

        response = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'photo': self.photo(),
        })

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.employee, attendance_date=timezone.localdate())
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.SCHEDULED)
        self.assertEqual(record.clock_shift, self.shift)
        self.assertEqual(record.remarks, '')

    def test_clock_state_allows_punch_without_assignment(self):
        response = self.client.get('/clock/action/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['can_clock_in'])
        self.assertFalse(data['assignment_available'])
        self.assertIn('cover', data['clocking_note'].lower())
