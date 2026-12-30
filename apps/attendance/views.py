import json
import math
import logging
import uuid
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import BadZipFile, ZipFile

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, IntegerField, Max, Q, Sum, Value, When
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from PIL import Image, UnidentifiedImageError

from apps.core.services import record_audit
from apps.accounts.models import AccountSecurity
from apps.employees.models import Employee
from apps.organization.context import ACTIVE_ORGANIZATION_SESSION_KEY, current_membership
from apps.organization.models import OrganizationMembership
from apps.workforce.scheduling import resolve_schedule

from .models import AttendanceRecord
from .services import AttendanceCalculator

TIMEKEEPING_HEADERS = ('Employee Number', 'Attendance Date', 'Time In', 'Time Out', 'Status', 'Remarks')


class _AttendanceSegmentConflict(Exception):
    pass
MAX_CLOCK_PHOTO_BYTES = 5 * 1024 * 1024
CLOCK_LOGIN_FAILURE_LIMIT = 5
CLOCK_LOGIN_FAILURE_WINDOW = 15 * 60
logger = logging.getLogger(__name__)


def _clock_login_throttle_key(request, username):
    normalized = (username or '').strip().lower()[:150]
    return f'bizflow:login-failures:{request.META.get("REMOTE_ADDR", "unknown")}:{normalized}'


def _increment_clock_login_failures(throttle_key):
    cache.add(throttle_key, 0, timeout=CLOCK_LOGIN_FAILURE_WINDOW)
    try:
        return cache.incr(throttle_key)
    except ValueError:
        cache.set(throttle_key, 1, timeout=CLOCK_LOGIN_FAILURE_WINDOW)
        return 1


def _can_import_timekeeping(request, membership):
    return request.user.is_superuser or membership.role in (OrganizationMembership.Role.SUPER_USER, OrganizationMembership.Role.HR)


def _validate_clock_photo(uploaded):
    if uploaded is None: raise ValueError('A camera photo is required before clocking.')
    if uploaded.size <= 0 or uploaded.size > MAX_CLOCK_PHOTO_BYTES: raise ValueError('The clock photo must be non-empty and 5 MB or smaller.')
    if not getattr(uploaded, 'content_type', '').startswith('image/'): raise ValueError('The clock photo must be an image.')
    allowed_extensions = {'JPEG': {'.jpg', '.jpeg'}, 'PNG': {'.png'}, 'WEBP': {'.webp'}}
    try:
        uploaded.seek(0)
        image = Image.open(uploaded)
        image_format = image.format
        width, height = image.size
        if image_format not in allowed_extensions or Path(uploaded.name).suffix.lower() not in allowed_extensions[image_format]:
            raise ValueError('Upload a JPEG, PNG, or WebP image with a matching file extension.')
        if width <= 0 or height <= 0 or width > 8000 or height > 8000 or width * height > 40000000:
            raise ValueError('The clock photo dimensions are too large.')
        image.verify()
        uploaded.seek(0)
    except (UnidentifiedImageError, OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error): raise
        raise ValueError('The clock photo is not a valid image.')
    # Use an unpredictable unique object key so S3 storage does not need a
    # HeadObject availability check to avoid filename collisions.
    suffix = Path(uploaded.name).suffix.lower()
    uploaded.name = f'{uuid.uuid4().hex}{suffix}'
    return uploaded


def _cell_datetime(attendance_date, value):
    if value in (None, ''): return None
    if isinstance(value, datetime): value = value.time()
    if isinstance(value, time): return timezone.make_aware(datetime.combine(attendance_date, value))
    if isinstance(value, str):
        try: parsed = datetime.fromisoformat(value.strip())
        except ValueError: parsed = datetime.combine(attendance_date, datetime.strptime(value.strip(), '%H:%M').time())
        return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)
    raise ValueError('Time values must be Excel time cells or ISO date-time text.')


def _dashboard_sections(membership):
    sections = [('employee_directory','Employee Directory','View people, assignments, and organization structure.','view_employees'),('attendance','Attendance','Review and manage daily attendance records.','view_attendance'),('scheduling','Shift Scheduling','Create and assign shift schedules to employees.','manage_scheduling'),('leave','Leave Approvals','Review and approve employee leave requests.','approve_leave'),('payroll','Payroll','Review payroll data and compensation operations.','view_payroll'),('reports','Reports','Open workforce and operational reports.','view_reports'),('onboarding','Onboarding','Track new-hire onboarding steps and completion status.','manage_employees'),('talent','Talent Lifecycle','Manage recruiting, performance, benefits, and offboarding.','manage_employees'),('operations','HR Operations','Manage documents, announcements, workflows, projects, and external connectors.','manage_employees'),('ess','Employee Self-Service','View your own profile, attendance, leave, and approved payroll.','view_self')]
    return [{'key': k, 'name': n, 'description': d} for k,n,d,p in sections if membership.has_permission(p) or (p == 'view_employees' and membership.has_permission('manage_employees')) or (p == 'view_attendance' and membership.has_permission('manage_attendance'))]


