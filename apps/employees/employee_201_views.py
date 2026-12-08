import json
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_http_methods

from apps.core.models import AuditEvent
from apps.organization.context import current_membership
from .models import (
    Employee,
    EmployeeEducation,
    EmployeeFamilyMember,
    EmployeePreviousEmployment,
    EmployeeQualification,
)

SECTIONS = {
    'family': {
        'model': EmployeeFamilyMember,
        'fields': ('full_name', 'relationship', 'date_of_birth', 'contact_number', 'is_dependent', 'is_emergency_contact'),
        'date_fields': ('date_of_birth',),
        'boolean_fields': ('is_dependent', 'is_emergency_contact'),
    },
    'education': {
        'model': EmployeeEducation,
        'fields': ('institution', 'qualification', 'field_of_study', 'start_date', 'end_date', 'honors', 'verification_status'),
        'date_fields': ('start_date', 'end_date'),
        'boolean_fields': (),
    },
    'previous_employment': {
        'model': EmployeePreviousEmployment,
        'fields': ('employer', 'position_title', 'start_date', 'end_date', 'responsibilities'),
        'date_fields': ('start_date', 'end_date'),
        'boolean_fields': (),
    },
    'qualifications': {
        'model': EmployeeQualification,
        'fields': ('name', 'issuing_organization', 'issue_date', 'expiry_date', 'verification_status'),
        'date_fields': ('issue_date', 'expiry_date'),
        'boolean_fields': (),
    },
}


def _employee_and_hr_membership(request, employee_id):
    if not request.user.is_authenticated:
        return None, JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('manage_employees'):
        return None, JsonResponse({'detail': 'Employee 201 access requires HR employee-management permission.'}, status=403)
    employee = Employee.objects.filter(
        id=employee_id,
        organization_id=membership.organization_id,
    ).first()
    if employee is None:
        return None, JsonResponse({'detail': 'Employee not found.'}, status=404)
    return (employee, membership), None


def _serialize_record(record, fields):
    data = {'id': str(record.id)}
    for field in fields:
        value = getattr(record, field)
        data[field] = value.isoformat() if isinstance(value, date) else value
    data['created_at'] = record.created_at.isoformat()
    data['updated_at'] = record.updated_at.isoformat()
    return data


def _validated_payload(section, raw):
    if not isinstance(raw, dict):
        raise ValueError('The record data must be a JSON object.')
    config = SECTIONS[section]
    unknown = set(raw) - set(config['fields'])
    if unknown:
        raise ValueError('Unsupported fields: ' + ', '.join(sorted(unknown)))
    values = dict(raw)
    for field in config['date_fields']:
        if field in values:
            value = values[field]
            if value in ('', None):
                values[field] = None
            elif not isinstance(value, str) or parse_date(value) is None:
                raise ValueError(f'{field} must use YYYY-MM-DD format.')
    for field in config['boolean_fields']:
        if field in values and not isinstance(values[field], bool):
            raise ValueError(f'{field} must be true or false.')
    return values


def _record_queryset(employee, section, *, lock=False):
    queryset = SECTIONS[section]['model'].objects.filter(employee=employee, is_active=True)
    return queryset.select_for_update() if lock else queryset


def employee_201_page(request, employee_id):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None:
        return redirect('organization-select')
    if not membership.has_permission('manage_employees'):
        from apps.accounts.views import workspace_url_for_user
        return redirect(workspace_url_for_user(request.user))
    employee = Employee.objects.filter(
        id=employee_id,
        organization_id=membership.organization_id,
    ).first()
    if employee is None:
        from django.http import Http404
        raise Http404('Employee not found.')
    from apps.accounts.views import workspace_url_for_user
    return render(request, 'employees/employee_201.html', {
        'employee': employee,
        'workspace_url': workspace_url_for_user(request.user),
    })


@require_http_methods(['GET', 'POST'])
def employee_201_api(request, employee_id):
    context, error = _employee_and_hr_membership(request, employee_id)
    if error:
        return error
    employee, membership = context

    if request.method == 'GET':
        requested = request.GET.get('section')
        if requested and requested not in SECTIONS:
            return JsonResponse({'detail': 'Unknown Employee 201 section.'}, status=400)
        sections = [requested] if requested else list(SECTIONS)
        payload = {
            section: [
                _serialize_record(record, SECTIONS[section]['fields'])
                for record in _record_queryset(employee, section)
            ]
            for section in sections
        }
        return JsonResponse({
            'employee': {
                'id': str(employee.id),
                'employee_number': employee.employee_number,
                'name': f'{employee.first_name} {employee.last_name}',
                'department': employee.department.name if employee.department else None,
                'position': employee.position.title if employee.position else None,
                'status': employee.status,
            },
            'sections': payload,
        })

    try:
        payload = json.loads(request.body or '{}')
        if not isinstance(payload, dict):
            raise ValueError('Request body must be a JSON object.')
        section = payload.get('section')
        if section not in SECTIONS:
            raise ValueError('A valid Employee 201 section is required.')
        values = _validated_payload(section, payload.get('data', {}))
        if not values:
            raise ValueError('At least one record field is required.')
        with transaction.atomic():
            locked_employee = Employee.objects.select_for_update().get(
                id=employee.id,
                organization_id=membership.organization_id,
            )
            record = SECTIONS[section]['model'](employee=locked_employee, **values)
            record.full_clean()
            record.save()
            AuditEvent.objects.create(
                organization=membership.organization,
                actor=request.user,
                action='EMPLOYEE_201_RECORD_CREATED',
                entity_type=record.__class__.__name__,
                entity_id=str(record.id),
                details={'employee_id': str(employee.id), 'section': section},
            )
    except (ValueError, TypeError, ValidationError, json.JSONDecodeError) as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    return JsonResponse({'record': _serialize_record(record, SECTIONS[section]['fields'])}, status=201)


@require_http_methods(['PATCH', 'DELETE'])
def employee_201_record_api(request, employee_id, section, record_id):
    if section not in SECTIONS:
        return JsonResponse({'detail': 'Unknown Employee 201 section.'}, status=404)
    context, error = _employee_and_hr_membership(request, employee_id)
    if error:
        return error
    employee, membership = context

    try:
        with transaction.atomic():
            locked_employee = Employee.objects.select_for_update().get(
                id=employee.id,
                organization_id=membership.organization_id,
            )
            record = _record_queryset(locked_employee, section, lock=True).filter(id=record_id).first()
            if record is None:
                return JsonResponse({'detail': 'Employee 201 record not found.'}, status=404)

            if request.method == 'DELETE':
                record.is_active = False
                record.save(update_fields=('is_active', 'updated_at'))
                action = 'EMPLOYEE_201_RECORD_ARCHIVED'
            else:
                payload = json.loads(request.body or '{}')
                values = _validated_payload(section, payload)
                if not values:
                    raise ValueError('At least one supported field is required.')
                for field, value in values.items():
                    setattr(record, field, value)
                record.full_clean()
                record.save()
                action = 'EMPLOYEE_201_RECORD_UPDATED'

            AuditEvent.objects.create(
                organization=membership.organization,
                actor=request.user,
                action=action,
                entity_type=record.__class__.__name__,
                entity_id=str(record.id),
                details={'employee_id': str(employee.id), 'section': section},
            )
    except (ValueError, TypeError, ValidationError, json.JSONDecodeError) as exc:
        return JsonResponse({'detail': str(exc)}, status=400)

    return JsonResponse({'archived': request.method == 'DELETE', 'record_id': str(record.id)})
