import csv
import json
from datetime import date

from django.db import IntegrityError, transaction, models
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.attendance.models import AttendanceRecord
from apps.leave.models import LeaveApplication
from apps.organization.context import current_membership
from apps.payroll.models import PayrollRecord, PayrollPeriod
from apps.core.services import record_audit
from .models import ReportRun, SavedReportDefinition
from django.utils.text import slugify


def reports_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_reports'):
        return JsonResponse({'detail': 'Reports access is not available for this account.'}, status=403)
    from apps.accounts.views import workspace_url_for_user
    return render(request, 'reports/reports.html', {'workspace_url': workspace_url_for_user(request.user)})


def reports_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_reports'):
        return JsonResponse({'detail': 'No active organization membership found.'}, status=403)
    organization = membership.organization
    today = timezone.localdate()
    start = request.GET.get('start')
    end = request.GET.get('end')
    try:
        start_date = date.fromisoformat(start) if start else None
        end_date = date.fromisoformat(end) if end else None
    except ValueError:
        return JsonResponse({'detail': 'start/end must be ISO dates (YYYY-MM-DD).'}, status=400)
    if start_date and end_date and end_date < start_date:
        return JsonResponse({'detail': 'end cannot be before start.'}, status=400)

    attendance = AttendanceRecord.objects.filter(employee__organization=organization)
    leave = LeaveApplication.objects.filter(employee__organization=organization)
    can_view_payroll = membership.has_permission('view_payroll')
    payroll = PayrollRecord.objects.filter(employee__organization=organization) if can_view_payroll else PayrollRecord.objects.none()
    periods = PayrollPeriod.objects.filter(organization=organization) if can_view_payroll else PayrollPeriod.objects.none()
    if start_date:
        attendance = attendance.filter(attendance_date__gte=start_date)
        leave = leave.filter(start_date__gte=start_date)
        payroll = payroll.filter(payroll_period__end_date__gte=start_date)
        periods = periods.filter(end_date__gte=start_date)
    if end_date:
        attendance = attendance.filter(attendance_date__lte=end_date)
        leave = leave.filter(start_date__lte=end_date)
        payroll = payroll.filter(payroll_period__start_date__lte=end_date)
        periods = periods.filter(start_date__lte=end_date)

    open_punches = attendance.filter(time_in__isnull=False, time_out__isnull=True).count()
    cover_or_unscheduled = attendance.filter(clock_in_mode__in=(AttendanceRecord.ClockInMode.COVER, AttendanceRecord.ClockInMode.UNSCHEDULED)).count()
    payroll_exceptions = periods.filter(confidence_status__in=('REVIEW', 'BLOCKED')).count()
    billing_exception = organization.subscription_status in ('PAST_DUE', 'CANCELED')
    return JsonResponse({
        'date': today.isoformat(),
        'filters': {'start': start_date.isoformat() if start_date else None, 'end': end_date.isoformat() if end_date else None},
        'attendance': {
            'total': attendance.count(),
            'present': attendance.filter(status=AttendanceRecord.Status.PRESENT).count(),
            'absent': attendance.filter(status=AttendanceRecord.Status.ABSENT).count(),
            'late_minutes': sum(record.late_minutes for record in attendance),
            'overtime_minutes': sum(record.overtime_minutes for record in attendance),
        },
        'leave': {
            'total': leave.count(),
            'pending': leave.filter(status=LeaveApplication.Status.PENDING).count(),
            'approved': leave.filter(status=LeaveApplication.Status.APPROVED).count(),
        },
        'payroll': {
            'total_records': payroll.count() if can_view_payroll else None,
            'approved': payroll.filter(status=PayrollRecord.Status.APPROVED).count() if can_view_payroll else None,
            'paid': payroll.filter(status=PayrollRecord.Status.PAID).count() if can_view_payroll else None,
        },
        'exceptions': {
            'open_attendance_punches': open_punches,
            'cover_or_unscheduled_attendance': cover_or_unscheduled,
            'payroll_review_or_blocked_periods': payroll_exceptions if can_view_payroll else None,
            'billing_attention_required': billing_exception,
        },
    })



def _report_filters(raw):
    if not isinstance(raw, dict) or set(raw) - {'start', 'end', 'department_id', 'status'}:
        raise ValueError('Unsupported report filter.')
    parsed = {}
    for key in ('start', 'end'):
        value = raw.get(key)
        parsed[key] = date.fromisoformat(value) if value else None
    if parsed['start'] and parsed['end'] and parsed['end'] < parsed['start']:
        raise ValueError('Report end date cannot be before start date.')
    if raw.get('department_id'):
        parsed['department_id'] = str(raw['department_id'])
    if raw.get('status'):
        parsed['status'] = str(raw['status']).upper()
    return parsed


def _safe_csv_value(value):
    text = '' if value is None else str(value)
    if text.startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + text
    return text