def _is_maintenance_user(request, membership): return request.user.is_superuser or membership.role == OrganizationMembership.Role.SUPER_USER

def dashboard_page(request):
    if not request.user.is_authenticated: return redirect('login')
    from apps.accounts.views import workspace_url_for_user
    destination = workspace_url_for_user(request.user)
    if destination != '/workspace/': return redirect(destination)
    return render(request, 'dashboard.html')

def attendance_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not (membership.has_permission('view_attendance') or membership.has_permission('manage_attendance')):
        return JsonResponse({'detail': 'Attendance access is not available for this account.'}, status=403)
    from apps.accounts.views import workspace_url_for_user
    return render(request, 'attendance/attendance.html', {'workspace_url': workspace_url_for_user(request.user)})

def clock_page(request): return render(request, 'attendance/clock.html')


def _clock_state(employee):
    today = timezone.localdate()
    open_record = employee.attendance_records.filter(attendance_date=today, time_in__isnull=False, time_out__isnull=True).order_by('-time_in').first()
    today_record = employee.attendance_records.filter(attendance_date=today).order_by('-created_at').first()
    latest_record = employee.attendance_records.order_by('-attendance_date', '-time_in', '-created_at').first()
    last_action = 'CLOCKED_IN' if open_record else ('CLOCKED_OUT' if latest_record and latest_record.time_out else ('CLOCKED_IN' if latest_record and latest_record.time_in else 'NOT_STARTED'))
    last_action_at = open_record.time_in if open_record else (latest_record.time_out if latest_record and latest_record.time_out else (latest_record.time_in if latest_record else None))
    resolved_schedule = resolve_schedule(employee, today)
    scheduled_shift = resolved_schedule.get('shift')
    is_scheduled = resolved_schedule['kind'] in ('SCHEDULED', 'EXCEPTION')
    is_cover = resolved_schedule['kind'] == 'COVER'
    return {
        'employee_name': f'{employee.first_name} {employee.last_name}',
        'employee_number': employee.employee_number,
        'last_action': last_action,
        'last_action_at': last_action_at.isoformat() if last_action_at else None,
        'attendance_date': today.isoformat(),
        'shift_name': scheduled_shift.name if scheduled_shift else (today_record.clock_shift.name if today_record and today_record.clock_shift_id else None),
        'can_clock_in': open_record is None and employee.is_active,
        'can_clock_out': open_record is not None,
        'assignment_available': is_scheduled or is_cover,
        'clock_in_mode': today_record.clock_in_mode if today_record else None,
        'last_transaction_date': latest_record.attendance_date.isoformat() if latest_record else None,
        'last_transaction_time_in': latest_record.time_in.isoformat() if latest_record and latest_record.time_in else None,
        'last_transaction_time_out': latest_record.time_out.isoformat() if latest_record and latest_record.time_out else None,
        'clocking_note': 'Approved cover shift' if is_cover else ('Scheduled shift' if is_scheduled else 'No scheduled shift. You may still clock in for an approved cover or unscheduled shift; the punch will be flagged for schedule reconciliation before payroll approval.'),
        'clock_in_photo_captured': bool(open_record and open_record.clock_in_photo),
        'clock_out_photo_captured': bool(today_record and today_record.time_out and today_record.clock_out_photo),
        'geofence_enabled': employee.organization.clock_geofence_enabled,
    }


@require_http_methods(['POST'])
def clock_login(request):
    username = request.POST.get('username', '').strip()
    throttle_key = _clock_login_throttle_key(request, username)
    try:
        failures = cache.get(throttle_key, 0)
    except Exception:
        logger.exception('Time-clock login throttling cache unavailable')
        if settings.ENVIRONMENT == 'production':
            return JsonResponse({'detail': 'Sign-in is temporarily unavailable. Please try again shortly.'}, status=503)
        failures = 0

    if failures >= CLOCK_LOGIN_FAILURE_LIMIT:
        return JsonResponse({'detail': 'Too many failed login attempts. Try again later.'}, status=429)

    user = authenticate(request, username=username, password=request.POST.get('password', ''))
    if user is None or not user.is_active:
        try:
            _increment_clock_login_failures(throttle_key)
        except Exception:
            logger.exception('Unable to record time-clock login failure')
            if settings.ENVIRONMENT == 'production':
                return JsonResponse({'detail': 'Sign-in is temporarily unavailable. Please try again shortly.'}, status=503)
        return JsonResponse({'detail': 'Invalid username or password.'}, status=401)

    try:
        employee = user.employee_profile
    except Employee.DoesNotExist:
        return JsonResponse({'detail': 'This account is not linked to an employee profile.'}, status=403)
    if not employee.is_active:
        return JsonResponse({'detail': 'This employee profile is inactive.'}, status=403)
    membership = employee.organization.organization_memberships.filter(user=user, is_active=True).first()
    if membership is None or not employee.organization.is_active:
        return JsonResponse({'detail': 'This employee does not have active organization access.'}, status=403)

    try:
        cache.delete(throttle_key)
    except Exception:
        logger.exception('Unable to clear time-clock login failures after successful authentication')

    login(request, user)
    # The time clock has no organization picker: the employee profile is the
    # authoritative organization boundary for clocking attendance.
    request.session[ACTIVE_ORGANIZATION_SESSION_KEY] = str(employee.organization_id)
    try:
        if user.account_security.force_password_change:
            return JsonResponse({
                'detail': 'Change your temporary password before using the time clock.',
                'password_change_required': True,
                'change_password_url': '/password-change/',
            }, status=403)
    except AccountSecurity.DoesNotExist:
        pass
    return JsonResponse(_clock_state(employee))



