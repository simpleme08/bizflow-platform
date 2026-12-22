import json
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.organization.context import current_membership
from apps.core.services import record_audit
from apps.core.notifications import queue_notification
from apps.employees.models import Employee

from .models import EmployeeLeaveBalance, LeaveApplication, LeaveType


INELIGIBLE_LEAVE_STATUSES = {
    Employee.Status.SUSPENDED,
    Employee.Status.RESIGNED,
    Employee.Status.TERMINATED,
    Employee.Status.SEPARATED,
}


def _membership(request):
    return current_membership(request)


def _eligible(employee, start_date=None):
    if not employee.is_active or employee.status in INELIGIBLE_LEAVE_STATUSES:
        return False
    if employee.separation_date and start_date and start_date >= employee.separation_date:
        return False
    return True


def leave_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None:
        memberships = request.user.organization_memberships.filter(is_active=True, organization__is_active=True).select_related('organization')
        if memberships.count() == 1:
            membership = memberships.first()
            request.session['active_organization_id'] = str(membership.organization_id)
    if membership is None:
        return redirect('organization-select')
    if not membership.has_permission('approve_leave') and not membership.has_permission('submit_leave'):
        return JsonResponse({'detail': 'Leave access is not available for this account.'}, status=403)
    from apps.accounts.views import workspace_url_for_user
    return render(request, 'leave/leave.html', {'workspace_url': workspace_url_for_user(request)})


@require_http_methods(['GET', 'POST'])
def my_leave_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None:
        return JsonResponse({'detail': 'No active organization membership found.'}, status=403)
    try:
        employee = request.user.employee_profile
    except (AttributeError, Employee.DoesNotExist):
        return JsonResponse({'detail': 'No employee profile is linked to this account.'}, status=404)
    if employee.organization_id != membership.organization_id or not employee.organization.is_active:
        return JsonResponse({'detail': 'Employee organization access is not available.'}, status=403)
    current_year = timezone.localdate().year
    if request.method == 'GET':
        balances = {balance.leave_type_id: balance for balance in employee.leave_balances.filter(year=current_year).select_related('leave_type')}
        leave_types = LeaveType.objects.filter(is_active=True).order_by('name')
        return JsonResponse({'year': current_year, 'leave_types': [{'id': str(item.id), 'name': item.name, 'code': item.code, 'is_paid': item.is_paid} for item in leave_types], 'balances': [{'leave_type_id': str(item.id), 'leave_type': item.name, 'credits': str(balances[item.id].credits if item.id in balances else item.annual_credits), 'used': str(balances[item.id].used if item.id in balances else Decimal('0.00')), 'remaining': str(balances[item.id].remaining if item.id in balances else item.annual_credits)} for item in leave_types], 'applications': [{'id': str(application.id), 'leave_type': application.leave_type.name, 'start_date': application.start_date.isoformat(), 'end_date': application.end_date.isoformat(), 'total_days': str(application.total_days), 'reason': application.reason, 'status': application.status, 'remarks': application.remarks} for application in employee.leave_applications.select_related('leave_type').order_by('-created_at')]})
    if not _eligible(employee):
        return JsonResponse({'detail': 'Your current employment status is not eligible for new leave requests.'}, status=409)
    try:
        payload = json.loads(request.body or '{}')
        leave_type = LeaveType.objects.get(id=payload['leave_type_id'], is_active=True)
        start_date = date.fromisoformat(payload['start_date'])
        end_date = date.fromisoformat(payload['end_date'])
        if end_date < start_date:
            raise ValueError
        if start_date.year != end_date.year:
            return JsonResponse({'detail': 'Leave requests cannot cross calendar years; submit separate requests for each year.'}, status=400)
        if not _eligible(employee, start_date) or (employee.separation_date and end_date >= employee.separation_date):
            return JsonResponse({'detail': 'Leave dates must fall within the employee active employment period.'}, status=409)
        total_days = Decimal((end_date - start_date).days + 1)
        with transaction.atomic():
            employee = Employee.objects.select_for_update().get(pk=employee.pk, organization=membership.organization)
            balance, _ = EmployeeLeaveBalance.objects.get_or_create(employee=employee, leave_type=leave_type, year=start_date.year, defaults={'credits': leave_type.annual_credits})
            balance = EmployeeLeaveBalance.objects.select_for_update().get(pk=balance.pk)
            overlapping = LeaveApplication.objects.filter(
                employee=employee,
                status__in=(LeaveApplication.Status.PENDING, LeaveApplication.Status.APPROVED),
                start_date__lte=end_date,
                end_date__gte=start_date,
            ).exists()
            if overlapping:
                return JsonResponse({'detail': 'You already have a pending or approved leave request overlapping these dates.'}, status=409)
            pending_days = sum(
                LeaveApplication.objects.filter(
                    employee=employee,
                    leave_type=leave_type,
                    start_date__year=start_date.year,
                    status=LeaveApplication.Status.PENDING,
                ).values_list('total_days', flat=True),
                Decimal('0.00'),
            )
            if balance.remaining - pending_days < total_days:
                return JsonResponse({'detail': 'Insufficient leave balance after accounting for pending requests.'}, status=400)
            application = LeaveApplication.objects.create(
                employee=employee,
                leave_type=leave_type,
                start_date=start_date,
                end_date=end_date,
                total_days=total_days,
                reason=payload.get('reason', ''),
            )
            record_audit(
                organization=employee.organization,
                actor=request.user,
                action='leave.submitted',
                entity=application,
            )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, LeaveType.DoesNotExist):
        return JsonResponse({'detail': 'Provide a valid leave type and date range.'}, status=400)
    return JsonResponse({'id': str(application.id), 'status': application.status, 'total_days': str(application.total_days)}, status=201)


