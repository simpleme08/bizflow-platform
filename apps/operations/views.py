import json
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.core.services import record_audit
from apps.employees.models import Employee
from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership
from .models import ApprovalRequest, Announcement, DocumentAcknowledgement, EmployeeDocument, EmployeeRelationsCase, EmployeeRelationsCaseAccess, EmployeeRelationsCaseNote, EmployeeRelationsIntake, ExternalConnector, ProfileChangeRequest, Project, TimesheetEntry


def _membership(request):
    return current_membership(request)


def _access(request, management=False):
    if not request.user.is_authenticated:
        return None, JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None or (management and not membership.has_permission('manage_employees')):
        return None, JsonResponse({'detail': 'Access is not available for this account.'}, status=403)
    return membership, None


def _json(request):
    return json.loads(request.body or '{}')


def _can_approve_timesheets(membership, employee=None):
    """Organization-wide approvers are explicit; managers only approve direct reports."""
    if not membership.is_active or not membership.organization.is_active:
        return False
    if membership.role in {
        OrganizationMembership.Role.OWNER,
        OrganizationMembership.Role.SUPER_USER,
        OrganizationMembership.Role.ADMIN,
        OrganizationMembership.Role.HR,
    }:
        return True
    if membership.role in {OrganizationMembership.Role.MANAGER, OrganizationMembership.Role.TEAM_LEADER}:
        if employee is None:
            return True
        try:
            approver_profile = membership.user.employee_profile
        except Exception:
            return False
        return employee.manager_id == approver_profile.id
    return False


def operations_page(request):
    membership, error = _access(request, management=True)
    if error:
        return redirect('login') if not request.user.is_authenticated else error
    return render(request, 'operations/operations.html')


def employee_hub_page(request):
    membership, error = _access(request)
    if error:
        return redirect('login')
    return render(request, 'operations/employee_hub.html')


@require_http_methods(['GET', 'POST'])
def employee_hub_api(request):
    membership, error = _access(request)
    if error:
        return error
    try:
        employee = request.user.employee_profile
    except AttributeError:
        return JsonResponse({'detail': 'No employee profile is linked to this account.'}, status=404)
    if employee.organization_id != membership.organization_id or not employee.organization.is_active:
        return JsonResponse({'detail': 'Employee organization access is not available.'}, status=403)
    if request.method == 'GET':
        today = timezone.localdate()
        docs = EmployeeDocument.objects.filter(organization=membership.organization, status=EmployeeDocument.Status.PUBLISHED).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today)).order_by('title')
        acknowledged = set(DocumentAcknowledgement.objects.filter(employee=employee, document__in=docs).values_list('document_id', flat=True))
        announcements = Announcement.objects.filter(organization=membership.organization, is_published=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today)).order_by('-published_at')
        return JsonResponse({'documents': [{'id': str(d.id), 'title': d.title, 'category': d.category, 'body': d.body, 'requires_acknowledgement': d.requires_acknowledgement, 'acknowledged': d.id in acknowledged, 'has_file': bool(d.file), 'download_url': reverse('employee-document-file', kwargs={'document_id': d.id}) if d.file else None, 'legacy_attachment_needs_reupload': bool(d.file_url and not d.file)} for d in docs], 'announcements': [{'id': str(a.id), 'title': a.title, 'message': a.message, 'published_at': a.published_at.isoformat() if a.published_at else None} for a in announcements], 'profile': {'first_name': employee.first_name, 'last_name': employee.last_name, 'email': request.user.email}, 'profile_requests': [{'id': str(r.id), 'changes': r.requested_changes, 'status': r.status, 'remarks': r.remarks, 'created_at': r.created_at.isoformat()} for r in employee.profile_change_requests.order_by('-created_at')[:20]], 'projects': [{'id': str(p.id), 'code': str(p.code), 'name': p.name} for p in Project.objects.filter(organization=membership.organization, is_active=True).order_by('code')], 'timesheets': [{'id': str(t.id), 'project': t.project.name, 'date': t.work_date.isoformat(), 'hours': str(t.hours), 'notes': t.notes, 'status': t.status} for t in employee.timesheet_entries.select_related('project').order_by('-work_date')[:30]]})
    try:
        with transaction.atomic():
            payload = _json(request)
            kind = payload['kind']
            if kind == 'profile_change':
                changes = payload['changes']
                allowed = {'first_name', 'last_name', 'email'}
                if not isinstance(changes, dict) or not changes or set(changes) - allowed:
                    raise ValueError
                changes = {key: str(value).strip() for key, value in changes.items() if str(value).strip()}
                if not changes:
                    raise ValueError
                item = ProfileChangeRequest.objects.create(employee=employee, requested_changes=changes)
            elif kind == 'acknowledge_document':
                document = EmployeeDocument.objects.get(id=payload['document_id'], organization=membership.organization, status=EmployeeDocument.Status.PUBLISHED)
                item, _ = DocumentAcknowledgement.objects.get_or_create(document=document, employee=employee)
            elif kind == 'timesheet':
                project = Project.objects.get(id=payload['project_id'], organization=membership.organization, is_active=True)
                hours = Decimal(str(payload['hours']))
                work_date = date.fromisoformat(payload['work_date'])
                if hours <= 0 or hours > 24 or work_date > timezone.localdate():
                    raise ValueError
                item = TimesheetEntry(employee=employee, project=project, work_date=work_date, hours=hours, notes=str(payload.get('notes', '')).strip(), status=TimesheetEntry.Status.SUBMITTED)
                item.full_clean()
                item.save()
            else:
                raise ValueError

            record_audit(organization=membership.organization, actor=request.user, action='employee_hub.submitted', entity=item)
    except (KeyError, ValueError, TypeError, InvalidOperation, json.JSONDecodeError, EmployeeDocument.DoesNotExist, Project.DoesNotExist, ValidationError):
        return JsonResponse({'detail': 'Provide valid employee-service data.'}, status=400)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['GET', 'POST'])