@require_http_methods(['POST'])
def clock_logout(request):
    logout(request)
    return JsonResponse({'logged_out': True})

def _clock_controls_valid(request, organization):
    device_id = request.POST.get('device_id', '').strip()
    allowed_devices = organization.clock_device_ids or []
    if allowed_devices and device_id not in allowed_devices:
        return False, 'This device is not authorized for the organization time clock.'
    if not organization.clock_geofence_enabled:
        return True, ''
    try:
        latitude = float(request.POST.get('latitude'))
        longitude = float(request.POST.get('longitude'))
        accuracy = float(request.POST.get('accuracy'))
        target_lat = float(organization.clock_geofence_latitude)
        target_lon = float(organization.clock_geofence_longitude)
    except (TypeError, ValueError):
        return False, 'Location and GPS accuracy are required for this organization time clock.'

    coordinates = (latitude, longitude, accuracy, target_lat, target_lon)
    if (
        not all(math.isfinite(value) for value in coordinates)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
        or accuracy < 0
    ):
        return False, 'Provide valid latitude and longitude coordinates and GPS accuracy values.'

    if not -90 <= target_lat <= 90 or not -180 <= target_lon <= 180:
        logger.error('Attendance geofence has invalid configured coordinates for organization %s', organization.pk)
        return False, 'The organization has an invalid configured geofence. Contact HR.'

    radius = organization.clock_geofence_radius_meters
    if radius <= 0:
        logger.error('Attendance geofence has an invalid radius for organization %s', organization.pk)
        return False, 'The organization has an invalid configured geofence. Contact HR.'

    earth_radius = 6371000
    dlat = math.radians(latitude - target_lat)
    dlon = math.radians(longitude - target_lon)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(target_lat)) * math.cos(math.radians(latitude)) * math.sin(dlon / 2) ** 2
    haversine = min(1.0, max(0.0, a))
    distance = 2 * earth_radius * math.asin(math.sqrt(haversine))
    if distance > radius:
        return False, 'You are outside the configured attendance geofence.'
    return True, ''




def _clock_location_values(request):
    latitude = request.POST.get('latitude', '').strip()
    longitude = request.POST.get('longitude', '').strip()
    accuracy = request.POST.get('accuracy', '').strip()

    if not latitude and not longitude:
        return {
            'latitude': None,
            'longitude': None,
            'accuracy_meters': None,
        }, ''

    if not latitude or not longitude:
        return None, 'A complete GPS location is required. Enable location access and try again.'

    try:
        latitude_value = Decimal(latitude)
        longitude_value = Decimal(longitude)
        accuracy_value = Decimal(accuracy) if accuracy else None
    except InvalidOperation:
        return None, 'The GPS location is invalid. Refresh the page and try again.'

    if (
        not latitude_value.is_finite()
        or not longitude_value.is_finite()
        or not Decimal('-90') <= latitude_value <= Decimal('90')
        or not Decimal('-180') <= longitude_value <= Decimal('180')
    ):
        return None, 'The GPS location is invalid. Refresh the page and try again.'

    if accuracy_value is not None and (
        not accuracy_value.is_finite()
        or accuracy_value < 0
        or accuracy_value > Decimal('999999.99')
    ):
        return None, 'The GPS accuracy value is invalid. Refresh the page and try again.'

    return {
        'latitude': latitude_value.quantize(Decimal('0.000001')),
        'longitude': longitude_value.quantize(Decimal('0.000001')),
        'accuracy_meters': accuracy_value.quantize(Decimal('0.01')) if accuracy_value is not None else None,
    }, ''


def _clock_database_timer(metrics):
    def execute_with_timing(execute, sql, params, many, context):
        started = perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            metrics['database_sql_ms'] = metrics.get('database_sql_ms', 0.0) + (perf_counter() - started) * 1000
            metrics['database_sql_queries'] = metrics.get('database_sql_queries', 0) + 1
    return execute_with_timing


