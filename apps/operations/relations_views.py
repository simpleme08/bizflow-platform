import json
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.core.services import record_audit
from apps.employees.models import Employee
from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership
from .models import (
    EmployeeRelationsCase, EmployeeRelationsCaseAccess,
    EmployeeRelationsCaseNote, EmployeeRelationsIntake,
)


def employee_relations_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('manage_employee_relations'):
        return JsonResponse({'detail': 'Confidential employee relations access is not available.'}, status=403)
    return render(request, 'operations/employee_relations.html')


def employee_relations_report_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('report_employee_relations'):
        return JsonResponse({'detail': 'Confidential reporting access is not available.'}, status=403)
    return render(request, 'operations/employee_relations_report.html')


def _bounded_text(value):
    text = str(value).strip()
    if not text or len(text) > 10000:
        raise ValueError('Text is required and must not exceed 10,000 characters.')
    return text


def _case_accessible(case, user):
    return (
        case.opened_by_id == user.id
        or case.case_owner_id == user.id
        or case.access_grants.filter(user_id=user.id).exists()
    )


def _can_add_case_note(case, user):
    return (
        case.opened_by_id == user.id
        or case.case_owner_id == user.id
        or case.access_grants.filter(
            user_id=user.id,
            access_level=EmployeeRelationsCaseAccess.AccessLevel.INVESTIGATOR,
        ).exists()
    )