def operations_api(request):
    membership, error = _access(request, management=True)
    if error:
        return error
    org = membership.organization
    if request.method == 'GET':
        approvers = OrganizationMembership.objects.filter(organization=org, is_active=True).select_related('user')
        return JsonResponse({'approvals': [{'id': str(a.id), 'title': a.title, 'category': a.category, 'status': a.status, 'requester': a.requester.get_username(), 'approver': a.approver.get_username() if a.approver else '', 'decision_note': a.decision_note} for a in ApprovalRequest.objects.filter(organization=org).select_related('requester', 'approver').order_by('-created_at')[:50]], 'documents': [{'id': str(d.id), 'title': d.title, 'category': d.category, 'status': d.status, 'required': d.requires_acknowledgement, 'has_file': bool(d.file), 'legacy_attachment_needs_reupload': bool(d.file_url and not d.file)} for d in EmployeeDocument.objects.filter(organization=org).order_by('-created_at')], 'announcements': [{'id': str(a.id), 'title': a.title, 'is_published': a.is_published} for a in Announcement.objects.filter(organization=org).order_by('-created_at')], 'projects': [{'id': str(p.id), 'code': p.code, 'name': p.name, 'billable': p.is_billable} for p in Project.objects.filter(organization=org).order_by('code')], 'connectors': [{'id': str(c.id), 'name': c.name, 'kind': c.kind, 'enabled': c.is_enabled} for c in ExternalConnector.objects.filter(organization=org).order_by('name')], 'profile_requests': [{'id': str(r.id), 'employee': str(r.employee), 'changes': r.requested_changes, 'status': r.status, 'remarks': r.remarks} for r in ProfileChangeRequest.objects.filter(employee__organization=org).select_related('employee').order_by('-created_at')[:50]], 'timesheets': [{'id': str(t.id), 'employee': str(t.employee), 'project': t.project.name, 'date': t.work_date.isoformat(), 'hours': str(t.hours), 'status': t.status} for t in TimesheetEntry.objects.filter(employee__organization=org).select_related('employee', 'project').order_by('-work_date')[:50]], 'approvers': [{'id': str(m.user_id), 'name': m.user.get_username(), 'role': m.role} for m in approvers if m.has_permission('manage_employees')]})
    try:
        with transaction.atomic():
            payload = request.POST if request.content_type and request.content_type.startswith('multipart/form-data') else _json(request)
            kind = payload['kind']
            if kind == 'document':
                status = payload.get('status', EmployeeDocument.Status.DRAFT)
                if status not in EmployeeDocument.Status.values:
                    raise ValueError
                acknowledgement = str(payload.get('requires_acknowledgement', '')).lower() in ('1', 'true', 'on', 'yes')
                item = EmployeeDocument(
                    organization=org,
                    title=str(payload['title']).strip(),
                    category=str(payload.get('category', 'Policy')).strip() or 'Policy',
                    body=str(payload.get('body', '')).strip(),
                    requires_acknowledgement=acknowledgement,
                    status=status,
                )
                uploaded_file = request.FILES.get('file')
                if uploaded_file:
                    item.file = uploaded_file
                item.full_clean()
                item.save()
            elif kind == 'announcement':
                published = bool(payload.get('is_published', True))
                item = Announcement.objects.create(organization=org, title=str(payload['title']).strip(), message=str(payload['message']).strip(), is_published=published, published_at=timezone.now() if published else None)
            elif kind == 'project':
                item = Project.objects.create(organization=org, code=str(payload['code']).strip().upper(), name=str(payload['name']).strip(), is_billable=bool(payload.get('is_billable', False)))
            elif kind == 'connector':
                connector_kind = payload['connector_kind']
                if connector_kind not in ExternalConnector.Kind.values:
                    raise ValueError
                item = ExternalConnector.objects.create(organization=org, name=str(payload['name']).strip(), kind=connector_kind, endpoint=str(payload.get('endpoint', '')).strip(), configuration=payload.get('configuration', {}), is_enabled=False)
            elif kind == 'approval':
                approver_id = payload.get('approver_id')
                approver_membership = (
                    OrganizationMembership.objects.filter(
                        organization=org, user_id=approver_id, is_active=True, user__is_active=True
                    ).first() if approver_id else None
                )
                if approver_id and (approver_membership is None or not approver_membership.has_permission('manage_employees')):
                    raise ValueError
                item = ApprovalRequest.objects.create(organization=org, requester=request.user, approver_id=approver_id, category=str(payload['category']).strip(), title=str(payload['title']).strip(), payload=payload.get('payload', {}))
            else:
                raise ValueError
            if not getattr(item, 'title', getattr(item, 'name', '')).strip():
                raise ValueError

            record_audit(organization=org, actor=request.user, action=f'operations.{kind}.created', entity=item)
    except (KeyError, ValueError, TypeError, IntegrityError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid operations data. Project codes must be unique.'}, status=400)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['POST'])
def approval_decision(request, approval_id):
    membership, error = _access(request, management=True)
    if error:
        return error
    try:
        payload = _json(request)
        if not isinstance(payload, dict):
            raise ValueError
        decision = payload['decision']
        if decision not in ('approve', 'reject'):
            raise ValueError
        with transaction.atomic():
            approval = ApprovalRequest.objects.select_for_update().get(
                id=approval_id,
                organization=membership.organization,
                status=ApprovalRequest.Status.PENDING,
            )
            if approval.requester_id == request.user.id:
                return JsonResponse({'detail': 'You cannot approve or reject your own request.'}, status=403)
            if approval.approver_id and approval.approver_id != request.user.id:
                return JsonResponse({'detail': 'This approval is assigned to another approver.'}, status=403)
            approval.status = ApprovalRequest.Status.APPROVED if decision == 'approve' else ApprovalRequest.Status.REJECTED
            approval.approver = request.user
            approval.decision_note = str(payload.get('note', '')).strip()[:2000]
            approval.decided_at = timezone.now()
            approval.save(update_fields=('status', 'approver', 'decision_note', 'decided_at', 'updated_at'))
            record_audit(
                organization=membership.organization,
                actor=request.user,
                action=f'approval.{decision}d',
                entity=approval,
                details={'status': approval.status},
            )
    except (ApprovalRequest.DoesNotExist, KeyError, ValueError, json.JSONDecodeError):
        return JsonResponse({'detail': 'A valid pending approval and decision are required.'}, status=400)
    return JsonResponse({'id': str(approval.id), 'status': approval.status})


@require_http_methods(['POST'])
def profile_request_decision(request, request_id):
    membership, error = _access(request, management=True)
    if error:
        return error
    try:
        with transaction.atomic():
            item = ProfileChangeRequest.objects.select_for_update().select_related('employee').get(id=request_id, employee__organization=membership.organization, status=ProfileChangeRequest.Status.PENDING)
            payload = _json(request)
            decision = payload['decision']
            if decision not in ('approve', 'reject'):
                raise ValueError
            item.status = ProfileChangeRequest.Status.APPROVED if decision == 'approve' else ProfileChangeRequest.Status.REJECTED
            item.reviewer = request.user
            item.remarks = str(payload.get('note', '')).strip()
            if decision == 'approve':
                changes = item.requested_changes
                for field in ('first_name', 'last_name'):
                    if field in changes:
                        setattr(item.employee, field, str(changes[field]).strip())
                        setattr(item.employee.user, field, str(changes[field]).strip())
                if 'email' in changes:
                    item.employee.user.email = str(changes['email']).strip()
                item.employee.save()
                item.employee.user.save()
            item.save()
            record_audit(organization=membership.organization, actor=request.user, action=f'profile_change.{decision}d', entity=item)
    except (ProfileChangeRequest.DoesNotExist, KeyError, ValueError, json.JSONDecodeError):
        return JsonResponse({'detail': 'A valid pending profile request and decision are required.'}, status=400)
    return JsonResponse({'id': str(item.id), 'status': item.status})


@require_http_methods(['POST'])
def timesheet_decision(request, entry_id):
    membership, error = _access(request)
    if error:
        return error
    if not _can_approve_timesheets(membership):
        return JsonResponse({'detail': 'You do not have permission to approve timesheets.'}, status=403)
    try:
        payload = _json(request)
        decision = payload['decision']
        if decision not in ('approve', 'reject'):
            raise ValueError
        with transaction.atomic():
            item = TimesheetEntry.objects.select_for_update().select_related('employee').get(
                id=entry_id,
                employee__organization=membership.organization,
                status=TimesheetEntry.Status.SUBMITTED,
            )
            if item.employee_id == getattr(getattr(request.user, 'employee_profile', None), 'id', None):
                return JsonResponse({'detail': 'Employees cannot approve their own timesheets.'}, status=403)
            if not _can_approve_timesheets(membership, item.employee):
                return JsonResponse({'detail': 'You may only approve timesheets for your direct reports.'}, status=403)
            item.status = TimesheetEntry.Status.APPROVED if decision == 'approve' else TimesheetEntry.Status.REJECTED
            item.approver = request.user
            item.save(update_fields=('status', 'approver', 'updated_at'))
            record_audit(organization=membership.organization, actor=request.user, action=f'timesheet.{decision}d', entity=item)
    except (TimesheetEntry.DoesNotExist, KeyError, ValueError, json.JSONDecodeError):
        return JsonResponse({'detail': 'A valid submitted timesheet and decision are required.'}, status=400)
    return JsonResponse({'id': str(item.id), 'status': item.status})


def _can_access_relations_case(case, user):
    return (
        case.opened_by_id == user.id
        or case.case_owner_id == user.id
        or case.access_grants.filter(user_id=user.id).exists()
    )


def employee_relations_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = _membership(request)
    if membership is None or not membership.has_permission('manage_employee_relations'):
        return JsonResponse({'detail': 'Confidential employee relations access is not available.'}, status=403)
    return render(request, 'operations/employee_relations.html')


@require_http_methods(['GET', 'POST'])
def employee_relations_api(request):
    membership, error = _access(request)
    if error:
        return error
    org = membership.organization
    if request.method == 'GET':
        cases = EmployeeRelationsCase.objects.filter(organization=org).filter(
            Q(opened_by=request.user) | Q(case_owner=request.user) | Q(access_grants__user=request.user)
        ).distinct().select_related('employee', 'opened_by', 'case_owner').prefetch_related('notes__author', 'access_grants__user')
        my_reports = EmployeeRelationsIntake.objects.filter(employee__user=request.user, organization=org) if membership.has_permission('report_employee_relations') else EmployeeRelationsIntake.objects.none()
        intakes = EmployeeRelationsIntake.objects.filter(organization=org).exclude(status=EmployeeRelationsIntake.Status.CONVERTED).select_related('employee', 'acknowledged_by', 'converted_case') if membership.has_permission('manage_employee_relations') else EmployeeRelationsIntake.objects.none()
        return JsonResponse({'my_reports': [{'id': str(item.id), 'category': item.category, 'priority': item.priority, 'status': item.status, 'submitted_at': item.submitted_at.isoformat()} for item in my_reports], 'intakes': [{'id': str(item.id), 'employee': str(item.employee), 'category': item.category, 'priority': item.priority, 'status': item.status, 'summary': item.summary, 'submitted_at': item.submitted_at.isoformat(), 'acknowledged_by': item.acknowledged_by.get_username() if item.acknowledged_by else None} for item in intakes], 'cases': [{
            'id': str(case.id),
            'case_number': case.case_number,
            'employee': str(case.employee),
            'category': case.category,
            'priority': case.priority,
            'status': case.status,
            'summary': case.summary,
            'opened_at': case.opened_at.isoformat(),
            'is_owner': case.case_owner_id == request.user.id,
            'notes': [{'id': str(note.id), 'author': note.author.get_username(), 'body': note.body, 'created_at': note.created_at.isoformat()} for note in case.notes.all()],
            'participants': [{'username': grant.user.get_username(), 'access_level': grant.access_level} for grant in case.access_grants.all()],
        } for case in cases]})

    try:
        payload = _json(request)
        kind = payload.get('kind')
        if kind == 'report':
            if not membership.has_permission('report_employee_relations'):
                return JsonResponse({'detail': 'Confidential reporting access is not available.'}, status=403)
            employee = Employee.objects.filter(user=request.user, organization=org, is_active=True).first()
            if employee is None:
                return JsonResponse({'detail': 'An active employee profile is required to submit a report.'}, status=403)
            intake = EmployeeRelationsIntake(organization=org, employee=employee, category=payload['category'], priority=payload.get('priority', EmployeeRelationsCase.Priority.NORMAL), summary=str(payload['summary']).strip(), submitted_at=timezone.now())
            intake.full_clean()
            with transaction.atomic():
                intake.save()
                record_audit(organization=org, actor=request.user, action='employee_relations.intake.submitted', entity=intake, details={'category': intake.category})
            return JsonResponse({'id': str(intake.id), 'status': intake.status}, status=201)

        if kind == 'acknowledge_intake':
            if not membership.has_permission('manage_employee_relations'):
                return JsonResponse({'detail': 'Employee relations administrator access is required.'}, status=403)
            with transaction.atomic():
                intake = EmployeeRelationsIntake.objects.select_for_update().get(id=payload['intake_id'], organization=org, status=EmployeeRelationsIntake.Status.NEW)
                intake.status = EmployeeRelationsIntake.Status.ACKNOWLEDGED
                intake.acknowledged_by = request.user
                intake.acknowledged_at = timezone.now()
                intake.full_clean()
                intake.save()
                record_audit(organization=org, actor=request.user, action='employee_relations.intake.acknowledged', entity=intake, details={'category': intake.category})
            return JsonResponse({'id': str(intake.id), 'status': intake.status})

        if kind == 'convert_intake':
            if not membership.has_permission('manage_employee_relations'):
                return JsonResponse({'detail': 'Employee relations administrator access is required.'}, status=403)
            with transaction.atomic():
                intake = EmployeeRelationsIntake.objects.select_for_update().select_related('employee').get(id=payload['intake_id'], organization=org, status__in=[EmployeeRelationsIntake.Status.NEW, EmployeeRelationsIntake.Status.ACKNOWLEDGED])
                owner_id = payload.get('case_owner_id') or request.user.id
                owner_membership = OrganizationMembership.objects.get(organization=org, user_id=owner_id, is_active=True)
                if not owner_membership.has_permission('manage_employee_relations'):
                    return JsonResponse({'detail': 'The case owner must be an authorized employee relations administrator.'}, status=400)
                case = EmployeeRelationsCase(organization=org, employee=intake.employee, case_number='ER-' + timezone.localdate().strftime('%Y') + '-' + uuid.uuid4().hex[:8].upper(), category=intake.category, priority=intake.priority, summary=intake.summary, opened_by=request.user, case_owner=owner_membership.user, opened_at=timezone.now())
                case.full_clean()
                case.save()
                intake.status = EmployeeRelationsIntake.Status.CONVERTED
                intake.converted_case = case
                intake.full_clean()
                intake.save(update_fields=('status', 'converted_case', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='employee_relations.intake.converted', entity=case, details={'case_number': case.case_number})
            return JsonResponse({'case_id': str(case.id), 'case_number': case.case_number}, status=201)

        if kind == 'create':
            if not membership.has_permission('manage_employee_relations'):
                return JsonResponse({'detail': 'Employee relations administrator access is required.'}, status=403)
            employee = Employee.objects.get(id=payload['employee_id'], organization=org, is_active=True)
            owner_id = payload.get('case_owner_id') or request.user.id
            owner_membership = OrganizationMembership.objects.get(organization=org, user_id=owner_id, is_active=True)
            if not owner_membership.has_permission('manage_employee_relations'):
                return JsonResponse({'detail': 'The case owner must be an authorized employee relations administrator.'}, status=400)
            case = EmployeeRelationsCase(
                organization=org,
                employee=employee,
                case_number='ER-' + timezone.localdate().strftime('%Y') + '-' + uuid.uuid4().hex[:8].upper(),
                category=payload['category'],
                priority=payload.get('priority', EmployeeRelationsCase.Priority.NORMAL),
                summary=str(payload['summary']).strip(),
                opened_by=request.user,
                case_owner=owner_membership.user,
                opened_at=timezone.now(),
            )
            case.full_clean()
            with transaction.atomic():
                case.save()
                record_audit(organization=org, actor=request.user, action='employee_relations.case.opened', entity=case, details={'case_number': case.case_number, 'category': case.category})
            return JsonResponse({'id': str(case.id), 'case_number': case.case_number}, status=201)

        if kind == 'grant_access':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if case.case_owner_id != request.user.id and case.opened_by_id != request.user.id:
                    return JsonResponse({'detail': 'Only the case opener or owner may grant access.'}, status=403)
                target = OrganizationMembership.objects.get(organization=org, user_id=payload['user_id'], is_active=True)
                if not target.has_permission('manage_employee_relations'):
                    return JsonResponse({'detail': 'Only authorized employee relations administrators may join a case.'}, status=400)
                grant = EmployeeRelationsCaseAccess(case=case, user=target.user, granted_by=request.user, access_level=payload.get('access_level', EmployeeRelationsCaseAccess.AccessLevel.INVESTIGATOR))
                grant.full_clean()
                grant.save()
                record_audit(organization=org, actor=request.user, action='employee_relations.case.access_granted', entity=case, details={'case_number': case.case_number, 'user_id': str(target.user_id), 'access_level': grant.access_level})
            return JsonResponse({'id': str(grant.id)}, status=201)

        if kind == 'note':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if not _can_access_relations_case(case, request.user):
                    return JsonResponse({'detail': 'You are not assigned to this confidential case.'}, status=404)
                note = EmployeeRelationsCaseNote(case=case, author=request.user, body=str(payload['body']).strip(), is_private=True)
                note.full_clean()
                note.save()
                record_audit(organization=org, actor=request.user, action='employee_relations.case.note_added', entity=case, details={'case_number': case.case_number})
            return JsonResponse({'id': str(note.id)}, status=201)

        if kind == 'status':
            with transaction.atomic():
                case = EmployeeRelationsCase.objects.select_for_update().get(id=payload['case_id'], organization=org)
                if case.case_owner_id != request.user.id and case.opened_by_id != request.user.id:
                    return JsonResponse({'detail': 'Only the case opener or owner may update case status.'}, status=403)
                target = payload['status']
                allowed = {
                    EmployeeRelationsCase.Status.OPEN: {EmployeeRelationsCase.Status.UNDER_REVIEW, EmployeeRelationsCase.Status.RESOLVED},
                    EmployeeRelationsCase.Status.UNDER_REVIEW: {EmployeeRelationsCase.Status.RESOLVED},
                    EmployeeRelationsCase.Status.RESOLVED: {EmployeeRelationsCase.Status.CLOSED},
                    EmployeeRelationsCase.Status.CLOSED: set(),
                }
                if target not in allowed[case.status]:
                    return JsonResponse({'detail': 'Invalid employee relations case transition.'}, status=409)
                case.status = target
                if target == EmployeeRelationsCase.Status.CLOSED:
                    case.closed_at = timezone.now()
                case.save(update_fields=('status', 'closed_at', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='employee_relations.case.status_changed', entity=case, details={'case_number': case.case_number, 'status': target})
            return JsonResponse({'id': str(case.id), 'status': case.status})

        return JsonResponse({'detail': 'Unsupported employee relations action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid employee relations data.'}, status=400)
    except (Employee.DoesNotExist, OrganizationMembership.DoesNotExist, EmployeeRelationsCase.DoesNotExist, EmployeeRelationsIntake.DoesNotExist):
        return JsonResponse({'detail': 'The requested confidential case record was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting case access or record already exists.'}, status=409)


def employee_relations_report_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = _membership(request)
    if membership is None or not membership.has_permission('report_employee_relations'):
        return JsonResponse({'detail': 'Confidential reporting access is not available.'}, status=403)
    return render(request, 'operations/employee_relations_report.html')