def _log_clock_performance(action, started_at, photo_size, timings):
    timings['total_ms']=round((perf_counter()-started_at)*1000,1)
    logger.info(
        'clock_action_performance action=%s photo_bytes=%s timings=%s',
        action,
        photo_size,
        json.dumps(timings, sort_keys=True),
    )

@require_http_methods(['GET', 'POST'])
def clock_action(request):
    if not request.user.is_authenticated: return JsonResponse({'detail':'Sign in before using the time clock.'},status=401)
    try: employee=request.user.employee_profile
    except Employee.DoesNotExist: return JsonResponse({'detail':'This account is not linked to an employee profile.'},status=403)
    if not employee.is_active or not employee.organization.is_active: return JsonResponse({'detail':'This employee is not eligible to record attendance.'},status=403)
    membership=employee.organization.organization_memberships.filter(user=request.user,is_active=True).first()
    if membership is None: return JsonResponse({'detail':'This employee does not have active organization access.'},status=403)
    selected_membership=current_membership(request)
    if selected_membership is not None and selected_membership.organization_id != employee.organization_id:
        return JsonResponse({'detail':'The selected organization does not match this employee time clock.'},status=403)
    request.session[ACTIVE_ORGANIZATION_SESSION_KEY] = str(employee.organization_id)
    if request.method=='GET': return JsonResponse(_clock_state(employee))
    action=request.POST.get('action')
    controls_ok, controls_error = _clock_controls_valid(request, employee.organization)
    if not controls_ok: return JsonResponse({'detail': controls_error}, status=403)
    location = {'latitude': None, 'longitude': None, 'accuracy_meters': None}
    if action == 'CLOCK_IN' and employee.organization.clock_geofence_enabled:
        location, location_error = _clock_location_values(request)
        if location_error:
            return JsonResponse({'detail': location_error}, status=400)
    try: photo=_validate_clock_photo(request.FILES.get('photo'))
    except ValueError as error: return JsonResponse({'detail':str(error)},status=400)
    action_started=perf_counter()
    timings={}
    photo_size=getattr(photo, 'size', 0)
    now=timezone.now(); attendance_date=timezone.localdate()
    if action=='CLOCK_IN':
        resolved_schedule = resolve_schedule(employee, attendance_date)
        assignment = resolved_schedule.get('assignment')
        scheduled_shift = resolved_schedule.get('shift')
        if resolved_schedule['kind'] == 'COVER':
            mode = AttendanceRecord.ClockInMode.COVER
        elif resolved_schedule['kind'] in ('SCHEDULED', 'EXCEPTION'):
            mode = AttendanceRecord.ClockInMode.SCHEDULED
        else:
            requested_mode=request.POST.get('clock_in_mode','').upper()
            if requested_mode not in (AttendanceRecord.ClockInMode.COVER,AttendanceRecord.ClockInMode.UNSCHEDULED): return JsonResponse({'detail':'No scheduled shift is assigned. Confirm this is a cover or unscheduled work shift and try again.'},status=400)
            mode=requested_mode
        stage_started=perf_counter()
        database_metrics={}
        saved_photo_name=None
        try:
            with connection.execute_wrapper(_clock_database_timer(database_metrics)):
                with transaction.atomic():
                    locked_employee=Employee.objects.select_for_update().get(pk=employee.pk)
                    daily_records=AttendanceRecord.objects.filter(employee=locked_employee,attendance_date=attendance_date)
                    if daily_records.filter(time_in__isnull=False,time_out__isnull=True).exists():
                        return JsonResponse({'detail':'You are already clocked in.'},status=409)
                    previous_record=daily_records.order_by('-segment_number').first()
                    next_segment=previous_record.segment_number+1 if previous_record else 1
                    record=AttendanceRecord.objects.create(employee=locked_employee,segment_number=next_segment,cover_shift=resolved_schedule.get('cover_shift'),assignment=assignment,clock_shift=scheduled_shift,clock_in_mode=mode,attendance_date=attendance_date,time_in=now,clock_in_photo=photo,clock_in_latitude=location['latitude'],clock_in_longitude=location['longitude'],clock_in_accuracy_meters=location['accuracy_meters'],clock_in_location_captured_at=now if location['latitude'] is not None else None,status=AttendanceRecord.Status.PRESENT,remarks=('' if mode == AttendanceRecord.ClockInMode.SCHEDULED or (mode == AttendanceRecord.ClockInMode.COVER and resolved_schedule['kind'] == 'COVER') else 'Cover/unscheduled clock-in; schedule reconciliation required before payroll approval.'))
                    saved_photo_name=record.clock_in_photo.name
                    calculation_started=perf_counter()
                    AttendanceCalculator.update_record(record)
                    timings['calculation_ms']=round((perf_counter()-calculation_started)*1000,1)
                    audit_started=perf_counter()
                    record_audit(organization=employee.organization,actor=request.user,action='attendance.clocked_in',entity=record,details={'photo_required':True,'clock_in_mode':mode})
                    timings['audit_ms']=round((perf_counter()-audit_started)*1000,1)
        except Exception:
            if saved_photo_name:
                try:
                    record.clock_in_photo.storage.delete(saved_photo_name)
                except Exception:
                    logger.exception('Unable to remove orphaned clock-in photo after transaction rollback')
            logger.exception('Attendance clock-in and audit could not be committed')
            return JsonResponse({'detail':'Clock-in could not be saved. No successful attendance confirmation was recorded. Please try again or contact HR.'}, status=503)
        timings['record_write_ms']=round((perf_counter()-stage_started)*1000,1)
        timings['database_sql_ms']=round(database_metrics.get('database_sql_ms',0.0),1)
        timings['database_sql_queries']=database_metrics.get('database_sql_queries',0)
        stage_started=perf_counter()
        response_state=_clock_state(employee)
        timings['response_state_ms']=round((perf_counter()-stage_started)*1000,1)
        _log_clock_performance(action, action_started, photo_size, timings)
        logout(request)
        return JsonResponse(response_state)
    if action=='CLOCK_OUT':
        stage_started=perf_counter()
        database_metrics={}
        saved_photo_name=None
        try:
            with connection.execute_wrapper(_clock_database_timer(database_metrics)):
                with transaction.atomic():
                    locked_employee=Employee.objects.select_for_update().get(pk=employee.pk)
                    record=AttendanceRecord.objects.select_for_update().filter(employee=locked_employee,time_in__isnull=False,time_out__isnull=True).order_by('-attendance_date','-time_in').first()
                    if record is None: return JsonResponse({'detail':'You are not currently clocked in.'},status=409)
                    record.time_out=now
                    record.clock_out_photo=photo
                    record.full_clean()
                    record.save(update_fields=('time_out','clock_out_photo','updated_at'))
                    saved_photo_name=record.clock_out_photo.name
                    calculation_started=perf_counter()
                    AttendanceCalculator.update_record(record)
                    timings['calculation_ms']=round((perf_counter()-calculation_started)*1000,1)
                    audit_started=perf_counter()
                    record_audit(organization=employee.organization,actor=request.user,action='attendance.clocked_out',entity=record,details={'photo_required':True})
                    timings['audit_ms']=round((perf_counter()-audit_started)*1000,1)
        except Exception:
            if saved_photo_name:
                try:
                    record.clock_out_photo.storage.delete(saved_photo_name)
                except Exception:
                    logger.exception('Unable to remove orphaned clock-out photo after transaction rollback')
            logger.exception('Attendance clock-out and audit could not be committed')
            return JsonResponse({'detail':'Clock-out could not be saved. Your attendance record remains unchanged. Please try again or contact HR.'}, status=503)
        timings['record_write_ms']=round((perf_counter()-stage_started)*1000,1)
        timings['database_sql_ms']=round(database_metrics.get('database_sql_ms',0.0),1)
        timings['database_sql_queries']=database_metrics.get('database_sql_queries',0)
        stage_started=perf_counter()
        response_state=_clock_state(employee)
        timings['response_state_ms']=round((perf_counter()-stage_started)*1000,1)
        _log_clock_performance(action, action_started, photo_size, timings)
        logout(request)
        return JsonResponse(response_state)
    return JsonResponse({'detail':'Action must be CLOCK_IN or CLOCK_OUT.'},status=400)