@require_http_methods(['GET', 'POST'])
def saved_reports_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_reports'):
        return JsonResponse({'detail': 'Reports access is not available.'}, status=403)
    org = membership.organization
    if request.method == 'GET':
        reports = SavedReportDefinition.objects.filter(organization=org).filter(
            models.Q(created_by=request.user) | models.Q(is_shared=True)
        ).select_related('created_by')
        return JsonResponse({
            'available_columns': {key: sorted(value) for key, value in SavedReportDefinition.COLUMNS.items()},
            'reports': [{'id': str(r.id), 'name': r.name, 'dataset': r.dataset, 'columns': r.columns, 'filters': r.filters, 'is_shared': r.is_shared, 'created_by': r.created_by.get_username()} for r in reports],
        })
    try:
        payload = json.loads(request.body or '{}')
        dataset = payload['dataset']
        if dataset == SavedReportDefinition.Dataset.PAYROLL and not membership.has_permission('view_payroll'):
            return JsonResponse({'detail': 'Payroll report access is required for payroll datasets.'}, status=403)
        filters = _report_filters(payload.get('filters', {}))
        item = SavedReportDefinition(
            organization=org,
            created_by=request.user,
            name=str(payload['name']).strip(),
            dataset=dataset,
            columns=payload['columns'],
            filters={key: value.isoformat() if isinstance(value, date) else value for key, value in filters.items()},
            is_shared=bool(payload.get('is_shared', False)),
        )
        item.full_clean()
        with transaction.atomic():
            item.save()
            record_audit(organization=org, actor=request.user, action='reports.definition.created', entity=item, details={'dataset': item.dataset, 'shared': item.is_shared})
        return JsonResponse({'id': str(item.id)}, status=201)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide a valid saved report definition.'}, status=400)
    except IntegrityError:
        return JsonResponse({'detail': 'A report with this name already exists for this owner.'}, status=409)


@require_http_methods(['POST'])
def report_export_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_reports'):
        return JsonResponse({'detail': 'Reports access is not available.'}, status=403)
    try:
        payload = json.loads(request.body or '{}')
        definition = SavedReportDefinition.objects.filter(
            id=payload['saved_report_id'],
            organization=membership.organization,
        ).filter(models.Q(created_by=request.user) | models.Q(is_shared=True)).first()
        if definition is None:
            return JsonResponse({'detail': 'Saved report not found.'}, status=404)
        if definition.dataset == SavedReportDefinition.Dataset.PAYROLL and not membership.has_permission('view_payroll'):
            return JsonResponse({'detail': 'Payroll report access is required for payroll datasets.'}, status=403)
        filters = _report_filters(definition.filters)
        columns = definition.columns
        if definition.dataset == SavedReportDefinition.Dataset.ATTENDANCE:
            queryset = AttendanceRecord.objects.filter(employee__organization=membership.organization).select_related('employee')
            if filters['start']:
                queryset = queryset.filter(attendance_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(attendance_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 50000:
                return JsonResponse({'detail': 'This report exceeds the 50,000-row export limit. Narrow the filters.'}, status=413)
            rows = []
            for item in queryset.order_by('attendance_date', 'employee__employee_number'):
                values = {'employee_number': item.employee.employee_number, 'employee_name': str(item.employee), 'date': item.attendance_date.isoformat(), 'status': item.status, 'late_minutes': item.late_minutes, 'overtime_minutes': item.overtime_minutes}
                rows.append([_safe_csv_value(values[column]) for column in columns])
        elif definition.dataset == SavedReportDefinition.Dataset.LEAVE:
            queryset = LeaveApplication.objects.filter(employee__organization=membership.organization).select_related('employee', 'leave_type')
            if filters['start']:
                queryset = queryset.filter(end_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(start_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 50000:
                return JsonResponse({'detail': 'This report exceeds the 50,000-row export limit. Narrow the filters.'}, status=413)
            rows = []
            for item in queryset.order_by('start_date', 'employee__employee_number'):
                values = {'employee_number': item.employee.employee_number, 'employee_name': str(item.employee), 'leave_type': item.leave_type.name, 'start_date': item.start_date.isoformat(), 'end_date': item.end_date.isoformat(), 'total_days': item.total_days, 'status': item.status}
                rows.append([_safe_csv_value(values[column]) for column in columns])
        else:
            queryset = PayrollRecord.objects.filter(employee__organization=membership.organization, payroll_period__organization=membership.organization).select_related('employee', 'payroll_period')
            if filters['start']:
                queryset = queryset.filter(payroll_period__end_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(payroll_period__start_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 50000:
                return JsonResponse({'detail': 'This report exceeds the 50,000-row export limit. Narrow the filters.'}, status=413)
            rows = []
            for item in queryset.order_by('payroll_period__start_date', 'employee__employee_number'):
                values = {'employee_number': item.employee.employee_number, 'employee_name': str(item.employee), 'period': item.payroll_period.name, 'gross_pay': item.gross_pay, 'net_pay': item.net_pay, 'status': item.status}
                rows.append([_safe_csv_value(values[column]) for column in columns])
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(columns)
        writer.writerows(rows)
        response['Content-Disposition'] = 'attachment; filename="' + slugify(definition.name)[:60] + '.csv"'
        with transaction.atomic():
            run = ReportRun.objects.create(definition=definition, generated_by=request.user, generated_at=timezone.now(), row_count=len(rows), filters_snapshot=definition.filters, output_format='CSV')
            record_audit(organization=membership.organization, actor=request.user, action='reports.exported', entity=run, details={'report_id': str(definition.id), 'dataset': definition.dataset, 'row_count': len(rows)})
        return response
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide a valid saved report export request.'}, status=400)