@require_http_methods(['GET', 'POST'])
def leave_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None:
        return JsonResponse({'detail': 'No active organization membership found.'}, status=403)
    if request.method == 'GET':
        if not membership.has_permission('approve_leave'):
            return JsonResponse({'detail': 'Leave management permission is required.'}, status=403)
        applications = LeaveApplication.objects.filter(employee__organization=membership.organization).select_related('employee', 'leave_type').order_by('-created_at')
        return JsonResponse({'applications': [{'id': str(application.id), 'employee': f'{application.employee.first_name} {application.employee.last_name}', 'leave_type': application.leave_type.name, 'start_date': application.start_date.isoformat(), 'end_date': application.end_date.isoformat(), 'total_days': str(application.total_days), 'status': application.status} for application in applications]})
    if not membership.has_permission('submit_leave'):
        return JsonResponse({'detail': 'Leave submission permission is required.'}, status=403)
    try:
        payload = json.loads(request.body)
        employee = request.user.employee_profile
        if employee.organization_id != membership.organization_id or not employee.organization.is_active:
            return JsonResponse({'detail': 'Employee organization access is not available.'}, status=403)
        if not _eligible(employee):
            return JsonResponse({'detail': 'Your current employment status is not eligible for new leave requests.'}, status=409)
        leave_type = LeaveType.objects.get(id=payload['leave_type_id'], is_active=True)
        start_date = date.fromisoformat(payload['start_date'])
        end_date = date.fromisoformat(payload['end_date'])
        if end_date < start_date:
            raise ValueError
        if start_date.year != end_date.year:
            return JsonResponse({'detail': 'Leave requests cannot cross calendar years; submit separate requests for each year.'}, status=400)
        if not _eligible(employee, start_date) or (employee.separation_date and end_date >= employee.separation_date):
            raise ValueError
        total_days = Decimal((end_date - start_date).days + 1)
        with transaction.atomic():
            employee = Employee.objects.select_for_update().get(pk=employee.pk, organization=membership.organization)
            balance, _ = EmployeeLeaveBalance.objects.get_or_create(employee=employee, leave_type=leave_type, year=start_date.year, defaults={'credits': leave_type.annual_credits})
            balance = EmployeeLeaveBalance.objects.select_for_update().get(pk=balance.pk)
            overlapping = LeaveApplication.objects.filter(
                employee=employee,
                status__in=(LeaveApplication.Status.PENDING, LeaveApplication.Status.APPROVED),
                start_date__lte=end_date,
                end_date__gte=start_date,
            ).exists()
            if overlapping:
                return JsonResponse({'detail': 'You already have a pending or approved leave request overlapping these dates.'}, status=409)
            pending_days = sum(
                LeaveApplication.objects.filter(
                    employee=employee,
                    leave_type=leave_type,
                    start_date__year=start_date.year,
                    status=LeaveApplication.Status.PENDING,
                ).values_list('total_days', flat=True),
                Decimal('0.00'),
            )
            if balance.remaining - pending_days < total_days:
                return JsonResponse({'detail': 'Insufficient leave balance after accounting for pending requests.'}, status=400)
            application = LeaveApplication.objects.create(
                employee=employee,
                leave_type=leave_type,
                start_date=start_date,
                end_date=end_date,
                total_days=total_days,
                reason=payload.get('reason', ''),
            )
            record_audit(
                organization=employee.organization,
                actor=request.user,
                action='leave.submitted',
                entity=application,
            )
    except (KeyError, TypeError, ValueError, LeaveType.DoesNotExist, AttributeError, Employee.DoesNotExist, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide a valid leave type, date range, and employee profile.'}, status=400)
    return JsonResponse({'id': str(application.id), 'status': application.status, 'total_days': str(application.total_days)}, status=201)


@require_http_methods(['POST'])
def leave_decision(request, application_id):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None or not membership.has_permission('approve_leave'):
        return JsonResponse({'detail': 'Leave approval permission is required.'}, status=403)

    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'detail': 'Invalid JSON.'}, status=400)

    decision = payload.get('decision')
    if decision not in {'approve', 'reject'}:
        return JsonResponse({'detail': 'Decision must be approve or reject.'}, status=400)

    # Managers and team leaders may act only on their own direct reports.
    # HR, administrators and executive/owner roles retain organization-wide
    # authority. No approver may approve or reject their own employee request.
    organization_wide_roles = {
        membership.Role.OWNER,
        membership.Role.SUPER_USER,
        membership.Role.CEO,
        membership.Role.HR,
        membership.Role.ADMIN,
    }

    try:
        with transaction.atomic():
            application = (
                LeaveApplication.objects.select_related('employee', 'leave_type')
                .get(id=application_id, employee__organization=membership.organization)
            )
            # Serialize all leave submissions and approvals for this employee.
            # Lock the employee before the application to prevent concurrent
            # overlapping requests from both passing the conflict check.
            Employee.objects.select_for_update().get(
                pk=application.employee_id,
                organization=membership.organization,
            )
            application = (
                LeaveApplication.objects.select_for_update()
                .select_related('employee', 'leave_type')
                .get(id=application_id, employee__organization=membership.organization)
            )

            if application.status != LeaveApplication.Status.PENDING:
                return JsonResponse({'detail': 'Only pending leave requests can be decided.'}, status=409)

            if application.employee.user_id == request.user.id:
                return JsonResponse({'detail': 'You cannot approve or reject your own leave request.'}, status=403)

            if membership.role not in organization_wide_roles:
                if membership.role not in {membership.Role.MANAGER, membership.Role.TEAM_LEADER}:
                    return JsonResponse({'detail': 'This role cannot approve leave requests.'}, status=403)
                try:
                    approver_employee = request.user.employee_profile
                except Employee.DoesNotExist:
                    return JsonResponse({'detail': 'A linked manager employee profile is required to approve direct reports.'}, status=403)
                if application.employee.manager_id != approver_employee.id:
                    return JsonResponse({'detail': 'Managers and team leaders may only decide leave requests for their direct reports.'}, status=403)

            if decision == 'approve':
                if not _eligible(application.employee, application.start_date) or (application.employee.separation_date and application.end_date >= application.employee.separation_date):
                    return JsonResponse({'detail': 'Leave cannot be approved outside the employee active employment period.'}, status=409)
                application.approve(request.user)
                record_audit(organization=membership.organization, actor=request.user, action='leave.approved', entity=application)
                queue_notification(organization=membership.organization, recipient=application.employee.user, event='leave.approved', subject='Leave request approved', body=f'Your {application.leave_type.name} leave from {application.start_date} to {application.end_date} was approved.')
            else:
                application.reject(request.user, payload.get('remarks', ''))
                record_audit(organization=membership.organization, actor=request.user, action='leave.rejected', entity=application)
                queue_notification(organization=membership.organization, recipient=application.employee.user, event='leave.rejected', subject='Leave request update', body=f'Your {application.leave_type.name} leave request was rejected. {application.remarks}')
    except LeaveApplication.DoesNotExist:
        return JsonResponse({'detail': 'Leave application was not found.'}, status=404)
    except ValidationError as error:
        return JsonResponse({'detail': error.messages[0]}, status=400)

    return JsonResponse({'id': str(application.id), 'status': application.status})
