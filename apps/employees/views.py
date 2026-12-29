import json
import secrets
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.text import slugify

from apps.core.models import AuditEvent
from apps.organization.billing_service import activation_allowed
from apps.organization.context import current_membership
from apps.organization.models import Department, EmploymentType, Organization, OrganizationMembership, Position
from apps.accounts.models import AccountSecurity

from .models import Employee, EmployeeDocument, EmploymentHistory


def _membership_for(request):
    return current_membership(request)


def _employee_payload(employee, private=False):
    data = {
        'id': str(employee.id), 'employee_number': employee.employee_number,
        'name': f'{employee.first_name} {employee.last_name}', 'first_name': employee.first_name, 'last_name': employee.last_name,
        'is_active': employee.is_active, 'status': employee.status,
        'department': employee.department.name if employee.department else None,
        'department_id': str(employee.department_id) if employee.department_id else None,
        'position': employee.position.title if employee.position else None,
        'position_id': str(employee.position_id) if employee.position_id else None,
        'employment_type': employee.employment_type.name if employee.employment_type else None,
        'employment_type_id': str(employee.employment_type_id) if employee.employment_type_id else None,
        'manager': {'id': str(employee.manager.id), 'name': f'{employee.manager.first_name} {employee.manager.last_name}'} if employee.manager else None,
        'manager_id': str(employee.manager_id) if employee.manager_id else None,
        'hire_date': employee.hire_date.isoformat() if employee.hire_date else None,
        'regularization_date': employee.regularization_date.isoformat() if employee.regularization_date else None,
        'separation_date': employee.separation_date.isoformat() if employee.separation_date else None,
        'assignments': [{'shift': a.shift_template.name, 'client': a.client.name if a.client else None, 'site': a.client_site.name if a.client_site else None, 'start_date': a.start_date.isoformat(), 'end_date': a.end_date.isoformat() if a.end_date else None, 'is_primary': a.is_primary} for a in employee.assignments.all()],
    }
    if private:
        membership = employee.user.organization_memberships.filter(organization=employee.organization, is_active=True).first()
        data['account_username'] = employee.user.get_username()
        data['account_role'] = membership.role if membership else OrganizationMembership.Role.EMPLOYEE
        data['account_permissions'] = sorted(OrganizationMembership.ROLE_PERMISSIONS.get(data['account_role'], set()))
        data.update({'birth_date': employee.birth_date.isoformat() if employee.birth_date else None, 'sex': employee.sex, 'personal_email': employee.personal_email, 'work_email': employee.work_email, 'mobile_number': employee.mobile_number, 'address': employee.address, 'emergency_contact_name': employee.emergency_contact_name, 'emergency_contact_phone': employee.emergency_contact_phone})
    return data


def _parse_date(value, field):
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        raise ValueError(f'{field} must use YYYY-MM-DD format.')


