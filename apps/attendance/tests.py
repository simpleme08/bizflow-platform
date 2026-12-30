from datetime import date, datetime, time, timedelta
from decimal import Decimal
import json
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from unittest.mock import patch
from django.utils import timezone

from PIL import Image

from apps.attendance.models import AttendanceRecord
from apps.attendance.services import AttendanceCalculator
from apps.attendance.views import _clock_controls_valid, _clock_location_values, _validate_clock_photo
from apps.employees.models import Employee, EmployeeAssignment
from apps.organization.models import Organization, OrganizationMembership
from apps.workforce.models import CoverShift, ScheduleRule, ShiftTemplate


class AttendanceCalculatorTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username='juan', password='clock-password')
        organization = Organization.objects.create(name='Acme Corporation', slug='acme')
        OrganizationMembership.objects.create(organization=organization, user=user, role=OrganizationMembership.Role.EMPLOYEE, is_active=True)
        employee = Employee.objects.create(employee_number='EMP-000001', user=user, organization=organization, first_name='Juan', last_name='Cruz')
        shift = ShiftTemplate.objects.create(name='Day Shift', start_time=time(8), end_time=time(17))
        self.assignment = EmployeeAssignment.objects.create(employee=employee, shift_template=shift, start_date=date(2026, 1, 1), is_primary=True)
        self.client.login(username='juan', password='clock-password')

    def photo(self, name='clock-proof.jpg'):
        image = Image.new('RGB', (20, 20), 'white')
        buffer = BytesIO()
        image.save(buffer, format='JPEG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')

    def record(self, time_in, time_out):
        return AttendanceRecord(employee=self.assignment.employee, assignment=self.assignment, attendance_date=date(2026, 8, 10), time_in=timezone.make_aware(datetime.combine(date(2026, 8, 10), time_in)), time_out=timezone.make_aware(datetime.combine(date(2026, 8, 10), time_out)))

    def test_exact_start_has_no_late_or_adjustment(self):
        self.assertEqual(AttendanceCalculator.calculate(self.record(time(8), time(17))), {'late_minutes': 0, 'undertime_minutes': 0, 'overtime_minutes': 0})

    def test_late_and_undertime_are_independent(self):
        metrics = AttendanceCalculator.calculate(self.record(time(8, 20), time(16, 30)))
        self.assertEqual(metrics['late_minutes'], 20)
        self.assertEqual(metrics['undertime_minutes'], 30)
        self.assertEqual(metrics['overtime_minutes'], 0)

    def test_late_and_overtime_are_independent(self):
        metrics = AttendanceCalculator.calculate(self.record(time(8, 20), time(18)))
        self.assertEqual(metrics['late_minutes'], 20)
        self.assertEqual(metrics['undertime_minutes'], 0)
        self.assertEqual(metrics['overtime_minutes'], 60)

    def saved_segment(self, segment_number, start, end=None):
        attendance_date = date(2026, 8, 10)
        return AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=attendance_date,
            segment_number=segment_number,
            time_in=timezone.make_aware(datetime.combine(attendance_date, start)),
            time_out=timezone.make_aware(datetime.combine(attendance_date, end)) if end else None,
        )

    def test_split_segments_assign_daily_lateness_and_overtime_once(self):
        first = self.saved_segment(1, time(8, 15), time(12))
        last = self.saved_segment(2, time(13), time(17, 30))

        AttendanceCalculator.update_record(last)

        first.refresh_from_db()
        last.refresh_from_db()
        self.assertEqual(first.late_minutes, 15)
        self.assertEqual(first.undertime_minutes, 0)
        self.assertEqual(first.overtime_minutes, 0)
        self.assertEqual(last.late_minutes, 0)
        self.assertEqual(last.undertime_minutes, 0)
        self.assertEqual(last.overtime_minutes, 30)

    def test_open_later_segment_suppresses_premature_undertime_on_earlier_segment(self):
        first = self.saved_segment(1, time(8, 15), time(12))
        later = self.saved_segment(2, time(13))

        AttendanceCalculator.update_record(later)

        first.refresh_from_db()
        self.assertEqual(first.late_minutes, 15)
        self.assertEqual(first.undertime_minutes, 0)
        self.assertEqual(first.overtime_minutes, 0)

        later.time_out = timezone.make_aware(datetime.combine(date(2026, 8, 10), time(17)))
        later.save(update_fields=('time_out', 'updated_at'))
        AttendanceCalculator.update_record(later)

        first.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(first.undertime_minutes, 0)
        self.assertEqual(later.undertime_minutes, 0)
        self.assertEqual(later.overtime_minutes, 0)

    def test_early_departure_is_assigned_only_to_last_daily_segment(self):
        first = self.saved_segment(1, time(8), time(12))
        last = self.saved_segment(2, time(13), time(16, 30))

        AttendanceCalculator.update_record(last)

        first.refresh_from_db()
        last.refresh_from_db()
        self.assertEqual(first.undertime_minutes, 0)
        self.assertEqual(last.undertime_minutes, 30)
        self.assertEqual(first.overtime_minutes, 0)
        self.assertEqual(last.overtime_minutes, 0)

    def test_invalid_time_order_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.record(time(9), time(8, 59)).full_clean()

    def test_wrong_local_time_in_date_is_rejected(self):
        record = self.record(time(8), time(17))
        record.time_in = timezone.make_aware(datetime.combine(date(2026, 8, 11), time(8)))
        with self.assertRaises(ValidationError):
            record.full_clean()

    def test_overnight_shift_uses_next_day_end(self):
        shift = ShiftTemplate.objects.create(name='Night Shift', start_time=time(22), end_time=time(7))
        assignment = EmployeeAssignment.objects.create(employee=self.assignment.employee, shift_template=shift, start_date=date(2026, 1, 1))
        record = AttendanceRecord(employee=assignment.employee, assignment=assignment, attendance_date=date(2026, 8, 10), time_in=timezone.make_aware(datetime(2026, 8, 10, 22)), time_out=timezone.make_aware(datetime(2026, 8, 11, 7, 30)))
        self.assertEqual(AttendanceCalculator.calculate(record)['overtime_minutes'], 30)

    def test_clock_login_requires_password_rotation_before_clocking(self):
        from apps.accounts.models import AccountSecurity

        AccountSecurity.objects.create(user=self.assignment.employee.user, force_password_change=True)

        client = Client()
        response = client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})

        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.json()['password_change_required'])
        self.assertEqual(response.json()['change_password_url'], '/password-change/')
        self.assertIn('_auth_user_id', client.session)

    def test_clock_script_does_not_contain_literal_newline_escape_between_functions(self):
        response = self.client.get('/clock/')

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, r'\nasync function action')

    def test_clock_page_requests_location_before_clock_action(self):
        response = self.client.get('/clock/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'navigator.geolocation.getCurrentPosition')
        self.assertContains(response, 'currentState&&currentState.geofence_enabled?await captureLocation():null')
        self.assertContains(response, 'geofence_enabled')
        self.assertContains(response, 'context.translate(outputWidth,0)')
        self.assertNotContains(response, 'context.translate(width,0)')

    def test_clock_login_form_uses_post_and_explicit_login_endpoint(self):
        response = self.client.get('/clock/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<form id="login-form" method="post" action="/clock/login/">')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_clock_logout_clears_employee_session_after_transaction(self):
        response = self.client.post('/clock/logout/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['logged_out'])
        self.assertNotIn('_auth_user_id', self.client.session)

        state_response = self.client.get('/clock/action/')
        self.assertEqual(state_response.status_code, 401)

    def test_clock_login_remembers_last_action_and_closes_record(self):
        login_response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.json()['last_action'], 'NOT_STARTED')
        self.assertEqual(self.client.session.get('active_organization_id'), str(self.assignment.employee.organization_id))
        clock_in_response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})
        self.assertEqual(clock_in_response.status_code, 200)
        self.assertEqual(clock_in_response.json()['last_action'], 'CLOCKED_IN')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/clock/action/').status_code, 401)
        login_again = self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        self.assertEqual(login_again.status_code, 200)
        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=timezone.localdate())
        self.assertIsNotNone(record.time_in)
        self.assertTrue(record.clock_in_photo)
        clock_out_response = self.client.post('/clock/action/', {'action': 'CLOCK_OUT', 'photo': self.photo('clock-out-proof.jpg')})
        self.assertEqual(clock_out_response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/clock/action/').status_code, 401)
        record.refresh_from_db()
        self.assertIsNotNone(record.time_out)
        self.assertTrue(record.clock_out_photo)
        self.assertGreaterEqual(record.hours_worked.total_seconds(), 0)
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.assignment.employee).count(), 1)

    def test_clock_login_shows_latest_transaction_even_when_it_was_on_a_previous_day(self):
        previous_day = timezone.localdate() - timedelta(days=1)
        record = AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=previous_day,
            time_in=timezone.make_aware(datetime.combine(previous_day, time(8))),
            time_out=timezone.make_aware(datetime.combine(previous_day, time(17))),
        )

        response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})

        self.assertEqual(response.status_code, 200)
        state = response.json()
        self.assertEqual(state['last_action'], 'CLOCKED_OUT')
        self.assertEqual(state['last_transaction_date'], previous_day.isoformat())
        self.assertEqual(datetime.fromisoformat(state['last_transaction_time_in']), record.time_in)
        self.assertEqual(datetime.fromisoformat(state['last_transaction_time_out']), record.time_out)
        self.assertTrue(state['can_clock_in'])

    def test_clock_page_requires_confirmation_before_returning_to_employee_login(self):
        response = self.client.get('/clock/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Transaction confirmed')
        self.assertContains(response, 'id="confirmation-photo"')
        self.assertContains(response, 'Photo captured and transaction saved')
        self.assertContains(response, 'photo-check')
        self.assertContains(response, 'Continue to next employee')
        self.assertContains(response, 'showConfirmation(data,value,capturedPhoto)')
        self.assertContains(response, 'Last transaction:')
        self.assertContains(response, 'id="clock-date"')
        self.assertContains(response, 'id="clock-auth-date"')
        self.assertContains(response, 'weekday:\'long\'')
        self.assertContains(response, "timeZone:'Asia/Manila'")

    def test_clock_in_does_not_store_location_when_geofencing_is_disabled(self):
        response = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'photo': self.photo(),
            'latitude': '14.599500',
            'longitude': '120.984200',
            'accuracy': '12.5',
        })

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=timezone.localdate())
        self.assertIsNone(record.clock_in_latitude)
        self.assertIsNone(record.clock_in_longitude)
        self.assertIsNone(record.clock_in_accuracy_meters)
        self.assertIsNone(record.clock_in_location_captured_at)

    def test_clock_in_stores_location_and_clock_out_only_checks_geofence(self):
        organization = self.assignment.employee.organization
        organization.clock_geofence_enabled = True
        organization.clock_geofence_latitude = Decimal('14.599500')
        organization.clock_geofence_longitude = Decimal('120.984200')
        organization.clock_geofence_radius_meters = 250
        organization.save()

        clock_in = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'photo': self.photo(),
            'latitude': '14.599500',
            'longitude': '120.984200',
            'accuracy': '12.5',
        })
        self.assertEqual(clock_in.status_code, 200, clock_in.content)
        self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        clock_out = self.client.post('/clock/action/', {
            'action': 'CLOCK_OUT',
            'photo': self.photo('clock-out-location.jpg'),
            'latitude': '14.599600',
            'longitude': '120.984300',
            'accuracy': '8.0',
        })
        self.assertEqual(clock_out.status_code, 200, clock_out.content)

        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=timezone.localdate())
        self.assertEqual(record.clock_in_latitude, Decimal('14.599500'))
        self.assertEqual(record.clock_in_longitude, Decimal('120.984200'))
        self.assertEqual(record.clock_in_accuracy_meters, Decimal('12.5'))
        self.assertIsNotNone(record.clock_in_location_captured_at)
        self.assertFalse(hasattr(record, 'clock_out_latitude'))

    def test_clock_in_after_clock_out_preserves_prior_segment(self):
        first_clock_in = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})
        self.assertEqual(first_clock_in.status_code, 200)
        self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        first_clock_out = self.client.post('/clock/action/', {'action': 'CLOCK_OUT', 'photo': self.photo('first-clock-out.jpg')})
        self.assertEqual(first_clock_out.status_code, 200)

        self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        second_clock_in = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo('second-clock-in.jpg')})
        self.assertEqual(second_clock_in.status_code, 200)

        records = AttendanceRecord.objects.filter(
            employee=self.assignment.employee,
            attendance_date=timezone.localdate(),
        ).order_by('segment_number')
        self.assertEqual(records.count(), 2)
        first, second = list(records)
        self.assertEqual(first.segment_number, 1)
        self.assertIsNotNone(first.time_out)
        self.assertEqual(second.segment_number, 2)
        self.assertIsNotNone(second.time_in)
        self.assertIsNone(second.time_out)

    def test_clock_in_new_segment_clears_premature_undertime_on_prior_segment(self):
        today = timezone.localdate()
        now = timezone.localtime(timezone.now())
        first = AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=today,
            segment_number=1,
            time_in=now - timedelta(hours=4),
            time_out=now - timedelta(minutes=5),
            status=AttendanceRecord.Status.PRESENT,
        )
        AttendanceCalculator.update_record(first)
        first.refresh_from_db()
        self.assertGreater(first.late_minutes + first.undertime_minutes + first.overtime_minutes, 0)

        response = self.client.post(
            '/clock/action/',
            {'action': 'CLOCK_IN', 'photo': self.photo('second-segment.jpg')},
        )

        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        self.assertEqual(first.undertime_minutes, 0)
        self.assertEqual(first.overtime_minutes, 0)

    def test_repeated_clock_in_while_segment_open_returns_conflict(self):
        first = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})
        self.assertEqual(first.status_code, 200)
        self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        second = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo('duplicate-clock-in.jpg')})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(
            AttendanceRecord.objects.filter(employee=self.assignment.employee, attendance_date=timezone.localdate()).count(),
            1,
        )

    def test_clock_action_uses_rotated_csrf_token_after_clock_login(self):
        client = Client(enforce_csrf_checks=True)
        client.get('/clock/')
        initial_csrf_token = client.cookies['csrftoken'].value

        login_response = client.post(
            '/clock/login/',
            {'username': 'juan', 'password': 'clock-password'},
            HTTP_X_CSRFTOKEN=initial_csrf_token,
        )
        self.assertEqual(login_response.status_code, 200)
        rotated_csrf_token = client.cookies['csrftoken'].value
        self.assertNotEqual(rotated_csrf_token, initial_csrf_token)

        clock_in_response = client.post(
            '/clock/action/',
            {'action': 'CLOCK_IN', 'photo': self.photo()},
            HTTP_X_CSRFTOKEN=rotated_csrf_token,
        )
        self.assertEqual(clock_in_response.status_code, 200)
        self.assertEqual(clock_in_response.json()['last_action'], 'CLOCKED_IN')

    @patch('django.db.models.query.QuerySet.create', side_effect=OSError('storage unavailable'))
    def test_clock_in_returns_service_unavailable_when_persistence_fails(self, _save):
        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})

        self.assertEqual(response.status_code, 503)
        self.assertIn('could not be saved', response.json()['detail'].lower())
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.assignment.employee, attendance_date=timezone.localdate()).exists())

    def test_clock_out_returns_service_unavailable_when_persistence_fails(self):
        today = timezone.localdate()
        record = AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=today,
            time_in=timezone.now(),
            status=AttendanceRecord.Status.PRESENT,
        )
        with patch.object(AttendanceRecord, 'save', side_effect=OSError('storage unavailable')):
            response = self.client.post('/clock/action/', {'action': 'CLOCK_OUT', 'photo': self.photo('clock-out-proof.jpg')})

        self.assertEqual(response.status_code, 503)
        self.assertIn('could not be saved', response.json()['detail'].lower())
        record.refresh_from_db()
        self.assertIsNone(record.time_out)

    @patch('apps.attendance.views.record_audit', side_effect=RuntimeError('audit store unavailable'))
    def test_clock_in_rolls_back_when_audit_write_fails(self, _audit):
        client = Client(raise_request_exception=False)
        client.force_login(self.assignment.employee.user)

        response = client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})

        self.assertEqual(response.status_code, 503)
        self.assertFalse(AttendanceRecord.objects.filter(
            employee=self.assignment.employee,
            attendance_date=timezone.localdate(),
        ).exists())

    @patch('apps.attendance.views.record_audit', side_effect=RuntimeError('audit store unavailable'))
    def test_clock_out_rolls_back_when_audit_write_fails(self, _audit):
        today = timezone.localdate()
        record = AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=today,
            time_in=timezone.now(),
            status=AttendanceRecord.Status.PRESENT,
        )
        client = Client(raise_request_exception=False)
        client.force_login(self.assignment.employee.user)

        response = client.post('/clock/action/', {'action': 'CLOCK_OUT', 'photo': self.photo('clock-out-proof.jpg')})

        self.assertEqual(response.status_code, 503)
        record.refresh_from_db()
        self.assertIsNone(record.time_out)
        self.assertFalse(record.clock_out_photo)

    def test_clocking_requires_photo(self):
        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('camera photo is required', response.json()['detail'].lower())

    def test_stale_open_record_does_not_disable_todays_clock_in(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=yesterday,
            time_in=timezone.make_aware(datetime.combine(yesterday, time(8))),
            status=AttendanceRecord.Status.PRESENT,
        )
        response = self.client.get('/clock/action/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['can_clock_in'])
        self.assertFalse(response.json()['can_clock_out'])
        clock_in_response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})
        self.assertEqual(clock_in_response.status_code, 200)
        self.assertEqual(clock_in_response.json()['last_action'], 'CLOCKED_IN')

    def test_clock_in_requires_employee_assignment(self):
        self.assignment.end_date = timezone.localdate() - timedelta(days=1)
        self.assignment.save(update_fields=['end_date', 'updated_at'])
        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})
        self.assertEqual(response.status_code, 400)

    def test_employee_cannot_write_management_attendance_api(self):
        response = self.client.post('/api/attendance/', data={}, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_sme_can_view_attendance_but_cannot_edit_attendance_records(self):
        membership = self.assignment.employee.organization.organization_memberships.get(user=self.assignment.employee.user)
        membership.role = OrganizationMembership.Role.SME
        membership.save(update_fields=('role', 'updated_at'))

        view_response = self.client.get('/api/attendance/logs/')
        edit_response = self.client.post('/api/attendance/', data={}, content_type='application/json')

        self.assertEqual(view_response.status_code, 200)
        self.assertEqual(edit_response.status_code, 403)

    def test_suspended_employee_cannot_clock_in(self):
        employee = self.assignment.employee
        employee.status = Employee.Status.SUSPENDED
        employee.is_active = False
        employee.save(update_fields=('status', 'is_active', 'updated_at'))
        response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})
        self.assertEqual(response.status_code, 403)


    @override_settings(ENVIRONMENT='production')
    def test_clock_login_throttles_repeated_invalid_attempts(self):
        with patch('apps.attendance.views.cache.get', return_value=5):
            response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'wrong-password'})

        self.assertEqual(response.status_code, 429)

    @override_settings(ENVIRONMENT='production')
    def test_clock_login_fails_closed_when_throttle_cache_is_unavailable(self):
        with patch('apps.attendance.views.cache.get', side_effect=RuntimeError('redis unavailable')):
            response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'clock-password'})

        self.assertEqual(response.status_code, 503)

    @override_settings(ENVIRONMENT='production')
    def test_clock_login_fails_closed_if_failed_attempt_cannot_be_recorded(self):
        with patch('apps.attendance.views.cache.get', return_value=0), \
             patch('apps.attendance.views.cache.incr', side_effect=RuntimeError('redis unavailable')):
            response = self.client.post('/clock/login/', {'username': 'juan', 'password': 'wrong-password'})

        self.assertEqual(response.status_code, 503)


    def test_clock_in_uses_effective_recurring_schedule_over_legacy_assignment(self):
        today = timezone.localdate()
        rule_shift = ShiftTemplate.objects.create(name='Recurring Rule Shift', start_time=time(9), end_time=time(18))
        ScheduleRule.objects.create(
            employee=self.assignment.employee,
            shift_template=rule_shift,
            effective_from=today - timedelta(days=7),
            weekdays=[today.weekday()],
            rest_days=[],
        )

        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=today)
        self.assertIsNone(record.assignment)
        self.assertEqual(record.clock_shift, rule_shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.SCHEDULED)
        self.assertEqual(record.remarks, '')

    def test_clock_in_attaches_approved_cover_shift(self):
        today = timezone.localdate()
        cover_template = ShiftTemplate.objects.create(name='Approved Cover Shift', start_time=time(10), end_time=time(19))
        cover = CoverShift.objects.create(
            employee=self.assignment.employee,
            work_date=today,
            shift_template=cover_template,
            requested_by=self.assignment.employee.user,
            approved_by=self.assignment.employee.user,
            approved_at=timezone.now(),
            status=CoverShift.Status.APPROVED,
        )

        response = self.client.post('/clock/action/', {'action': 'CLOCK_IN', 'photo': self.photo()})

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=today)
        self.assertEqual(record.cover_shift, cover)
        self.assertIsNone(record.assignment)
        self.assertEqual(record.clock_shift, cover_template)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.COVER)
        self.assertEqual(record.remarks, '')

    def test_effective_rule_rest_day_does_not_fall_back_to_legacy_assignment(self):
        today = timezone.localdate()
        ScheduleRule.objects.create(
            employee=self.assignment.employee,
            shift_template=self.assignment.shift_template,
            effective_from=today - timedelta(days=7),
            weekdays=[(today.weekday() + 1) % 7],
            rest_days=[],
        )

        response = self.client.post('/clock/action/', {
            'action': 'CLOCK_IN',
            'clock_in_mode': AttendanceRecord.ClockInMode.UNSCHEDULED,
            'photo': self.photo(),
        })

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(employee=self.assignment.employee, attendance_date=today)
        self.assertIsNone(record.assignment)
        self.assertIsNone(record.clock_shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.UNSCHEDULED)
        self.assertIn('schedule reconciliation', record.remarks.lower())



class DashboardViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='manager', password='test-password')
        organization = Organization.objects.create(name='Acme Corporation', slug='acme')
        OrganizationMembership.objects.create(organization=organization, user=self.user, role=OrganizationMembership.Role.MANAGER)
        employee_user = get_user_model().objects.create_user(username='juan')
        employee = Employee.objects.create(employee_number='EMP-000001', user=employee_user, organization=organization, first_name='Juan', last_name='Cruz')
        shift = ShiftTemplate.objects.create(name='Day Shift', start_time=time(8), end_time=time(17))
        self.assignment = EmployeeAssignment.objects.create(employee=employee, shift_template=shift, start_date=date(2026, 1, 1), is_primary=True)

    def photo(self, name='attendance-proof.jpg'):
        image = Image.new('RGB', (20, 20), 'white')
        buffer = BytesIO()
        image.save(buffer, format='JPEG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')

    def test_dashboard_requires_login(self):
        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {'detail': 'Authentication credentials were not provided.'})

    def test_login_redirects_to_browser_dashboard(self):
        response = self.client.post('/login/', {'username': 'manager', 'password': 'test-password'})
        self.assertRedirects(response, '/workspace/')

    def test_dashboard_returns_today_summary(self):
        today = timezone.localdate()
        AttendanceRecord.objects.create(employee=self.assignment.employee, assignment=self.assignment, attendance_date=today, status=AttendanceRecord.Status.PRESENT, late_minutes=12)
        AttendanceRecord.objects.create(employee=self.assignment.employee, assignment=self.assignment, attendance_date=today, segment_number=2, status=AttendanceRecord.Status.PRESENT, overtime_minutes=30)
        self.client.login(username='manager', password='test-password')
        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['role'], 'MANAGER')
        self.assertFalse(data['is_maintenance_user'])
        self.assertEqual([section['key'] for section in data['sections']], ['employee_directory', 'attendance', 'scheduling', 'leave'])
        self.assertEqual({key: value for key, value in data.items() if key not in ('role', 'role_label', 'is_maintenance_user', 'sections')}, {'date': today.isoformat(), 'active_employee_count': 1, 'today_attendance_count': 1, 'today_present_count': 1, 'today_absent_count': 0, 'records': [{'employee_number': 'EMP-000001', 'employee_name': 'Juan Cruz', 'status': 'PRESENT', 'late_minutes': 12, 'undertime_minutes': 0, 'overtime_minutes': 30}]})

    def test_management_roles_see_modules_they_manage(self):
        membership = self.user.organization_memberships.get()
        membership.role = OrganizationMembership.Role.ADMIN
        membership.save(update_fields=['role'])
        self.client.login(username='manager', password='test-password')

        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code, 200)
        keys = {section['key'] for section in response.json()['sections']}
        self.assertIn('employee_directory', keys)
        self.assertIn('attendance', keys)
        self.assertIn('scheduling', keys)
        self.assertIn('onboarding', keys)

    def test_dashboard_excludes_other_organizations(self):
        other_user = get_user_model().objects.create_user(username='other')
        other_organization = Organization.objects.create(name='Other Corporation', slug='other')
        other_employee = Employee.objects.create(employee_number='EMP-000002', user=other_user, organization=other_organization, first_name='Other', last_name='Employee')
        other_shift = ShiftTemplate.objects.create(name='Other Shift', start_time=time(8), end_time=time(17))
        other_assignment = EmployeeAssignment.objects.create(employee=other_employee, shift_template=other_shift, start_date=date(2026, 1, 1))
        AttendanceRecord.objects.create(employee=other_employee, assignment=other_assignment, attendance_date=timezone.localdate())
        self.client.login(username='manager', password='test-password')
        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.json()['active_employee_count'], 1)
        self.assertEqual(response.json()['today_attendance_count'], 0)

    def test_super_user_dashboard_has_maintenance_access(self):
        OrganizationMembership.objects.filter(organization=Organization.objects.get(slug='acme'), user=self.user).update(role=OrganizationMembership.Role.SUPER_USER)
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        self.client.login(username='manager', password='test-password')
        response = self.client.get('/api/dashboard/')
        self.assertTrue(response.json()['is_maintenance_user'])

    def test_employee_dashboard_exposes_self_service_only(self):
        self.user.organization_memberships.update(role=OrganizationMembership.Role.EMPLOYEE)
        self.client.login(username='manager', password='test-password')
        response = self.client.get('/api/dashboard/')
        self.assertEqual([section['key'] for section in response.json()['sections']], ['ess'])

    def test_record_attendance_calculates_metrics(self):
        self.client.login(username='manager', password='test-password')
        response = self.client.post('/api/attendance/', data={'employee_id': str(self.assignment.employee_id), 'attendance_date': '2026-08-10', 'time_in': '2026-08-10T08:20:00+08:00', 'time_out': '2026-08-10T18:00:00+08:00'}, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['late_minutes'], 20)
        self.assertEqual(response.json()['overtime_minutes'], 60)

    def test_record_attendance_updates_only_requested_segment(self):
        employee = self.assignment.employee
        first = AttendanceRecord.objects.create(
            employee=employee, assignment=self.assignment, attendance_date=date(2026, 8, 10),
            segment_number=1, time_in=timezone.make_aware(datetime(2026, 8, 10, 8)),
            time_out=timezone.make_aware(datetime(2026, 8, 10, 12)), status=AttendanceRecord.Status.PRESENT,
        )
        second = AttendanceRecord.objects.create(
            employee=employee, assignment=self.assignment, attendance_date=date(2026, 8, 10),
            segment_number=2, time_in=timezone.make_aware(datetime(2026, 8, 10, 13)),
            time_out=timezone.make_aware(datetime(2026, 8, 10, 17)), status=AttendanceRecord.Status.PRESENT,
        )
        self.client.login(username='manager', password='test-password')
        response = self.client.post('/api/attendance/', data={
            'employee_id': str(employee.id), 'attendance_date': '2026-08-10',
            'segment_number': 1, 'time_in': '2026-08-10T08:15:00+08:00',
            'time_out': '2026-08-10T12:00:00+08:00',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.time_in, timezone.make_aware(datetime(2026, 8, 10, 8, 15)))
        self.assertEqual(second.time_in, timezone.make_aware(datetime(2026, 8, 10, 13)))

    def test_record_attendance_rejects_invalid_segment_number(self):
        self.client.login(username='manager', password='test-password')
        response = self.client.post('/api/attendance/', data={
            'employee_id': str(self.assignment.employee_id), 'attendance_date': '2026-08-10',
            'segment_number': 0,
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('segment_number', response.json()['detail'])

    def test_record_attendance_rejects_non_integer_segment_number(self):
        self.client.login(username='manager', password='test-password')
        for invalid_value in (1.5, True, '1.5'):
            with self.subTest(segment_number=invalid_value):
                response = self.client.post('/api/attendance/', data={
                    'employee_id': str(self.assignment.employee_id),
                    'attendance_date': '2026-08-10',
                    'segment_number': invalid_value,
                }, content_type='application/json')
                self.assertEqual(response.status_code, 400)
                self.assertIn('segment_number', response.json()['detail'])
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.assignment.employee, attendance_date=date(2026, 8, 10)).exists())

    def test_timekeeping_import_updates_segment_one_without_overwriting_segment_two(self):
        from openpyxl import Workbook

        employee = self.assignment.employee
        first = AttendanceRecord.objects.create(
            employee=employee, assignment=self.assignment, attendance_date=date(2026, 8, 10),
            segment_number=1, time_in=timezone.make_aware(datetime(2026, 8, 10, 8)),
            time_out=timezone.make_aware(datetime(2026, 8, 10, 12)), status=AttendanceRecord.Status.PRESENT,
        )
        second = AttendanceRecord.objects.create(
            employee=employee, assignment=self.assignment, attendance_date=date(2026, 8, 10),
            segment_number=2, time_in=timezone.make_aware(datetime(2026, 8, 10, 13)),
            time_out=timezone.make_aware(datetime(2026, 8, 10, 17)), status=AttendanceRecord.Status.PRESENT,
        )
        membership = self.user.organization_memberships.get()
        membership.role = OrganizationMembership.Role.HR
        membership.save(update_fields=['role'])
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['Employee Number', 'Attendance Date', 'Time In', 'Time Out', 'Status', 'Remarks'])
        sheet.append([employee.employee_number, date(2026, 8, 10), time(8, 30), time(12), 'PRESENT', 'Imported correction'])
        buffer = BytesIO()
        workbook.save(buffer)
        upload = SimpleUploadedFile(
            'attendance.xlsx', buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.client.login(username='manager', password='test-password')
        response = self.client.post('/api/attendance/import/', {'file': upload})
        self.assertEqual(response.status_code, 200, response.content)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.time_in, timezone.make_aware(datetime(2026, 8, 10, 8, 30)))
        self.assertEqual(second.time_in, timezone.make_aware(datetime(2026, 8, 10, 13)))

    def test_record_attendance_rejects_invalid_status_without_saving(self):
        self.client.login(username='manager', password='test-password')
        response = self.client.post('/api/attendance/', data={'employee_id': str(self.assignment.employee_id), 'attendance_date': '2026-08-10', 'status': 'PAYROLL_APPROVED'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['detail'], 'Invalid attendance status.')
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.assignment.employee, attendance_date=date(2026, 8, 10)).exists())


    def test_attendance_proof_is_limited_to_roles_with_sensitive_record_need(self):
        today = timezone.localdate()
        record = AttendanceRecord.objects.create(
            employee=self.assignment.employee,
            assignment=self.assignment,
            attendance_date=today,
            time_in=timezone.now(),
            status=AttendanceRecord.Status.PRESENT,
        )
        record.clock_in_photo.save('attendance-proof.jpg', self.photo(), save=True)

        allowed_roles = (
            OrganizationMembership.Role.OWNER,
            OrganizationMembership.Role.SUPER_USER,
            OrganizationMembership.Role.CEO,
            OrganizationMembership.Role.HR,
        )
        denied_roles = (
            OrganizationMembership.Role.SME,
            OrganizationMembership.Role.ADMIN,
            OrganizationMembership.Role.TEAM_LEADER,
            OrganizationMembership.Role.MANAGER,
        )

        for role in allowed_roles + denied_roles:
            with self.subTest(role=role):
                user = get_user_model().objects.create_user(username=f'viewer-{role.lower()}', password='test-password')
                OrganizationMembership.objects.create(
                    organization=self.assignment.employee.organization,
                    user=user,
                    role=role,
                )
                client = self.client_class()
                self.assertTrue(client.login(username=user.username, password='test-password'))
                response = client.get('/api/attendance/logs/')
                self.assertEqual(response.status_code, 200)
                rows = response.json()['records']
                row = next(item for item in rows if item['id'] == str(record.id))
                self.assertTrue(row['clock_in_photo_url'])
                photo_response = client.get(row['clock_in_photo_url'])
                expected_status = 200 if role in allowed_roles else 403
                self.assertEqual(photo_response.status_code, expected_status)
                if expected_status == 200:
                    self.assertEqual(photo_response['Cache-Control'], 'private, no-store')

        employee_user = self.assignment.employee.user
        employee_user.set_password('employee-proof-password')
        employee_user.save(update_fields=('password',))
        OrganizationMembership.objects.get_or_create(
            organization=self.assignment.employee.organization,
            user=employee_user,
            defaults={'role': OrganizationMembership.Role.EMPLOYEE},
        )
        owner_client = self.client_class()
        self.assertTrue(owner_client.login(
            username=employee_user.username,
            password='employee-proof-password',
        ))
        owner_response = owner_client.get(f'/api/attendance/{record.id}/proof/clock_in/')
        self.assertEqual(owner_response.status_code, 200)