@require_http_methods(['GET', 'POST'])
def employee_relations_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None:
        return JsonResponse({'detail': 'An active organization membership is required.'}, status=403)
    org = membership.organization
    if request.method == 'GET':
        cases = EmployeeRelationsCase.objects.filter(organization=org).filter(
            Q(opened_by=request.user) | Q(case_owner=request.user) |
            Q(access_grants__user=request.user)
        ).distinct().select_related('employee', 'opened_by', 'case_owner').prefetch_related('notes__author', 'access_grants__user') if membership.has_permission('manage_employee_relations') else EmployeeRelationsCase.objects.none()
        my_reports = EmployeeRelationsIntake.objects.filter(
            employee__user=request.user, organization=org
        ) if membership.has_permission('report_employee_relations') else EmployeeRelationsIntake.objects.none()
        intakes = EmployeeRelationsIntake.objects.filter(
            organization=org
        ).exclude(status=EmployeeRelationsIntake.Status.CONVERTED).select_related(
            'employee', 'acknowledged_by'
        ) if membership.has_permission('manage_employee_relations') else EmployeeRelationsIntake.objects.none()
        return JsonResponse({
            'my_reports': [{
                'id': str(item.id), 'category': item.category, 'priority': item.priority,
                'status': item.status, 'submitted_at': item.submitted_at.isoformat(),
            } for item in my_reports],
            'intakes': [{
                'id': str(item.id), 'employee': str(item.employee), 'category': item.category,
                'priority': item.priority, 'status': item.status, 'summary': item.summary,
                'submitted_at': item.submitted_at.isoformat(),
                'acknowledged_by': item.acknowledged_by.get_username() if item.acknowledged_by else None,
            } for item in intakes],
            'cases': [{
                'id': str(case.id), 'case_number': case.case_number, 'employee': str(case.employee),
                'category': case.category, 'priority': case.priority, 'status': case.status,
                'summary': case.summary, 'opened_at': case.opened_at.isoformat(),
                'is_owner': case.case_owner_id == request.user.id,
                'notes': [{
                    'id': str(note.id), 'author': note.author.get_username(),
                    'body': note.body, 'created_at': note.created_at.isoformat(),
                } for note in case.notes.all()],
                'participants': [{
                    'username': grant.user.get_username(), 'access_level': grant.access_level,
                } for grant in case.access_grants.all()],
            } for case in cases],
        })

    try:
        payload = json.loads(request.body or '{}')
        if not isinstance(payload, dict):
            raise ValueError
        kind = payload.get('kind')

        if kind == 'report':
            if not membership.has_permission('report_employee_relations'):
                return JsonResponse({'detail': 'Confidential reporting access is not available.'}, status=403)
            employee = Employee.objects.filter(user=request.user, organization=org, is_active=True).first()
            if employee is None:
                return JsonResponse({'detail': 'An active employee profile is required to submit a report.'}, status=403)
            intake = EmployeeRelationsIntake(
                organization=org, employee=employee, category=payload['category'],
                priority=payload.get('priority', EmployeeRelationsCase.Priority.NORMAL),
                summary=_bounded_text(payload['summary']), submitted_at=timezone.now(),
            )
            intake.full_clean()
            with transaction.atomic():
                intake.save()
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.intake.submitted', entity=intake,
                             details={'category': intake.category})
            return JsonResponse({'id': str(intake.id), 'status': intake.status}, status=201)

        if kind in {'acknowledge_intake', 'convert_intake', 'create', 'grant_access', 'note', 'status'} and not membership.has_permission('manage_employee_relations'):
            return JsonResponse({'detail': 'Employee relations administrator access is required.'}, status=403)

        if kind == 'acknowledge_intake':
            with transaction.atomic():
                intake = EmployeeRelationsIntake.objects.select_for_update().get(
                    id=payload['intake_id'], organization=org, status=EmployeeRelationsIntake.Status.NEW
                )
                intake.status = EmployeeRelationsIntake.Status.ACKNOWLEDGED
                intake.acknowledged_by = request.user
                intake.acknowledged_at = timezone.now()
                intake.full_clean()
                intake.save()
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.intake.acknowledged', entity=intake,
                             details={'category': intake.category})
            return JsonResponse({'id': str(intake.id), 'status': intake.status})

        if kind == 'convert_intake':
            with transaction.atomic():
                intake = EmployeeRelationsIntake.objects.select_for_update().select_related('employee').get(
                    id=payload['intake_id'], organization=org,
                    status__in=[EmployeeRelationsIntake.Status.NEW, EmployeeRelationsIntake.Status.ACKNOWLEDGED],
                )
                owner_id = payload.get('case_owner_id') or request.user.id
                owner = OrganizationMembership.objects.get(organization=org, user_id=owner_id, is_active=True)
                if not owner.has_permission('manage_employee_relations'):
                    return JsonResponse({'detail': 'The case owner must be an authorized relations administrator.'}, status=400)
                case = EmployeeRelationsCase(
                    organization=org, employee=intake.employee,
                    case_number='ER-' + timezone.localdate().strftime('%Y') + '-' + uuid.uuid4().hex[:8].upper(),
                    category=intake.category, priority=intake.priority, summary=intake.summary,
                    opened_by=request.user, case_owner=owner.user, opened_at=timezone.now(),
                )
                case.full_clean()
                case.save()
                intake.status = EmployeeRelationsIntake.Status.CONVERTED
                intake.converted_case = case
                intake.full_clean()
                intake.save(update_fields=('status', 'converted_case', 'updated_at'))
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.intake.converted', entity=case,
                             details={'case_number': case.case_number})
            return JsonResponse({'case_id': str(case.id), 'case_number': case.case_number}, status=201)

        if kind == 'create':
            employee = Employee.objects.get(id=payload['employee_id'], organization=org, is_active=True)
            owner_id = payload.get('case_owner_id') or request.user.id
            owner = OrganizationMembership.objects.get(organization=org, user_id=owner_id, is_active=True)
            if not owner.has_permission('manage_employee_relations'):
                return JsonResponse({'detail': 'The case owner must be an authorized relations administrator.'}, status=400)
            case = EmployeeRelationsCase(
                organization=org, employee=employee,
                case_number='ER-' + timezone.localdate().strftime('%Y') + '-' + uuid.uuid4().hex[:8].upper(),
                category=payload['category'], priority=payload.get('priority', EmployeeRelationsCase.Priority.NORMAL),
                summary=str(payload['summary']).strip(), opened_by=request.user,
                case_owner=owner.user, opened_at=timezone.now(),
            )
            case.full_clean()
            with transaction.atomic():
                case.save()
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.case.opened', entity=case,
                             details={'case_number': case.case_number, 'category': case.category})
            return JsonResponse({'id': str(case.id), 'case_number': case.case_number}, status=201)

        if kind == 'grant_access':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if case.case_owner_id != request.user.id and case.opened_by_id != request.user.id:
                    return JsonResponse({'detail': 'Only the case opener or owner may grant access.'}, status=403)
                target = OrganizationMembership.objects.get(organization=org, user_id=payload['user_id'], is_active=True)
                if not target.has_permission('manage_employee_relations'):
                    return JsonResponse({'detail': 'Only authorized relations administrators may join a case.'}, status=400)
                grant = EmployeeRelationsCaseAccess(
                    case=case, user=target.user, granted_by=request.user,
                    access_level=payload.get('access_level', EmployeeRelationsCaseAccess.AccessLevel.INVESTIGATOR),
                )
                grant.full_clean()
                grant.save()
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.case.access_granted', entity=case,
                             details={'case_number': case.case_number, 'user_id': str(target.user_id),
                                      'access_level': grant.access_level})
            return JsonResponse({'id': str(grant.id)}, status=201)

        if kind == 'note':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if not _case_accessible(case, request.user):
                    return JsonResponse({'detail': 'You are not assigned to this confidential case.'}, status=404)
                if not _can_add_case_note(case, request.user):
                    return JsonResponse({'detail': 'Observer access is read-only.'}, status=403)
                note = EmployeeRelationsCaseNote(case=case, author=request.user,
                                                 body=_bounded_text(payload['body']), is_private=True)
                note.full_clean()
                note.save()
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.case.note_added', entity=case,
                             details={'case_number': case.case_number})
            return JsonResponse({'id': str(note.id)}, status=201)

        if kind == 'status':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if case.case_owner_id != request.user.id and case.opened_by_id != request.user.id:
                    return JsonResponse({'detail': 'Only the case opener or owner may update case status.'}, status=403)
                allowed = {
                    EmployeeRelationsCase.Status.OPEN: {EmployeeRelationsCase.Status.UNDER_REVIEW, EmployeeRelationsCase.Status.RESOLVED},
                    EmployeeRelationsCase.Status.UNDER_REVIEW: {EmployeeRelationsCase.Status.RESOLVED},
                    EmployeeRelationsCase.Status.RESOLVED: {EmployeeRelationsCase.Status.CLOSED},
                    EmployeeRelationsCase.Status.CLOSED: set(),
                }
                target = payload['status']
                if target not in allowed.get(case.status, set()):
                    return JsonResponse({'detail': 'Invalid employee relations case transition.'}, status=409)
                case.status = target
                if target == EmployeeRelationsCase.Status.CLOSED:
                    case.closed_at = timezone.now()
                case.save(update_fields=('status', 'closed_at', 'updated_at'))
                record_audit(organization=org, actor=request.user,
                             action='employee_relations.case.status_changed', entity=case,
                             details={'case_number': case.case_number, 'status': target})
            return JsonResponse({'id': str(case.id), 'status': case.status})

        return JsonResponse({'detail': 'Unsupported employee relations action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid employee relations data.'}, status=400)
    except (Employee.DoesNotExist, OrganizationMembership.DoesNotExist,
            EmployeeRelationsCase.DoesNotExist, EmployeeRelationsIntake.DoesNotExist):
        return JsonResponse({'detail': 'The requested confidential record was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting case access or record already exists.'}, status=409)