def _json_payload(request):
    try:
        payload = json.loads(request.body or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        raise ValueError('Request body must contain valid JSON.')
    if not isinstance(payload, dict):
        raise ValueError('Request body must be a JSON object.')
    return payload


def _organization_relation(model, value, organization, field):
    if value in (None, ''):
        return None
    try:
        return model.objects.get(id=value, organization=organization)
    except (model.DoesNotExist, ValueError, TypeError):
        raise ValidationError({field: 'Select a valid record from your organization.'})


def _employee_form_values(payload, organization, *, partial=False, employee=None):
    allowed = {
        'employee_number', 'first_name', 'last_name', 'work_email', 'personal_email',
        'mobile_number', 'address', 'emergency_contact_name', 'emergency_contact_phone', 'sex',
        'birth_date', 'hire_date', 'department_id', 'position_id',
        'employment_type_id', 'manager_id',
    }
    unknown = set(payload) - allowed
    if unknown:
        raise ValidationError({'fields': f'Unsupported fields: {", ".join(sorted(unknown))}.'})
    if employee is not None and 'employee_number' in payload:
        requested_number = str(payload.get('employee_number') or '').strip()
        if requested_number != employee.employee_number:
            raise ValidationError({
                'employee_number': 'Employee numbers cannot be changed after the employee account is created.'
            })
    values = {}
    text_fields = (
        'first_name', 'last_name', 'work_email', 'personal_email',
        'mobile_number', 'address', 'emergency_contact_name', 'emergency_contact_phone', 'sex',
    )
    for field in text_fields:
        if field in payload or not partial:
            values[field] = str(payload.get(field, getattr(employee, field, '') if employee else '') or '').strip()
    for field in ('birth_date', 'hire_date'):
        if field in payload or not partial:
            values[field] = _parse_date(payload.get(field), field)
    if employee is None:
        values['status'] = Employee.Status.ONBOARDING
    relations = (
        ('department_id', Department, 'department'),
        ('position_id', Position, 'position'),
        ('employment_type_id', EmploymentType, 'employment_type'),
        ('manager_id', Employee, 'manager'),
    )
    for payload_field, model, field in relations:
        if payload_field in payload or not partial:
            relation = _organization_relation(model, payload.get(payload_field), organization, field)
            if model is Employee and relation and employee and relation.id == employee.id:
                raise ValidationError({'manager': 'An employee cannot be their own manager.'})
            values[field] = relation
    return values


def _assignable_employee_roles():
    return {
        OrganizationMembership.Role.EMPLOYEE,
        OrganizationMembership.Role.MANAGER,
        OrganizationMembership.Role.TEAM_LEADER,
        OrganizationMembership.Role.SME,
    }


def _employee_role_options():
    labels = dict(OrganizationMembership.Role.choices)
    return [
        {
            'value': role,
            'label': labels[role],
            'permissions': sorted(
                permission.replace('_', ' ').capitalize()
                for permission in OrganizationMembership.ROLE_PERMISSIONS.get(role, set())
            ),
        }
        for role in sorted(_assignable_employee_roles())
    ]


def _create_employee_account(employee_values, organization, role=OrganizationMembership.Role.EMPLOYEE, temporary_password=None):
    User = get_user_model()
    username_field = User.USERNAME_FIELD
    username_base = slugify(employee_values['employee_number'])[:120] or 'employee'
    username = username_base
    suffix = 1
    while User.objects.filter(**{username_field: username}).exists():
        suffix += 1
        username = f'{username_base[:110]}-{suffix}'
    email = employee_values.get('work_email') or employee_values.get('personal_email') or ''
    user = User.objects.create_user(
        **{username_field: username},
        email=email,
        first_name=employee_values['first_name'],
        last_name=employee_values['last_name'],
        password=temporary_password or secrets.token_urlsafe(48),
    )
    user.is_active = True
    user.save(update_fields=('is_active',))
    AccountSecurity.objects.create(user=user, force_password_change=True)
    OrganizationMembership.objects.create(
        organization=organization,
        user=user,
        role=role,
        is_active=True,
    )
    return user


def employee_directory(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership_for(request)
    if membership is None or not (membership.has_permission('view_employees') or membership.has_permission('manage_employees')):
        return JsonResponse({'detail': 'No active organization membership found.'}, status=403)
    if request.method == 'POST':
        if not membership.has_permission('manage_employees'):
            return JsonResponse({'detail': 'Permission denied.'}, status=403)
        try:
            payload = _json_payload(request)
            role = str(payload.get('role', OrganizationMembership.Role.EMPLOYEE)).upper()
            if role not in _assignable_employee_roles():
                raise ValidationError({'role': 'Select an employee role that your HR account is allowed to assign.'})
            employee_payload = {key: value for key, value in payload.items() if key != 'role'}
            values = _employee_form_values(employee_payload, membership.organization)
            if not values['first_name'] or not values['last_name']:
                raise ValidationError('First name and last name are required.')
            if not values['work_email'] and not values['personal_email']:
                raise ValidationError({'work_email': 'Provide a work or personal email so the employee can set up account access.'})
            User = get_user_model()
            account_email = values['work_email'] or values['personal_email']
            if User.objects.filter(email__iexact=account_email).exists():
                raise ValidationError({'work_email': 'An account already uses this email address. Ask an administrator to review the existing account.'})
            if not activation_allowed(membership.organization):
                raise ValidationError('Your organization cannot add another active employee under its current plan or subscription.')
            initial_password = secrets.token_urlsafe(24) if settings.ENVIRONMENT == 'staging' else None
            with transaction.atomic():
                organization = Organization.objects.select_for_update().get(pk=membership.organization_id)
                sequence = Employee.objects.filter(organization=organization).count() + 1
                organization_code = str(organization.pk).replace('-', '')[:8].upper()
                employee_number = f'EMP-{organization_code}-{sequence:06d}'
                while Employee.objects.filter(employee_number=employee_number).exists():
                    sequence += 1
                    employee_number = f'EMP-{organization_code}-{sequence:06d}'
                values['employee_number'] = employee_number
                user = _create_employee_account(values, organization, role=role, temporary_password=initial_password)
                employee = Employee(user=user, organization=organization, **values)
                employee.is_active = employee.status in {Employee.Status.ONBOARDING, Employee.Status.PROBATIONARY, Employee.Status.REGULAR}
                employee.full_clean()
                employee.save()
                AuditEvent.objects.create(
                    organization=organization,
                    actor=request.user,
                    action='EMPLOYEE_CREATED',
                    entity_type='Employee',
                    entity_id=str(employee.id),
                    details={'employee_number': employee.employee_number, 'status': employee.status},
                )
            response_data = {'employee': _employee_payload(employee, private=True)}
            response = JsonResponse(response_data, status=201)
            if initial_password:
                response_data['initial_password'] = initial_password
                response = JsonResponse(response_data, status=201)
                response['Cache-Control'] = 'no-store'
                response['Pragma'] = 'no-cache'
            return response
        except (ValueError, TypeError, ValidationError) as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return JsonResponse({'detail': detail}, status=400)
        except IntegrityError:
            return JsonResponse({'detail': 'The employee could not be created because a unique account or employee number already exists.'}, status=400)
    if request.method != 'GET':
        return JsonResponse({'detail': 'Method not allowed.'}, status=405)
    employees = Employee.objects.filter(organization=membership.organization, is_active=True).select_related('department', 'position', 'employment_type', 'manager').prefetch_related('assignments__shift_template', 'assignments__client', 'assignments__client_site')
    data = {'employees': [_employee_payload(employee) for employee in employees]}
    if membership.has_permission('manage_employees'):
        organization = membership.organization
        data['options'] = {
            'departments': list(Department.objects.filter(organization=organization).order_by('name').values('id', 'name')),
            'positions': list(Position.objects.filter(organization=organization).order_by('title').values('id', 'title')),
            'employment_types': list(EmploymentType.objects.filter(organization=organization).order_by('name').values('id', 'name')),
            'managers': [
                {'id': str(item.id), 'name': f'{item.first_name} {item.last_name}'}
                for item in Employee.objects.filter(organization=organization, is_active=True).order_by('last_name', 'first_name')
            ],
            'roles': _employee_role_options(),
        }
    return JsonResponse(data)


def employee_manage_api(request, employee_id):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership_for(request)
    if membership is None or not membership.has_permission('manage_employees'):
        return JsonResponse({'detail': 'Permission denied.'}, status=403)
    if request.method not in {'PATCH', 'PUT'}:
        return JsonResponse({'detail': 'Method not allowed.'}, status=405)
    try:
        payload = _json_payload(request)
        with transaction.atomic():
            employee = Employee.objects.select_for_update().filter(id=employee_id, organization=membership.organization).first()
            if employee is None:
                return JsonResponse({'detail': 'Employee not found.'}, status=404)
            values = _employee_form_values(payload, membership.organization, partial=request.method == 'PATCH', employee=employee)
            if 'work_email' in values or 'personal_email' in values:
                account_email = values.get('work_email', employee.work_email) or values.get('personal_email', employee.personal_email)
                if not account_email:
                    raise ValidationError({'work_email': 'Keep at least one work or personal email so the employee can recover account access.'})
                User = get_user_model()
                if User.objects.filter(email__iexact=account_email).exclude(pk=employee.user_id).exists():
                    raise ValidationError({'work_email': 'An account already uses this email address. Ask an administrator to review the existing account.'})
            for field, value in values.items():
                setattr(employee, field, value)
            employee.full_clean()
            employee.save()
            if 'first_name' in values:
                employee.user.first_name = employee.first_name
            if 'last_name' in values:
                employee.user.last_name = employee.last_name
            if 'work_email' in values or 'personal_email' in values:
                employee.user.email = employee.work_email or employee.personal_email
            if any(field in values for field in ('first_name', 'last_name', 'work_email', 'personal_email')):
                employee.user.save(update_fields=('first_name', 'last_name', 'email'))
            AuditEvent.objects.create(
                organization=membership.organization,
                actor=request.user,
                action='EMPLOYEE_UPDATED',
                entity_type='Employee',
                entity_id=str(employee.id),
                details={'updated_fields': sorted(values.keys())},
            )
        return JsonResponse({'employee': _employee_payload(employee, private=True)})
    except (ValueError, TypeError, ValidationError) as exc:
        detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
        return JsonResponse({'detail': detail}, status=400)
    except IntegrityError:
        return JsonResponse({'detail': 'The employee update conflicts with an existing record.'}, status=400)


def employee_profile_api(request, employee_id):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)

    employee = Employee.objects.filter(id=employee_id).select_related('department', 'position', 'employment_type', 'manager').prefetch_related('assignments__shift_template', 'assignments__client', 'assignments__client_site', 'employment_history__department', 'employment_history__position', 'employment_history__employment_type', 'employment_history__manager', 'documents').first()
    if employee is None:
        return JsonResponse({'detail': 'Employee not found.'}, status=404)

    membership = _membership_for(request)
    if membership is None:
        return JsonResponse({'detail': 'No active organization membership found.'}, status=403)
    if membership.organization_id != employee.organization_id:
        return JsonResponse({'detail': 'Employee not found.'}, status=404)

    is_self = employee.user_id == request.user.id
    if is_self and (not employee.is_active or not employee.organization.is_active):
        return JsonResponse({'detail': 'Employee organization or employment access is inactive.'}, status=403)
    if not is_self and not (membership.has_permission('view_employees') or membership.has_permission('manage_employees')):
        return JsonResponse({'detail': 'Permission denied.'}, status=403)

    private = is_self or (membership is not None and membership.organization_id == employee.organization_id and membership.has_permission('manage_employees'))
    # Employee documents and detailed employment history contain sensitive HR data.
    # Self-service users and HR personnel may see them; general directory viewers may not.
    history = [{'id': str(h.id), 'status': h.status, 'effective_date': h.effective_date.isoformat(), 'end_date': h.end_date.isoformat() if h.end_date else None, 'department': h.department.name if h.department else None, 'position': h.position.title if h.position else None, 'employment_type': h.employment_type.name if h.employment_type else None, 'manager': str(h.manager_id) if h.manager_id else None, 'reason': h.reason} for h in employee.employment_history.all()] if private else []
    documents = [{'id': str(d.id), 'type': d.document_type, 'name': d.name, 'issued_date': d.issued_date.isoformat() if d.issued_date else None, 'expiry_date': d.expiry_date.isoformat() if d.expiry_date else None, 'required': d.is_required, 'status': d.status} for d in employee.documents.all()] if private else []
    return JsonResponse({'employee': _employee_payload(employee, private), 'history': history, 'documents': documents})


def employee_lifecycle_api(request, employee_id):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership_for(request)
    if membership is None or not membership.has_permission('manage_employees'):
        return JsonResponse({'detail': 'Permission denied.'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'detail': 'Method not allowed.'}, status=405)
    try:
        payload = request.POST if request.POST else json.loads(request.body or '{}')
        status = str(payload.get('status', '')).upper()
        effective_date = _parse_date(payload.get('effective_date'), 'effective_date') or timezone.localdate()
        end_date = _parse_date(payload.get('end_date'), 'end_date')
        if status not in EmploymentHistory.Status.values:
            raise ValidationError('Invalid employment status.')
        with transaction.atomic():
            employee = Employee.objects.select_for_update().filter(id=employee_id, organization=membership.organization).first()
            if employee is None:
                return JsonResponse({'detail': 'Employee not found.'}, status=404)
            previous_status = employee.status
            activating = status in {EmploymentHistory.Status.ONBOARDING, EmploymentHistory.Status.PROBATIONARY, EmploymentHistory.Status.REGULAR}
            if activating and not employee.is_active and not activation_allowed(membership.organization, excluding_employee_id=employee.id):
                plan = membership.organization.plan_code
                raise ValidationError(f'Employee activation limit reached for {plan} plan.')
            employee.status = status
            if status in {EmploymentHistory.Status.RESIGNED, EmploymentHistory.Status.TERMINATED, EmploymentHistory.Status.SEPARATED}:
                employee.is_active = False
                employee.separation_date = effective_date
            elif activating:
                employee.is_active = True
                if status == EmploymentHistory.Status.REGULAR:
                    employee.regularization_date = effective_date
                if status == EmploymentHistory.Status.ONBOARDING and employee.hire_date is None:
                    employee.hire_date = effective_date
            elif status == EmploymentHistory.Status.SUSPENDED:
                employee.is_active = False
            employee.save()
            # Employee access is scoped to the organization membership. Keep the
            # global user active so memberships in other organizations are unaffected.
            employee_membership = OrganizationMembership.objects.select_for_update().filter(
                organization=employee.organization, user=employee.user
            ).first()
            if employee_membership is not None:
                employee_membership.is_active = activating
                employee_membership.save(update_fields=('is_active', 'updated_at'))
            history = EmploymentHistory(employee=employee, status=status, effective_date=effective_date, end_date=end_date, department=employee.department, position=employee.position, employment_type=employee.employment_type, manager=employee.manager, reason=payload.get('reason', ''))
            history.full_clean()
            history.save()
            AuditEvent.objects.create(organization=employee.organization, actor=request.user, action='EMPLOYEE_LIFECYCLE_CHANGED', entity_type='Employee', entity_id=str(employee.id), details={'status': status, 'previous_status': previous_status, 'effective_date': effective_date.isoformat(), 'reason': history.reason})
    except (ValueError, TypeError, ValidationError, json.JSONDecodeError) as exc:
        return JsonResponse({'detail': str(exc)}, status=400)
    return JsonResponse({'employee': _employee_payload(employee), 'status': status}, status=200)


def employee_directory_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = _membership_for(request)
    if membership is None:
        return redirect('organization-select')
    if not (membership.has_permission('view_employees') or membership.has_permission('manage_employees')):
        from apps.accounts.views import workspace_url_for_user
        return redirect(workspace_url_for_user(request.user))
    from apps.accounts.views import workspace_url_for_user
    return render(request, 'employees/directory.html', {'workspace_url': workspace_url_for_user(request.user), 'can_manage_employees': membership.has_permission('manage_employees')})