def dashboard(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None:
        return JsonResponse({'detail': 'No active organization membership found. Select an organization first.'}, status=403)

    attendance_date = timezone.localdate()
    today_records = AttendanceRecord.objects.filter(
        employee__organization=membership.organization,
        attendance_date=attendance_date,
    )
    today_days = today_records.values(
        'employee_id',
        'employee__employee_number',
        'employee__first_name',
        'employee__last_name',
    ).annotate(
        has_present=Max(Case(
            When(status=AttendanceRecord.Status.PRESENT, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )),
        has_absent=Max(Case(
            When(status=AttendanceRecord.Status.ABSENT, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )),
        other_status=Max('status'),
        late_minutes=Sum('late_minutes'),
        undertime_minutes=Sum('undertime_minutes'),
        overtime_minutes=Sum('overtime_minutes'),
    ).order_by('employee__last_name', 'employee__first_name')
    daily_days = list(today_days)
    records = []
    for day in daily_days:
        status = (
            AttendanceRecord.Status.PRESENT if day['has_present']
            else AttendanceRecord.Status.ABSENT if day['has_absent']
            else day['other_status']
        )
        records.append({
            'employee_number': day['employee__employee_number'],
            'employee_name': f"{day['employee__first_name']} {day['employee__last_name']}",
            'status': status,
            'late_minutes': day['late_minutes'] or 0,
            'undertime_minutes': day['undertime_minutes'] or 0,
            'overtime_minutes': day['overtime_minutes'] or 0,
        })

    return JsonResponse({
        'role': membership.role,
        'role_label': membership.get_role_display(),
        'is_maintenance_user': _is_maintenance_user(request, membership),
        'sections': _dashboard_sections(membership),
        'date': attendance_date.isoformat(),
        'active_employee_count': Employee.objects.filter(
            organization=membership.organization,
            is_active=True,
        ).count(),
        'today_attendance_count': len(daily_days),
        'today_present_count': sum(day['has_present'] for day in daily_days),
        'today_absent_count': sum(not day['has_present'] and day['has_absent'] for day in daily_days),
        'records': records,
    })


@require_http_methods(['POST'])
def record_attendance(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('manage_attendance'):
        return JsonResponse({'detail': 'No active selected organization with attendance-management access.'}, status=403)

    try:
        payload = json.loads(request.body)
        attendance_date = datetime.strptime(payload['attendance_date'], '%Y-%m-%d').date()
        employee = Employee.objects.get(
            id=payload['employee_id'],
            organization=membership.organization,
            is_active=True,
        )
    except (KeyError, TypeError, ValueError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide employee_id and attendance_date in valid format.'}, status=400)
    except Employee.DoesNotExist:
        return JsonResponse({'detail': 'Employee was not found in your organization.'}, status=404)

    segment_number = payload.get('segment_number', 1)
    if type(segment_number) is not int or segment_number < 1:
        return JsonResponse({'detail': 'segment_number must be a positive integer.'}, status=400)
    status = payload.get('status', AttendanceRecord.Status.PRESENT)
    if not isinstance(status, str) or status not in {choice.value for choice in AttendanceRecord.Status}:
        return JsonResponse({'detail': 'Invalid attendance status.'}, status=400)
    remarks = payload.get('remarks', '')
    if not isinstance(remarks, str):
        return JsonResponse({'detail': 'remarks must be text.'}, status=400)

    def parse_datetime(field_name):
        value = payload.get(field_name)
        if not value:
            return None
        parsed = datetime.fromisoformat(value)
        return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed

    try:
        time_in = parse_datetime('time_in')
        time_out = parse_datetime('time_out')
    except (TypeError, ValueError):
        return JsonResponse({'detail': 'time_in and time_out must be ISO datetime values.'}, status=400)
    if time_in and timezone.localtime(time_in).date() != attendance_date:
        return JsonResponse({'detail': 'time_in must use the attendance date in Asia/Manila.'}, status=400)
    if time_in and time_out and time_out <= time_in:
        return JsonResponse({'detail': 'time_out must be later than time_in.'}, status=400)

    try:
        with transaction.atomic():
            # Serialize manual corrections with clock-in/out, which locks this same
            # employee row before changing attendance segments.
            employee = Employee.objects.select_for_update().get(
                pk=employee.pk,
                organization=membership.organization,
                is_active=True,
            )
            resolved_schedule = resolve_schedule(employee, attendance_date)
            if resolved_schedule['kind'] not in ('SCHEDULED', 'EXCEPTION', 'COVER'):
                return JsonResponse({'detail': 'Employee has no scheduled or approved cover shift for this date.'}, status=400)
            assignment = resolved_schedule.get('assignment')
            scheduled_shift = resolved_schedule.get('shift')

            try:
                record, _ = AttendanceRecord.objects.update_or_create(
                    employee=employee,
                    attendance_date=attendance_date,
                    segment_number=segment_number,
                    defaults={
                        'cover_shift': resolved_schedule.get('cover_shift'),
                        'assignment': assignment,
                        'clock_shift': scheduled_shift,
                        'clock_in_mode': AttendanceRecord.ClockInMode.COVER if resolved_schedule['kind'] == 'COVER' else AttendanceRecord.ClockInMode.SCHEDULED,
                        'time_in': time_in,
                        'time_out': time_out,
                        'status': status,
                        'remarks': remarks,
                    },
                )
            except IntegrityError as exc:
                raise _AttendanceSegmentConflict from exc
            record.full_clean()
            AttendanceCalculator.update_record(record)
            record_audit(
                organization=membership.organization,
                actor=request.user,
                action='attendance.recorded',
                entity=record,
                details={
                    'employee': record.employee.employee_number,
                    'attendance_date': attendance_date.isoformat(),
                    'segment_number': segment_number,
                },
            )
    except Employee.DoesNotExist:
        return JsonResponse({'detail': 'Employee was not found in your organization.'}, status=404)
    except ValidationError as exc:
        detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
        return JsonResponse({'detail': detail}, status=400)
    except _AttendanceSegmentConflict:
        return JsonResponse({'detail': 'The attendance segment changed concurrently. Refresh and try again.'}, status=409)

    return JsonResponse({
        'id': str(record.id),
        'employee_id': str(employee.id),
        'attendance_date': attendance_date.isoformat(),
        'segment_number': record.segment_number,
        'status': record.status,
        'late_minutes': record.late_minutes,
        'undertime_minutes': record.undertime_minutes,
        'overtime_minutes': record.overtime_minutes,
    }, status=201)


@require_http_methods(['GET'])
def timekeeping_template(request):
    if not request.user.is_authenticated: return JsonResponse({'detail':'Authentication credentials were not provided.'},status=401)
    membership=current_membership(request)
    if membership is None or not _can_import_timekeeping(request,membership): return JsonResponse({'detail':'HR or Super User access is required for the selected organization.'},status=403)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    workbook=Workbook(); sheet=workbook.active; sheet.title='Timekeeping'; sheet.append(TIMEKEEPING_HEADERS); sheet.append(['EMP-000001',timezone.localdate(),time(8,0),time(17,0),'PRESENT','Optional note'])
    for cell in sheet[1]: cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='1F4E78')
    sheet['B2'].number_format='yyyy-mm-dd'; sheet['C2'].number_format=sheet['D2'].number_format='hh:mm'
    for column,width in zip('ABCDEF',(22,18,16,16,16,36)): sheet.column_dimensions[column].width=width
    buffer=BytesIO(); workbook.save(buffer); response=HttpResponse(buffer.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'); response['Content-Disposition']='attachment; filename="bizflow-timekeeping-template.xlsx"'; return response


@require_http_methods(['POST'])
def import_timekeeping(request):
    if not request.user.is_authenticated: return JsonResponse({'detail':'Authentication credentials were not provided.'},status=401)
    membership=current_membership(request)
    if membership is None or not _can_import_timekeeping(request,membership): return JsonResponse({'detail':'HR or Super User access is required for the selected organization.'},status=403)
    uploaded=request.FILES.get('file')
    if uploaded is None or not uploaded.name.lower().endswith('.xlsx'): return JsonResponse({'detail':'Upload a .xlsx timekeeping file.'},status=400)
    if uploaded.size>5*1024*1024: return JsonResponse({'detail':'The workbook must be 5 MB or smaller.'},status=400)
    try:
        uploaded.seek(0)
        with ZipFile(uploaded) as archive:
            entries = archive.infolist()
            if len(entries) > 200 or sum(entry.file_size for entry in entries) > 30 * 1024 * 1024:
                return JsonResponse({'detail':'The workbook contains too much uncompressed data.'},status=400)
            if any(entry.file_size > 10 * 1024 * 1024 for entry in entries):
                return JsonResponse({'detail':'The workbook contains an oversized component.'},status=400)
        uploaded.seek(0)
        from openpyxl import load_workbook
        workbook=load_workbook(uploaded,read_only=True,data_only=True); sheet=workbook.active; headers=tuple(cell.value.strip() if isinstance(cell.value,str) else cell.value for cell in next(sheet.iter_rows(min_row=1,max_row=1)))
        if headers!=TIMEKEEPING_HEADERS:
            workbook.close()
            return JsonResponse({'detail':f'Headers must be exactly: {", ".join(TIMEKEEPING_HEADERS)}.'},status=400)
    except (BadZipFile, OSError, ValueError, StopIteration): return JsonResponse({'detail':'The workbook could not be read. Use the supplied template.'},status=400)
    errors,prepared=[],[]; status_values={choice.value for choice in AttendanceRecord.Status}
    for row_number,row in enumerate(sheet.iter_rows(min_row=2,values_only=True),start=2):
        if not any(value not in (None,'') for value in row): continue
        try:
            employee_number,attendance_day,time_in,time_out,status,remarks=row
            if not isinstance(employee_number,str) or not employee_number.strip(): raise ValueError('Employee Number is required.')
            if isinstance(attendance_day,datetime): attendance_day=attendance_day.date()
            if not isinstance(attendance_day,date): raise ValueError('Attendance Date must be a date cell.')
            status=(status or AttendanceRecord.Status.PRESENT).strip().upper() if isinstance(status,str) else AttendanceRecord.Status.PRESENT
            if status not in status_values: raise ValueError('Status must be PRESENT, ABSENT, LEAVE, or HOLIDAY.')
            employee=Employee.objects.get(employee_number=employee_number.strip(),organization=membership.organization,is_active=True)
            resolved_schedule = resolve_schedule(employee, attendance_day)
            if resolved_schedule['kind'] not in ('SCHEDULED', 'EXCEPTION', 'COVER'):
                raise ValueError('Employee has no scheduled or approved cover shift on this date.')
            prepared.append((employee, attendance_day, _cell_datetime(attendance_day, time_in), _cell_datetime(attendance_day, time_out), status, str(remarks or '')))
        except Employee.DoesNotExist: errors.append({'row':row_number,'detail':'Employee Number was not found in your organization.'})
        except (TypeError,ValueError) as error: errors.append({'row':row_number,'detail':str(error)})
    if errors: return JsonResponse({'detail':'No records were imported. Fix the listed rows and upload again.','errors':errors},status=400)
    prepared.sort(key=lambda row: (str(row[0].pk), row[1]))
    imported=0
    try:
        with transaction.atomic():
            for employee, attendance_day, time_in, time_out, status, remarks in prepared:
                employee_number = employee.employee_number
                if time_in and timezone.localtime(time_in).date() != attendance_day:
                    raise ValueError(f'{employee_number}: Time In must match Attendance Date.')
                if time_in and time_out and time_out <= time_in:
                    raise ValueError(f'{employee_number}: Time Out must be later than Time In.')
                try:
                    employee = Employee.objects.select_for_update().get(
                        pk=employee.pk,
                        organization=membership.organization,
                        is_active=True,
                    )
                except Employee.DoesNotExist:
                    raise ValueError(f'{employee_number}: Employee is no longer active in this organization.')
                resolved_schedule = resolve_schedule(employee, attendance_day)
                if resolved_schedule['kind'] not in ('SCHEDULED', 'EXCEPTION', 'COVER'):
                    raise ValueError(f'{employee_number}: Employee has no scheduled or approved cover shift on this date.')
                assignment = resolved_schedule.get('assignment')
                scheduled_shift = resolved_schedule.get('shift')
                record, _ = AttendanceRecord.objects.update_or_create(
                    employee=employee,
                    attendance_date=attendance_day,
                    segment_number=1,
                    defaults={
                        'cover_shift': resolved_schedule.get('cover_shift'),
                        'assignment': assignment,
                        'clock_shift': scheduled_shift,
                        'clock_in_mode': AttendanceRecord.ClockInMode.COVER if resolved_schedule['kind'] == 'COVER' else AttendanceRecord.ClockInMode.SCHEDULED,
                        'time_in': time_in,
                        'time_out': time_out,
                        'status': status,
                        'remarks': remarks,
                    },
                )
                record.full_clean()
                AttendanceCalculator.update_record(record)
                imported += 1
                record_audit(
                    organization=membership.organization,
                    actor=request.user,
                    action='attendance.imported',
                    entity=record,
                    details={'source': uploaded.name, 'row_count': len(prepared)},
                )
    except ValueError as error: return JsonResponse({'detail':f'No records were imported: {error}'},status=400)
    return JsonResponse({'imported':imported,'updated_or_created':imported,'source':uploaded.name})


@require_http_methods(['GET'])
def attendance_logs(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not (membership.has_permission('view_attendance') or membership.has_permission('manage_attendance')):
        return JsonResponse({'detail': 'Attendance log access is not available for this account.'}, status=403)
    records = (
        AttendanceRecord.objects
        .filter(employee__organization=membership.organization)
        .select_related('employee')
        .order_by('-attendance_date', '-time_in', '-created_at')[:100]
    )
    can_view_location = membership.role in (
        OrganizationMembership.Role.OWNER,
        OrganizationMembership.Role.SUPER_USER,
        OrganizationMembership.Role.CEO,
        OrganizationMembership.Role.HR,
        OrganizationMembership.Role.ADMIN,
    )
    rows = []
    for record in records:
        row = {
            'id': str(record.id),
            'employee_name': f'{record.employee.first_name} {record.employee.last_name}',
            'employee_number': record.employee.employee_number,
            'attendance_date': record.attendance_date.isoformat(),
            'time_in': timezone.localtime(record.time_in).isoformat() if record.time_in else None,
            'time_out': timezone.localtime(record.time_out).isoformat() if record.time_out else None,
            'status': record.status,
            'late_minutes': record.late_minutes,
            'undertime_minutes': record.undertime_minutes,
            'overtime_minutes': record.overtime_minutes,
            'remarks': record.remarks,
            'clock_in_photo_url': f'/api/attendance/{record.id}/proof/clock_in/' if record.clock_in_photo else None,
            'clock_out_photo_url': f'/api/attendance/{record.id}/proof/clock_out/' if record.clock_out_photo else None,
        }
        if can_view_location:
            row.update({
                'clock_in_latitude': str(record.clock_in_latitude) if record.clock_in_latitude is not None else None,
                'clock_in_longitude': str(record.clock_in_longitude) if record.clock_in_longitude is not None else None,
                'clock_in_accuracy_meters': str(record.clock_in_accuracy_meters) if record.clock_in_accuracy_meters is not None else None,
                'clock_in_location_captured_at': timezone.localtime(record.clock_in_location_captured_at).isoformat() if record.clock_in_location_captured_at else None,
            })
        rows.append(row)
    return JsonResponse({'records': rows, 'count': len(rows)})