class ClockPhotoUploadValidationTests(TestCase):
    def make_png(self, name='clock.png', content_type='image/png'):
        buffer = BytesIO()
        Image.new('RGB', (12, 12), color='white').save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)

    def test_valid_png_clock_photo_is_accepted(self):
        uploaded = self.make_png()
        self.assertIs(_validate_clock_photo(uploaded), uploaded)

    def test_image_extension_must_match_actual_image_format(self):
        uploaded = self.make_png(name='clock.svg', content_type='image/svg+xml')
        with self.assertRaisesMessage(ValueError, 'JPEG, PNG, or WebP'):
            _validate_clock_photo(uploaded)

    def test_image_mime_type_alone_does_not_allow_non_image_content(self):
        uploaded = SimpleUploadedFile('clock.png', b'<script>alert(1)</script>', content_type='image/png')
        with self.assertRaisesMessage(ValueError, 'not a valid image'):
            _validate_clock_photo(uploaded)


class ManualAttendanceWriteAtomicityTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.hr = User.objects.create_user(username='manual-attendance-hr', password='clock-password')
        self.organization = Organization.objects.create(
            name='Manual Attendance Org',
            slug='manual-attendance-org',
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.hr,
            role=OrganizationMembership.Role.HR,
            is_active=True,
        )
        employee_user = User.objects.create_user(username='manual-attendance-employee')
        self.employee = Employee.objects.create(
            employee_number='MAN-001',
            user=employee_user,
            organization=self.organization,
            first_name='Manual',
            last_name='Employee',
        )
        shift = ShiftTemplate.objects.create(
            name='Manual Day Shift',
            start_time=time(8),
            end_time=time(17),
        )
        self.assignment = EmployeeAssignment.objects.create(
            employee=self.employee,
            shift_template=shift,
            start_date=date(2026, 1, 1),
            is_primary=True,
        )
        self.client.force_login(self.hr)
        self.attendance_date = timezone.localdate()

    def payload(self, start=time(8), end=time(17)):
        return {
            'employee_id': str(self.employee.id),
            'attendance_date': self.attendance_date.isoformat(),
            'segment_number': 1,
            'time_in': timezone.make_aware(datetime.combine(self.attendance_date, start)).isoformat(),
            'time_out': timezone.make_aware(datetime.combine(self.attendance_date, end)).isoformat(),
            'status': AttendanceRecord.Status.PRESENT,
            'remarks': 'HR correction',
        }

    def test_manual_attendance_uses_effective_recurring_schedule(self):
        rule_shift = ShiftTemplate.objects.create(
            name='Manual Recurring Shift',
            start_time=time(9),
            end_time=time(18),
        )
        ScheduleRule.objects.create(
            employee=self.employee,
            shift_template=rule_shift,
            effective_from=self.attendance_date - timedelta(days=7),
            weekdays=[self.attendance_date.weekday()],
            rest_days=[],
        )

        response = self.client.post(
            '/api/attendance/',
            data=json.dumps(self.payload()),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201, response.content)
        record = AttendanceRecord.objects.get(
            employee=self.employee,
            attendance_date=self.attendance_date,
            segment_number=1,
        )
        self.assertIsNone(record.assignment)
        self.assertEqual(record.clock_shift, rule_shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.SCHEDULED)

    def test_timekeeping_import_uses_effective_recurring_schedule(self):
        from openpyxl import Workbook

        rule_shift = ShiftTemplate.objects.create(
            name='Imported Recurring Shift',
            start_time=time(9),
            end_time=time(18),
        )
        ScheduleRule.objects.create(
            employee=self.employee,
            shift_template=rule_shift,
            effective_from=self.attendance_date - timedelta(days=7),
            weekdays=[self.attendance_date.weekday()],
            rest_days=[],
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(['Employee Number', 'Attendance Date', 'Time In', 'Time Out', 'Status', 'Remarks'])
        sheet.append([
            self.employee.employee_number,
            self.attendance_date,
            time(9),
            time(18),
            'PRESENT',
            'Recurring schedule import',
        ])
        buffer = BytesIO()
        workbook.save(buffer)
        upload = SimpleUploadedFile(
            'attendance-recurring.xlsx',
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        response = self.client.post('/api/attendance/import/', {'file': upload})

        self.assertEqual(response.status_code, 200, response.content)
        record = AttendanceRecord.objects.get(
            employee=self.employee,
            attendance_date=self.attendance_date,
            segment_number=1,
        )
        self.assertIsNone(record.assignment)
        self.assertEqual(record.clock_shift, rule_shift)
        self.assertEqual(record.clock_in_mode, AttendanceRecord.ClockInMode.SCHEDULED)

    def test_manual_attendance_rejects_malformed_employee_id(self):
        payload = self.payload()
        payload['employee_id'] = 'not-a-uuid'

        response = self.client.post(
            '/api/attendance/',
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_manual_attendance_rejects_non_text_status_without_server_error(self):
        payload = self.payload()
        payload['status'] = []

        response = self.client.post(
            '/api/attendance/',
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(AttendanceRecord.objects.filter(
            employee=self.employee,
            attendance_date=self.attendance_date,
            segment_number=1,
        ).exists())

    @patch('apps.attendance.views.record_audit', side_effect=RuntimeError('audit store unavailable'))
    def test_manual_attendance_creation_rolls_back_when_audit_fails(self, _audit):
        client = Client(raise_request_exception=False)
        client.force_login(self.hr)

        response = client.post(
            '/api/attendance/',
            data=json.dumps(self.payload()),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(AttendanceRecord.objects.filter(
            employee=self.employee,
            attendance_date=self.attendance_date,
            segment_number=1,
        ).exists())

    @patch('apps.attendance.views.record_audit', side_effect=IntegrityError('audit store unavailable'))
    def test_audit_integrity_failure_is_not_misreported_as_attendance_conflict(self, _audit):
        client = Client(raise_request_exception=False)
        client.force_login(self.hr)

        response = client.post(
            '/api/attendance/',
            data=json.dumps(self.payload()),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 500)
        self.assertFalse(AttendanceRecord.objects.filter(
            employee=self.employee,
            attendance_date=self.attendance_date,
            segment_number=1,
        ).exists())

    @patch('apps.attendance.views.record_audit', side_effect=RuntimeError('audit store unavailable'))
    def test_manual_attendance_update_rolls_back_when_audit_fails(self, _audit):
        original_in = timezone.make_aware(datetime.combine(self.attendance_date, time(8)))
        original_out = timezone.make_aware(datetime.combine(self.attendance_date, time(17)))
        record = AttendanceRecord.objects.create(
            employee=self.employee,
            assignment=self.assignment,
            attendance_date=self.attendance_date,
            time_in=original_in,
            time_out=original_out,
            status=AttendanceRecord.Status.PRESENT,
        )
        client = Client(raise_request_exception=False)
        client.force_login(self.hr)

        response = client.post(
            '/api/attendance/',
            data=json.dumps(self.payload(start=time(9), end=time(18))),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 500)
        record.refresh_from_db()
        self.assertEqual(record.time_in, original_in)
        self.assertEqual(record.time_out, original_out)



class ClockGeofenceValidationTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(
            name='Geofence Test Org',
            slug='geofence-test-org',
            clock_geofence_enabled=True,
            clock_geofence_latitude=Decimal('14.599500'),
            clock_geofence_longitude=Decimal('120.984200'),
            clock_geofence_radius_meters=250,
        )
        from django.test import RequestFactory
        self.request_factory = RequestFactory()

    def validate(self, latitude, longitude, accuracy='10'):
        request = self.request_factory.post('/clock/action/', {
            'latitude': str(latitude),
            'longitude': str(longitude),
            'accuracy': str(accuracy),
        })
        return _clock_controls_valid(request, self.organization)

    def test_valid_coordinates_inside_geofence_are_accepted(self):
        valid, error = self.validate('14.599500', '120.984200')
        self.assertTrue(valid)
        self.assertEqual(error, '')

    def test_latitude_and_longitude_outside_geographic_ranges_are_rejected(self):
        for latitude, longitude in (
            ('90.000001', '120.984200'),
            ('-90.000001', '120.984200'),
            ('14.599500', '180.000001'),
            ('14.599500', '-180.000001'),
        ):
            with self.subTest(latitude=latitude, longitude=longitude):
                valid, error = self.validate(latitude, longitude)
                self.assertFalse(valid)
                self.assertIn('valid latitude and longitude coordinates', error.lower())

    def test_non_finite_coordinates_are_rejected_without_server_error(self):
        for latitude, longitude in (
            ('nan', '120.984200'),
            ('inf', '120.984200'),
            ('14.599500', '-inf'),
        ):
            with self.subTest(latitude=latitude, longitude=longitude):
                valid, error = self.validate(latitude, longitude)
                self.assertFalse(valid)
                self.assertIn('valid latitude and longitude coordinates', error.lower())

    def test_valid_antipodal_coordinates_are_rejected_as_outside_not_as_a_server_error(self):
        valid, error = self.validate('-14.599500', '-59.015800')
        self.assertFalse(valid)
        self.assertIn('outside', error.lower())

    def test_negative_or_non_finite_accuracy_is_rejected(self):
        for accuracy in ('-1', 'nan', 'inf'):
            with self.subTest(accuracy=accuracy):
                valid, error = self.validate('14.599500', '120.984200', accuracy=accuracy)
                self.assertFalse(valid)
                self.assertIn('valid latitude', error.lower())

    def test_optional_location_values_are_parsed_and_timestamped_by_clock_action(self):
        request = self.request_factory.post('/clock/action/', {
            'latitude': '14.599500',
            'longitude': '120.984200',
            'accuracy': '12.5',
        })
        values, error = _clock_location_values(request)
        self.assertEqual(error, '')
        self.assertEqual(values['latitude'], Decimal('14.599500'))
        self.assertEqual(values['longitude'], Decimal('120.984200'))
        self.assertEqual(values['accuracy_meters'], Decimal('12.50'))

    def test_partial_location_values_are_rejected(self):
        request = self.request_factory.post('/clock/action/', {'latitude': '14.599500'})
        values, error = _clock_location_values(request)
        self.assertIsNone(values)
        self.assertIn('complete gps location', error.lower())

    def test_invalid_configured_geofence_fails_closed(self):
        self.organization.clock_geofence_latitude = Decimal('91.000000')
        self.organization.save(update_fields=('clock_geofence_latitude',))
        valid, error = self.validate('14.599500', '120.984200')
        self.assertFalse(valid)
        self.assertIn('configured geofence', error.lower())



class AttendanceLocationVisibilityTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name='GPS Visibility Org', slug='gps-visibility-org')
        self.employee_user = get_user_model().objects.create_user(username='gps-visibility-employee')
        self.employee = Employee.objects.create(
            employee_number='GPS-VIS-001',
            user=self.employee_user,
            organization=self.organization,
            first_name='GPS',
            last_name='Employee',
        )
        self.record = AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=timezone.localdate(),
            time_in=timezone.now(),
            clock_in_latitude=Decimal('14.599500'),
            clock_in_longitude=Decimal('120.984200'),
            clock_in_accuracy_meters=Decimal('12.50'),
            clock_in_location_captured_at=timezone.now(),
            status=AttendanceRecord.Status.PRESENT,
        )

    def logs_for_role(self, role, username):
        user = get_user_model().objects.create_user(username=username)
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=user,
            role=role,
            is_active=True,
        )
        client = Client()
        client.force_login(user)
        response = client.get('/api/attendance/logs/')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['records'][0]

    def admin_request(self, role, username):
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory

        user = get_user_model().objects.create_user(username=username, is_staff=True)
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=user,
            role=role,
            is_active=True,
        )
        request = RequestFactory().get('/admin/attendance/attendancerecord/')
        request.user = user
        SessionMiddleware(lambda request: None).process_request(request)
        request.session['active_organization_id'] = str(self.organization.pk)
        return request

    def test_attendance_admin_scopes_records_to_selected_organization(self):
        from django.contrib import admin
        from apps.attendance.admin import AttendanceRecordAdmin

        other_org = Organization.objects.create(name='Other GPS Org', slug='other-gps-org')
        other_user = get_user_model().objects.create_user(username='other-gps-employee')
        other_employee = Employee.objects.create(
            employee_number='GPS-OTHER-001',
            user=other_user,
            organization=other_org,
            first_name='Other',
            last_name='Employee',
        )
        other_record = AttendanceRecord.objects.create(
            employee=other_employee,
            attendance_date=timezone.localdate(),
            time_in=timezone.now(),
            clock_in_latitude=Decimal('14.600000'),
            clock_in_longitude=Decimal('120.985000'),
        )
        request = self.admin_request(OrganizationMembership.Role.HR, 'gps-admin-hr')
        model_admin = AttendanceRecordAdmin(AttendanceRecord, admin.site)

        queryset = model_admin.get_queryset(request)

        self.assertIn(self.record, queryset)
        self.assertNotIn(other_record, queryset)

    def test_attendance_admin_hides_gps_fields_from_sme_but_shows_them_to_hr(self):
        from django.contrib import admin
        from apps.attendance.admin import AttendanceRecordAdmin

        model_admin = AttendanceRecordAdmin(AttendanceRecord, admin.site)
        gps_fields = {
            'clock_in_latitude',
            'clock_in_longitude',
            'clock_in_accuracy_meters',
            'clock_in_location_captured_at',
        }
        sme_request = self.admin_request(OrganizationMembership.Role.SME, 'gps-admin-sme')
        hr_request = self.admin_request(OrganizationMembership.Role.HR, 'gps-admin-hr-fields')

        self.assertTrue(gps_fields.isdisjoint(model_admin.get_list_display(sme_request)))
        self.assertTrue(gps_fields.isdisjoint(model_admin.get_fields(sme_request)))
        self.assertTrue((gps_fields - {'clock_in_location_captured_at'}).issubset(set(model_admin.get_list_display(hr_request))))
        self.assertTrue(gps_fields.issubset(set(model_admin.get_fields(hr_request))))

    def test_hr_can_view_clock_in_location_within_organization(self):
        row = self.logs_for_role(OrganizationMembership.Role.HR, 'gps-visibility-hr')
        self.assertEqual(row['clock_in_latitude'], '14.599500')
        self.assertEqual(row['clock_in_longitude'], '120.984200')
        self.assertEqual(row['clock_in_accuracy_meters'], '12.50')
        self.assertIsNotNone(row['clock_in_location_captured_at'])

    def test_organization_admin_can_view_clock_in_location(self):
        row = self.logs_for_role(OrganizationMembership.Role.ADMIN, 'gps-visibility-admin')
        self.assertEqual(row['clock_in_latitude'], '14.599500')
        self.assertEqual(row['clock_in_longitude'], '120.984200')

    def test_sme_can_view_attendance_but_not_employee_location(self):
        row = self.logs_for_role(OrganizationMembership.Role.SME, 'gps-visibility-sme')
        self.assertEqual(row['employee_number'], 'GPS-VIS-001')
        self.assertNotIn('clock_in_latitude', row)
        self.assertNotIn('clock_in_longitude', row)
        self.assertNotIn('clock_in_accuracy_meters', row)
        self.assertNotIn('clock_in_location_captured_at', row)



class AttendanceLocationRetentionCommandTests(TestCase):
    def setUp(self):
        organization = Organization.objects.create(name='Retention Org', slug='retention-org')
        user = get_user_model().objects.create_user(username='retention-employee')
        self.employee = Employee.objects.create(
            employee_number='RET-001',
            user=user,
            organization=organization,
            first_name='Retention',
            last_name='Employee',
        )

    def record_with_location(self, username, captured_at):
        return AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=timezone.localtime(captured_at).date() if captured_at else timezone.localdate(),
            time_in=timezone.now() - timedelta(hours=8),
            time_out=timezone.now(),
            clock_in_latitude=Decimal('14.599500'),
            clock_in_longitude=Decimal('120.984200'),
            clock_in_accuracy_meters=Decimal('12.50'),
            clock_in_location_captured_at=captured_at,
            remarks=username,
        )

    def test_default_dry_run_reports_expired_locations_without_changing_data(self):
        from django.core.management import call_command
        from io import StringIO

        expired = self.record_with_location('expired', timezone.now() - timedelta(days=91))
        output = StringIO()

        call_command('purge_attendance_location_data', stdout=output)

        expired.refresh_from_db()
        self.assertIn('DRY RUN: 1 attendance record', output.getvalue())
        self.assertEqual(expired.clock_in_latitude, Decimal('14.599500'))
        self.assertEqual(expired.clock_in_longitude, Decimal('120.984200'))

    def test_execute_clears_only_expired_gps_fields_and_preserves_attendance(self):
        from django.core.management import call_command

        expired = self.record_with_location('expired', timezone.now() - timedelta(days=91))
        recent = self.record_with_location('recent', timezone.now() - timedelta(days=89))
        original_time_in = expired.time_in
        original_time_out = expired.time_out

        call_command('purge_attendance_location_data', execute=True)

        expired.refresh_from_db()
        recent.refresh_from_db()
        self.assertIsNone(expired.clock_in_latitude)
        self.assertIsNone(expired.clock_in_longitude)
        self.assertIsNone(expired.clock_in_accuracy_meters)
        self.assertIsNone(expired.clock_in_location_captured_at)
        self.assertEqual(expired.time_in, original_time_in)
        self.assertEqual(expired.time_out, original_time_out)
        self.assertEqual(expired.remarks, 'expired')
        self.assertEqual(recent.clock_in_latitude, Decimal('14.599500'))
        self.assertEqual(timezone.localtime(recent.clock_in_location_captured_at).date(), timezone.localdate() - timedelta(days=89))

    def test_records_without_gps_values_are_not_counted_as_expired(self):
        from django.core.management import call_command
        from io import StringIO

        record = self.record_with_location('no-gps', timezone.now() - timedelta(days=91))
        AttendanceRecord.objects.filter(pk=record.pk).update(
            clock_in_latitude=None,
            clock_in_longitude=None,
            clock_in_accuracy_meters=None,
        )
        output = StringIO()

        call_command('purge_attendance_location_data', stdout=output)

        self.assertIn('DRY RUN: 0 attendance record', output.getvalue())

    def test_records_without_capture_timestamp_are_not_deleted(self):
        from django.core.management import call_command

        record = self.record_with_location('unknown-age', None)

        call_command('purge_attendance_location_data', execute=True)

        record.refresh_from_db()
        self.assertEqual(record.clock_in_latitude, Decimal('14.599500'))

    def test_non_positive_retention_period_is_rejected(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command('purge_attendance_location_data', days=0)
