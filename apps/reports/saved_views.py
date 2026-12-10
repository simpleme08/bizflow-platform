import csv
import json
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from apps.attendance.models import AttendanceRecord
from apps.core.services import record_audit
from apps.leave.models import LeaveApplication
from apps.organization.context import current_membership
from apps.payroll.models import PayrollRecord
from .models import ReportRun, SavedReportDefinition


def _filters(raw):
    if not isinstance(raw, dict) or set(raw) - SavedReportDefinition.FILTERS:
        raise ValueError('Unsupported report filters.')
    parsed = {}
    for key in ('start', 'end'):
        value = raw.get(key)
        if value:
            if not isinstance(value, str):
                raise ValueError('Dates must be ISO strings.')
            parsed[key] = date.fromisoformat(value)
        else:
            parsed[key] = None
    if parsed['start'] and parsed['end'] and parsed['end'] < parsed['start']:
        raise ValueError('End date cannot be before start date.')
    if raw.get('department_id'):
        parsed['department_id'] = str(raw['department_id'])
    if raw.get('status'):
        status = raw['status']
        if not isinstance(status, str) or len(status) > 24:
            raise ValueError('Invalid status filter.')
        parsed['status'] = status.upper()
    return parsed


def _csv_value(value):
    if isinstance(value, (int, float, Decimal)):
        return value
    text = '' if value is None else str(value)
    # Excel and other spreadsheet clients may evaluate formulas after leading whitespace.
    if text.lstrip(' \t\r\n').startswith(('=', '+', '-', '@')):
        return "'" + text
    if text.startswith(('\t', '\r', '\n')):
        return "'" + text
    return text


def _can_view_definition(definition, user, membership):
    if definition.organization_id != membership.organization_id:
        return False
    if definition.created_by_id != user.id and not definition.is_shared:
        return False
    if definition.dataset == SavedReportDefinition.Dataset.PAYROLL and not membership.has_permission('view_payroll'):
        return False
    if definition.dataset == SavedReportDefinition.Dataset.LEAVE and not membership.has_permission('approve_leave'):
        return False
    return True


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
        if not membership.has_permission('view_payroll'):
            reports = reports.exclude(dataset=SavedReportDefinition.Dataset.PAYROLL)
        if not membership.has_permission('approve_leave'):
            reports = reports.exclude(dataset=SavedReportDefinition.Dataset.LEAVE)
        return JsonResponse({
            'available_columns': {
                key: sorted(value) for key, value in SavedReportDefinition.COLUMNS.items()
                if key != SavedReportDefinition.Dataset.PAYROLL or membership.has_permission('view_payroll')
            },
            'reports': [{
                'id': str(item.id), 'name': item.name, 'dataset': item.dataset,
                'columns': item.columns, 'filters': item.filters, 'is_shared': item.is_shared,
                'created_by': item.created_by.get_username(),
            } for item in reports],
        })
    try:
        payload = json.loads(request.body or '{}')
        dataset = payload['dataset']
        if dataset not in SavedReportDefinition.Dataset.values:
            raise ValueError('Invalid dataset.')
        if dataset == SavedReportDefinition.Dataset.PAYROLL and not membership.has_permission('view_payroll'):
            return JsonResponse({'detail': 'Payroll report access is required.'}, status=403)
        if dataset == SavedReportDefinition.Dataset.LEAVE and not membership.has_permission('approve_leave'):
            return JsonResponse({'detail': 'Leave report access is required.'}, status=403)
        if not isinstance(payload.get('is_shared', False), bool):
            raise ValueError('is_shared must be a boolean.')
        filters = _filters(payload.get('filters', {}))
        item = SavedReportDefinition(
            organization=org,
            created_by=request.user,
            name=str(payload['name']).strip(),
            dataset=dataset,
            columns=payload['columns'],
            filters={key: value.isoformat() if isinstance(value, date) else value for key, value in filters.items()},
            is_shared=payload.get('is_shared', False),
        )
        item.full_clean()
        with transaction.atomic():
            item.save()
            record_audit(organization=org, actor=request.user, action='reports.definition.created',
                         entity=item, details={'dataset': item.dataset, 'shared': item.is_shared})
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
            id=payload['saved_report_id'], organization=membership.organization
        ).select_related('organization', 'created_by').first()
        if definition is None or not _can_view_definition(definition, request.user, membership):
            return JsonResponse({'detail': 'Saved report not found.'}, status=404)
        filters = _filters(definition.filters)
        columns = definition.columns
        if definition.dataset == SavedReportDefinition.Dataset.ATTENDANCE:
            queryset = AttendanceRecord.objects.filter(
                employee__organization=membership.organization
            ).select_related('employee')
            if filters['start']:
                queryset = queryset.filter(attendance_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(attendance_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 20000:
                return JsonResponse({'detail': 'Export exceeds the 20,000-row limit. Narrow the filters.'}, status=413)
            rows = []
            for record in queryset.order_by('attendance_date', 'employee__employee_number').iterator():
                values = {'employee_number': record.employee.employee_number,
                          'employee_name': str(record.employee), 'date': record.attendance_date.isoformat(),
                          'status': record.status, 'late_minutes': record.late_minutes,
                          'overtime_minutes': record.overtime_minutes}
                rows.append([_csv_value(values[column]) for column in columns])
        elif definition.dataset == SavedReportDefinition.Dataset.LEAVE:
            queryset = LeaveApplication.objects.filter(
                employee__organization=membership.organization
            ).select_related('employee', 'leave_type')
            if filters['start']:
                queryset = queryset.filter(end_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(start_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 20000:
                return JsonResponse({'detail': 'Export exceeds the 20,000-row limit. Narrow the filters.'}, status=413)
            rows = []
            for record in queryset.order_by('start_date', 'employee__employee_number').iterator():
                values = {'employee_number': record.employee.employee_number,
                          'employee_name': str(record.employee), 'leave_type': record.leave_type.name,
                          'start_date': record.start_date.isoformat(), 'end_date': record.end_date.isoformat(),
                          'total_days': record.total_days, 'status': record.status}
                rows.append([_csv_value(values[column]) for column in columns])
        else:
            if not membership.has_permission('view_payroll'):
                return JsonResponse({'detail': 'Payroll report access is required.'}, status=403)
            queryset = PayrollRecord.objects.filter(
                employee__organization=membership.organization,
                payroll_period__organization=membership.organization,
            ).select_related('employee', 'payroll_period')
            if filters['start']:
                queryset = queryset.filter(payroll_period__end_date__gte=filters['start'])
            if filters['end']:
                queryset = queryset.filter(payroll_period__start_date__lte=filters['end'])
            if filters.get('department_id'):
                queryset = queryset.filter(employee__department_id=filters['department_id'])
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if queryset.count() > 20000:
                return JsonResponse({'detail': 'Export exceeds the 20,000-row limit. Narrow the filters.'}, status=413)
            rows = []
            for record in queryset.order_by('payroll_period__start_date', 'employee__employee_number').iterator():
                values = {'employee_number': record.employee.employee_number,
                          'employee_name': str(record.employee), 'period': record.payroll_period.name,
                          'gross_pay': record.gross_pay, 'net_pay': record.net_pay, 'status': record.status}
                rows.append([_csv_value(values[column]) for column in columns])
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(columns)
        writer.writerows(rows)
        response['Content-Disposition'] = 'attachment; filename="' + (slugify(definition.name)[:60] or 'bizflow-report') + '.csv"'
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        with transaction.atomic():
            run = ReportRun.objects.create(
                definition=definition, generated_by=request.user, generated_at=timezone.now(),
                row_count=len(rows), filters_snapshot=definition.filters, output_format='CSV'
            )
            record_audit(organization=membership.organization, actor=request.user,
                         action='reports.exported', entity=run,
                         details={'report_id': str(definition.id), 'dataset': definition.dataset, 'row_count': len(rows)})
        return response
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide a valid saved report export request.'}, status=400)
