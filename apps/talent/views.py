import json
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.core.services import record_audit
from apps.employees.models import Employee, EmploymentHistory
from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership

from .models import ApplicationStageEvent, BenefitEnrollment, BenefitPlan, Candidate, EmployeeGoal, InterviewSchedule, JobApplication, JobOpening, JobRequisitionApproval, OffboardingClearanceEvidence, OffboardingRecord, OfferApproval, PerformanceCycle, PerformanceReview, ProbationReview


def _membership(request):
    return current_membership(request)


def _access(request):
    if not request.user.is_authenticated:
        return None, JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None:
        return None, JsonResponse({'detail': 'Select an active organization to continue.'}, status=403)
    return membership, None


def _require(request, permission):
    if not request.user.is_authenticated:
        return None, JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request)
    if membership is None or not membership.has_permission(permission):
        return None, JsonResponse({'detail': 'You do not have access to this feature.'}, status=403)
    return membership, None


def talent_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = _membership(request)
    if membership is None or not membership.has_permission('manage_employees'):
        return JsonResponse({'detail': 'Talent access required.'}, status=403)
    return render(request, 'talent/talent.html')


@require_http_methods(['GET', 'POST'])
def recruiting_api(request):
    membership, error = _require(request, 'manage_recruiting')
    if error:
        return error
    if request.method == 'GET':
        jobs = JobOpening.objects.filter(organization=membership.organization).select_related('department', 'employment_type')
        candidates = Candidate.objects.filter(organization=membership.organization)
        applications = JobApplication.objects.filter(job__organization=membership.organization).select_related('job', 'candidate')
        return JsonResponse({'jobs': [{'id': str(j.id), 'title': j.title, 'status': j.status, 'department': j.department.name if j.department else None, 'applications': j.applications.count()} for j in jobs], 'candidates': [{'id': str(c.id), 'name': str(c), 'email': c.email, 'source': c.source} for c in candidates], 'applications': [{'id': str(a.id), 'job': a.job.title, 'candidate': str(a.candidate), 'stage': a.stage, 'rating': a.rating} for a in applications]})
    try:
        payload = json.loads(request.body or '{}')
        kind = payload['kind']
        if kind == 'job':
            item = JobOpening(organization=membership.organization, title=payload['title'], description=payload.get('description', ''), location=payload.get('location', ''), status=payload.get('status', JobOpening.Status.DRAFT))
        elif kind == 'candidate':
            item = Candidate(organization=membership.organization, first_name=payload['first_name'], last_name=payload['last_name'], email=payload['email'], phone=payload.get('phone', ''), source=payload.get('source', ''))
        elif kind == 'application':
            job = JobOpening.objects.get(id=payload['job_id'], organization=membership.organization)
            candidate = Candidate.objects.get(id=payload['candidate_id'], organization=membership.organization)
            item = JobApplication(job=job, candidate=candidate, stage=payload.get('stage', JobApplication.Stage.APPLIED))
        else:
            raise ValueError
        item.full_clean()
        item.save()
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError, JobOpening.DoesNotExist, Candidate.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid recruiting data.'}, status=400)
    record_audit(organization=membership.organization, actor=request.user, action=f'recruiting.{kind}.created', entity=item)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['GET', 'POST'])
def performance_api(request):
    membership, error = _require(request, 'manage_performance')
    if error:
        return error
    if request.method == 'GET':
        cycles = PerformanceCycle.objects.filter(organization=membership.organization)
        goals = EmployeeGoal.objects.filter(employee__organization=membership.organization).select_related('employee', 'cycle')
        reviews = PerformanceReview.objects.filter(employee__organization=membership.organization).select_related('employee', 'cycle')
        return JsonResponse({'cycles': [{'id': str(c.id), 'name': c.name, 'start_date': c.start_date.isoformat(), 'end_date': c.end_date.isoformat(), 'status': c.status} for c in cycles], 'goals': [{'id': str(g.id), 'employee': str(g.employee), 'title': g.title, 'progress': g.progress, 'status': g.status} for g in goals], 'reviews': [{'id': str(r.id), 'employee': str(r.employee), 'cycle': r.cycle.name, 'rating': r.rating, 'status': r.status} for r in reviews]})
    try:
        payload = json.loads(request.body or '{}')
        kind = payload['kind']
        if kind == 'cycle':
            item = PerformanceCycle(organization=membership.organization, name=payload['name'], start_date=date.fromisoformat(payload['start_date']), end_date=date.fromisoformat(payload['end_date']), status=payload.get('status', PerformanceCycle.Status.DRAFT))
        elif kind == 'goal':
            employee = Employee.objects.get(id=payload['employee_id'], organization=membership.organization)
            cycle = PerformanceCycle.objects.get(id=payload['cycle_id'], organization=membership.organization) if payload.get('cycle_id') else None
            item = EmployeeGoal(employee=employee, cycle=cycle, title=payload['title'], description=payload.get('description', ''), progress=int(payload.get('progress', 0)), status=payload.get('status', EmployeeGoal.Status.NOT_STARTED))
        elif kind == 'review':
            employee = Employee.objects.get(id=payload['employee_id'], organization=membership.organization)
            cycle = PerformanceCycle.objects.get(id=payload['cycle_id'], organization=membership.organization)
            item = PerformanceReview(cycle=cycle, employee=employee, reviewer=request.user, rating=payload.get('rating'), comments=payload.get('comments', ''), status=payload.get('status', PerformanceReview.Status.DRAFT))
        else:
            raise ValueError
        item.full_clean()
        item.save()
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError, Employee.DoesNotExist, PerformanceCycle.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid performance data.'}, status=400)
    record_audit(organization=membership.organization, actor=request.user, action=f'performance.{kind}.created', entity=item)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['GET', 'POST'])
def benefits_api(request):
    membership, error = _require(request, 'manage_benefits')
    if error:
        return error
    if request.method == 'GET':
        plans = BenefitPlan.objects.filter(organization=membership.organization)
        enrollments = BenefitEnrollment.objects.filter(employee__organization=membership.organization).select_related('employee', 'plan')
        return JsonResponse({'plans': [{'id': str(p.id), 'name': p.name, 'provider': p.provider, 'employee_cost': str(p.employee_cost), 'employer_cost': str(p.employer_cost), 'is_active': p.is_active} for p in plans], 'enrollments': [{'id': str(e.id), 'employee': str(e.employee), 'plan': e.plan.name, 'effective_date': e.effective_date.isoformat(), 'status': e.status} for e in enrollments]})
    try:
        payload = json.loads(request.body or '{}')
        if payload['kind'] == 'plan':
            item = BenefitPlan(organization=membership.organization, name=payload['name'], provider=payload.get('provider', ''), description=payload.get('description', ''), employee_cost=payload.get('employee_cost', 0), employer_cost=payload.get('employer_cost', 0))
        elif payload['kind'] == 'enrollment':
            employee = Employee.objects.get(id=payload['employee_id'], organization=membership.organization)
            plan = BenefitPlan.objects.get(id=payload['plan_id'], organization=membership.organization, is_active=True)
            item = BenefitEnrollment(employee=employee, plan=plan, effective_date=date.fromisoformat(payload['effective_date']))
        else:
            raise ValueError
        item.full_clean()
        item.save()
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError, Employee.DoesNotExist, BenefitPlan.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid benefit data.'}, status=400)
    record_audit(organization=membership.organization, actor=request.user, action='benefits.created', entity=item)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['GET', 'POST'])
def offboarding_api(request):
    membership, error = _require(request, 'manage_offboarding')
    if error:
        return error
    if request.method == 'GET':
        records = OffboardingRecord.objects.filter(
            employee__organization=membership.organization,
        ).select_related('employee').prefetch_related('clearance_evidence')
        return JsonResponse({'records': [{
            'id': str(r.id),
            'employee': str(r.employee),
            'last_working_day': r.last_working_day.isoformat(),
            'reason': r.reason,
            'status': r.status,
            'required_document_types': r.required_document_types or [],
            'required_clearances': r.required_clearances or [],
            'verified_clearances': [{
                'clearance_key': evidence.clearance_key,
                'verified_by': evidence.verified_by.get_username(),
                'verified_at': evidence.verified_at.isoformat(),
                'notes': evidence.notes,
                'evidence_reference': evidence.evidence_reference,
            } for evidence in r.clearance_evidence.all()],
        } for r in records]})
    try:
        payload = json.loads(request.body or '{}')
        employee = Employee.objects.get(id=payload['employee_id'], organization=membership.organization)
        required_documents = payload.get('required_document_types', [])
        required_clearances = payload.get('required_clearances', [])
        if not isinstance(required_documents, list) or not all(isinstance(value, str) and value.strip() for value in required_documents):
            raise ValueError
        if not isinstance(required_clearances, list) or not all(isinstance(value, str) and value.strip() for value in required_clearances):
            raise ValueError
        item = OffboardingRecord(employee=employee, last_working_day=date.fromisoformat(payload['last_working_day']), reason=payload.get('reason', ''), notes=payload.get('notes', ''), required_document_types=required_documents, required_clearances=required_clearances)
        item.full_clean()
        item.save()
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError, Employee.DoesNotExist):
        return JsonResponse({'detail': 'Provide a valid employee and last working day.'}, status=400)
    record_audit(organization=membership.organization, actor=request.user, action='offboarding.created', entity=item)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['POST'])
def offboarding_clearance_evidence(request, record_id):
    membership, error = _require(request, 'manage_offboarding')
    if error:
        return error
    try:
        payload = json.loads(request.body or '{}')
        clearance_key = payload.get('clearance_key')
        notes = payload.get('notes')
        evidence_reference = payload.get('evidence_reference', '')
        if not isinstance(clearance_key, str) or not clearance_key.strip():
            raise ValueError
        if not isinstance(notes, str) or not notes.strip():
            raise ValueError
        if not isinstance(evidence_reference, str) or len(evidence_reference) > 255:
            raise ValueError
        with transaction.atomic():
            item = OffboardingRecord.objects.select_for_update().get(
                id=record_id, employee__organization=membership.organization,
            )
            if item.status == OffboardingRecord.Status.COMPLETED:
                return JsonResponse({'detail': 'Completed offboarding records are immutable.'}, status=409)
            evidence = OffboardingClearanceEvidence(
                offboarding=item,
                clearance_key=clearance_key.strip(),
                verified_by=request.user,
                verified_at=timezone.now(),
                notes=notes.strip(),
                evidence_reference=evidence_reference.strip(),
            )
            evidence.full_clean()
            evidence.save()
            record_audit(
                organization=membership.organization,
                actor=request.user,
                action='offboarding.clearance_verified',
                entity=evidence,
                details={'clearance_key': evidence.clearance_key, 'offboarding_id': str(item.id)},
            )
        return JsonResponse({'id': str(evidence.id), 'clearance_key': evidence.clearance_key, 'verified_at': evidence.verified_at.isoformat()}, status=201)
    except OffboardingRecord.DoesNotExist:
        return JsonResponse({'detail': 'Offboarding record not found.'}, status=404)
    except (KeyError, ValueError, ValidationError, IntegrityError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid evidence for a required clearance.'}, status=400)


@require_http_methods(['PATCH'])
def offboarding_status(request, record_id):
    membership, error = _require(request, 'manage_offboarding')
    if error:
        return error
    try:
        payload = json.loads(request.body or '{}')
        target = payload.get('status')
        if target not in OffboardingRecord.Status.values:
            return JsonResponse({'detail': 'Invalid offboarding status.'}, status=400)
        with transaction.atomic():
            item = OffboardingRecord.objects.select_for_update().get(
                id=record_id, employee__organization=membership.organization,
            )
            allowed_transitions = {
                OffboardingRecord.Status.PLANNED: {OffboardingRecord.Status.IN_PROGRESS},
                OffboardingRecord.Status.IN_PROGRESS: {OffboardingRecord.Status.COMPLETED},
                OffboardingRecord.Status.COMPLETED: set(),
            }
            if target != item.status and target not in allowed_transitions[item.status]:
                return JsonResponse({'detail': 'Invalid offboarding status transition.'}, status=409)

            employee = Employee.objects.select_for_update().get(
                id=item.employee_id, organization=membership.organization,
            )
            membership_revoked = False
            if target == OffboardingRecord.Status.COMPLETED:
                missing_documents = [
                    document_type for document_type in (item.required_document_types or [])
                    if not employee.documents.filter(document_type=document_type, status='ACTIVE').exists()
                ]
                verified_clearances = set(
                    item.clearance_evidence.values_list('clearance_key', flat=True)
                )
                missing_clearances = [
                    name for name in (item.required_clearances or [])
                    if name not in verified_clearances
                ]
                if missing_documents or missing_clearances:
                    return JsonResponse({
                        'detail': 'Offboarding completion is blocked.',
                        'missing_document_types': missing_documents,
                        'missing_clearances': missing_clearances,
                    }, status=409)
                terminal_statuses = {
                    Employee.Status.RESIGNED,
                    Employee.Status.TERMINATED,
                    Employee.Status.SEPARATED,
                }
                if employee.is_active or employee.status not in terminal_statuses:
                    return JsonResponse({
                        'detail': 'Complete the employee separation lifecycle before completing offboarding.',
                    }, status=409)
                if not employee.separation_date or employee.separation_date > item.last_working_day:
                    return JsonResponse({
                        'detail': 'Employee separation date must be set on or before the last working day.',
                    }, status=409)

                # Revoke only this employee's membership in this organization.
                # Do not disable the global user account: it may be linked to other
                # organization memberships or retained for lawful record access.
                employee_membership = OrganizationMembership.objects.select_for_update().filter(
                    organization=membership.organization,
                    user_id=employee.user_id,
                    is_active=True,
                ).first()
                if employee_membership is not None:
                    employee_membership.is_active = False
                    employee_membership.save(update_fields=('is_active', 'updated_at'))
                    membership_revoked = True

            if target != item.status:
                item.status = target
                item.save(update_fields=('status', 'updated_at'))
                record_audit(
                    organization=membership.organization,
                    actor=request.user,
                    action='offboarding.status_changed',
                    entity=item,
                    details={
                        'status': target,
                        'employee_status': employee.status,
                        'employee_membership_revoked': membership_revoked,
                    },
                )
        return JsonResponse({'id': str(item.id), 'status': item.status})
    except OffboardingRecord.DoesNotExist:
        return JsonResponse({'detail': 'Offboarding record not found.'}, status=404)
    except Employee.DoesNotExist:
        return JsonResponse({'detail': 'Employee record not found.'}, status=404)
    except json.JSONDecodeError:
        return JsonResponse({'detail': 'Invalid JSON.'}, status=400)


@require_http_methods(['GET', 'POST'])
def recruiting_workflow_api(request):
    membership, error = _access(request)
    if error:
        return error
    org = membership.organization
    can_manage = membership.has_permission('manage_recruiting')
    can_interview = membership.has_permission('view_interviews')
    if not (can_manage or can_interview):
        return JsonResponse({'detail': 'Recruiting workflow access is not available.'}, status=403)
    if request.method == 'GET':
        interviews = InterviewSchedule.objects.filter(application__job__organization=org).select_related('application__job', 'application__candidate', 'interviewer')
        if not can_manage:
            interviews = interviews.filter(interviewer=request.user)
        offers = OfferApproval.objects.filter(application__job__organization=org).select_related('application__candidate', 'application__job') if can_manage else OfferApproval.objects.none()
        requisitions = JobRequisitionApproval.objects.filter(job__organization=org).select_related('job', 'requested_by', 'approved_by') if can_manage else JobRequisitionApproval.objects.none()
        stages = ApplicationStageEvent.objects.filter(application__job__organization=org).select_related('application', 'changed_by') if can_manage else ApplicationStageEvent.objects.none()
        return JsonResponse({
            'interviewers': [{'id': str(m.user_id), 'username': m.user.get_username()} for m in OrganizationMembership.objects.filter(organization=org, is_active=True).select_related('user') if can_manage],
            'interviews': [{'id': str(i.id), 'application_id': str(i.application_id), 'candidate': str(i.application.candidate), 'job': i.application.job.title, 'interviewer': i.interviewer.get_username(), 'starts_at': i.starts_at.isoformat(), 'ends_at': i.ends_at.isoformat(), 'mode': i.mode, 'status': i.status, 'score': i.score, 'evaluation': i.evaluation} for i in interviews],
            'offers': [{'id': str(o.id), 'application_id': str(o.application_id), 'candidate': str(o.application.candidate), 'job': o.application.job.title, 'salary': str(o.proposed_salary), 'currency': o.currency, 'start_date': o.proposed_start_date.isoformat(), 'status': o.status, 'requested_by': o.requested_by.get_username(), 'decided_by': o.decided_by.get_username() if o.decided_by else None} for o in offers],
            'requisitions': [{'id': str(a.id), 'job_id': str(a.job_id), 'job': a.job.title, 'status': a.status, 'requested_by': a.requested_by.get_username(), 'approved_by': a.approved_by.get_username() if a.approved_by else None} for a in requisitions],
            'stage_history': [{'application_id': str(e.application_id), 'from_stage': e.from_stage, 'to_stage': e.to_stage, 'changed_by': e.changed_by.get_username(), 'note': e.note, 'created_at': e.created_at.isoformat()} for e in stages],
        })
    try:
        payload = json.loads(request.body or '{}')
        kind = payload.get('kind')
        if kind != 'evaluate_interview' and not can_manage:
            return JsonResponse({'detail': 'Recruiting administrator access is required.'}, status=403)
        with transaction.atomic():
            if kind == 'request_requisition':
                job = JobOpening.objects.select_for_update().get(id=payload['job_id'], organization=org, status=JobOpening.Status.DRAFT)
                if JobRequisitionApproval.objects.filter(job=job).exists():
                    return JsonResponse({'detail': 'A requisition approval already exists for this job.'}, status=409)
                item = JobRequisitionApproval(job=job, requested_by=request.user)
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action='recruiting.requisition.requested', entity=item)
                return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)

            if kind == 'decide_requisition':
                item = JobRequisitionApproval.objects.select_for_update().select_related('job').get(id=payload['approval_id'], job__organization=org)
                decision = payload['decision']
                if item.status != JobRequisitionApproval.Status.PENDING or decision not in ('APPROVED', 'REJECTED'):
                    return JsonResponse({'detail': 'This requisition cannot be decided in its current state.'}, status=409)
                item.approved_by = request.user
                item.status = decision
                item.decision_note = str(payload.get('note', '')).strip()
                item.decided_at = timezone.now()
                item.full_clean()
                item.save()
                if decision == 'APPROVED':
                    item.job.status = JobOpening.Status.OPEN
                    item.job.save(update_fields=('status', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='recruiting.requisition.decided', entity=item, details={'decision': decision})
                return JsonResponse({'id': str(item.id), 'status': item.status})

            if kind == 'schedule_interview':
                application = JobApplication.objects.select_for_update().select_related('job').get(id=payload['application_id'], job__organization=org)
                interviewer = OrganizationMembership.objects.get(organization=org, user_id=payload['interviewer_id'], is_active=True).user
                item = InterviewSchedule(application=application, interviewer=interviewer, scheduled_by=request.user, starts_at=timezone.datetime.fromisoformat(payload['starts_at']), ends_at=timezone.datetime.fromisoformat(payload['ends_at']), mode=payload.get('mode', InterviewSchedule.Mode.IN_PERSON), location=payload.get('location', ''), meeting_url=payload.get('meeting_url', ''))
                if timezone.is_naive(item.starts_at):
                    item.starts_at = timezone.make_aware(item.starts_at)
                if timezone.is_naive(item.ends_at):
                    item.ends_at = timezone.make_aware(item.ends_at)
                if application.stage == JobApplication.Stage.SCREENING:
                    previous_stage = application.stage
                    application.stage = JobApplication.Stage.INTERVIEW
                    application.save(update_fields=('stage', 'updated_at'))
                    stage_event = ApplicationStageEvent(application=application, from_stage=previous_stage, to_stage=application.stage, changed_by=request.user, note='Interview scheduled')
                    stage_event.full_clean()
                    stage_event.save()
                elif application.stage != JobApplication.Stage.INTERVIEW:
                    return JsonResponse({'detail': 'An interview can only be scheduled for an application in screening or interview stage.'}, status=409)
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action='recruiting.interview.scheduled', entity=item)
                return JsonResponse({'id': str(item.id)}, status=201)

            if kind == 'evaluate_interview':
                item = InterviewSchedule.objects.select_for_update().select_related('application').get(id=payload['interview_id'], application__job__organization=org)
                if item.interviewer_id != request.user.id:
                    return JsonResponse({'detail': 'Only the assigned interviewer may submit this evaluation.'}, status=403)
                if item.status != InterviewSchedule.Status.SCHEDULED:
                    return JsonResponse({'detail': 'This interview is not awaiting evaluation.'}, status=409)
                item.score = int(payload['score'])
                item.evaluation = str(payload.get('evaluation', '')).strip()
                item.status = InterviewSchedule.Status.COMPLETED
                item.evaluated_at = timezone.now()
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action='recruiting.interview.evaluated', entity=item, details={'score': item.score})
                return JsonResponse({'id': str(item.id), 'status': item.status})

            if kind == 'change_stage':
                item = JobApplication.objects.select_for_update().select_related('job').get(id=payload['application_id'], job__organization=org)
                target = payload['stage']
                allowed = {
                    JobApplication.Stage.APPLIED: {JobApplication.Stage.SCREENING, JobApplication.Stage.REJECTED},
                    JobApplication.Stage.SCREENING: {JobApplication.Stage.INTERVIEW, JobApplication.Stage.REJECTED},
                    JobApplication.Stage.INTERVIEW: {JobApplication.Stage.REJECTED},
                    JobApplication.Stage.OFFER: {JobApplication.Stage.REJECTED},
                    JobApplication.Stage.HIRED: set(),
                    JobApplication.Stage.REJECTED: set(),
                }
                if target not in JobApplication.Stage.values or target not in allowed[item.stage]:
                    return JsonResponse({'detail': 'Invalid application stage transition.'}, status=409)
                previous = item.stage
                item.stage = target
                item.save(update_fields=('stage', 'updated_at'))
                event = ApplicationStageEvent(application=item, from_stage=previous, to_stage=target, changed_by=request.user, note=str(payload.get('note', '')).strip())
                event.full_clean()
                event.save()
                record_audit(organization=org, actor=request.user, action='recruiting.application.stage_changed', entity=item, details={'from': previous, 'to': target})
                return JsonResponse({'id': str(item.id), 'stage': item.stage})

            if kind == 'request_offer':
                application = JobApplication.objects.select_for_update().get(id=payload['application_id'], job__organization=org, stage=JobApplication.Stage.INTERVIEW)
                if OfferApproval.objects.filter(application=application).exists():
                    return JsonResponse({'detail': 'An offer already exists for this application.'}, status=409)
                item = OfferApproval(application=application, proposed_salary=payload['proposed_salary'], currency=payload.get('currency', 'PHP').upper(), proposed_start_date=date.fromisoformat(payload['proposed_start_date']), requested_by=request.user)
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action='recruiting.offer.requested', entity=item)
                return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)

            if kind == 'decide_offer':
                item = OfferApproval.objects.select_for_update().select_related('application').get(id=payload['offer_id'], application__job__organization=org)
                decision = payload['decision']
                if item.status != OfferApproval.Status.PENDING or decision not in ('APPROVED', 'DECLINED'):
                    return JsonResponse({'detail': 'This offer cannot be decided in its current state.'}, status=409)
                item.decided_by = request.user
                item.status = decision
                item.decision_note = str(payload.get('note', '')).strip()
                item.approved_at = timezone.now() if decision == 'APPROVED' else None
                item.full_clean()
                item.save()
                if decision == 'APPROVED':
                    application = item.application
                    previous = application.stage
                    application.stage = JobApplication.Stage.OFFER
                    application.save(update_fields=('stage', 'updated_at'))
                    stage_event = ApplicationStageEvent(application=application, from_stage=previous, to_stage=application.stage, changed_by=request.user, note='Offer approved')
                    stage_event.full_clean()
                    stage_event.save()
                record_audit(organization=org, actor=request.user, action='recruiting.offer.decided', entity=item, details={'decision': decision})
                return JsonResponse({'id': str(item.id), 'status': item.status})

            if kind == 'record_offer_acceptance':
                item = OfferApproval.objects.select_for_update().select_related('application').get(id=payload['offer_id'], application__job__organization=org, status=OfferApproval.Status.APPROVED)
                note = str(payload.get('acceptance_note', '')).strip()
                if not note:
                    return JsonResponse({'detail': 'Record how candidate acceptance was confirmed.'}, status=400)
                item.status = OfferApproval.Status.ACCEPTED
                item.decision_note = (item.decision_note + '\n' + note).strip()
                item.accepted_at = timezone.now()
                item.full_clean()
                item.save(update_fields=('status', 'decision_note', 'accepted_at', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='recruiting.offer.acceptance_recorded', entity=item)
                return JsonResponse({'id': str(item.id), 'status': item.status})

            if kind == 'hire':
                application = JobApplication.objects.select_for_update().select_related('job', 'candidate').get(id=payload['application_id'], job__organization=org, stage=JobApplication.Stage.OFFER)
                if not hasattr(application, 'offer') or application.offer.status != OfferApproval.Status.ACCEPTED:
                    return JsonResponse({'detail': 'A candidate-accepted offer is required before hire conversion.'}, status=409)
                employee = Employee.objects.get(id=payload['employee_id'], organization=org)
                if application.converted_employee_id:
                    return JsonResponse({'detail': 'This application has already been converted.'}, status=409)
                previous = application.stage
                application.stage = JobApplication.Stage.HIRED
                application.converted_employee = employee
                application.full_clean()
                application.save(update_fields=('stage', 'converted_employee', 'updated_at'))
                stage_event = ApplicationStageEvent(application=application, from_stage=previous, to_stage=application.stage, changed_by=request.user, note='Linked to employee record')
                stage_event.full_clean()
                stage_event.save()
                record_audit(organization=org, actor=request.user, action='recruiting.application.hired', entity=application, details={'employee_id': str(employee.id)})
                return JsonResponse({'id': str(application.id), 'employee_id': str(employee.id), 'stage': application.stage})

        return JsonResponse({'detail': 'Unsupported recruiting workflow action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid recruiting workflow data.'}, status=400)
    except (JobOpening.DoesNotExist, JobRequisitionApproval.DoesNotExist, JobApplication.DoesNotExist, InterviewSchedule.DoesNotExist, OfferApproval.DoesNotExist, OrganizationMembership.DoesNotExist, Employee.DoesNotExist):
        return JsonResponse({'detail': 'The requested recruiting record was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting recruiting workflow record already exists.'}, status=409)


@require_http_methods(['GET', 'POST'])
def probation_reviews_api(request):
    membership, error = _require(request, 'manage_employees')
    if error:
        return error
    org = membership.organization
    if request.method == 'GET':
        reviews = ProbationReview.objects.filter(employee__organization=org).select_related('employee', 'reviewer')
        return JsonResponse({'reviews': [{'id': str(r.id), 'employee_id': str(r.employee_id), 'employee': str(r.employee), 'due_date': r.due_date.isoformat(), 'status': r.status, 'reviewer': r.reviewer.get_username(), 'recommendation': r.recommendation, 'next_review_date': r.next_review_date.isoformat() if r.next_review_date else None} for r in reviews]})
    try:
        payload = json.loads(request.body or '{}')
        if payload.get('kind') == 'create':
            employee = Employee.objects.get(id=payload['employee_id'], organization=org, is_active=True, status=Employee.Status.PROBATIONARY)
            if employee.user_id == request.user.id:
                return JsonResponse({'detail': 'Employees cannot create their own probation review.'}, status=403)
            item = ProbationReview(employee=employee, reviewer=request.user, due_date=date.fromisoformat(payload['due_date']))
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=org, actor=request.user, action='employee.probation_review.created', entity=item)
            return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)
        if payload.get('kind') == 'decide':
            with transaction.atomic():
                item = ProbationReview.objects.select_for_update().select_related('employee').get(id=payload['review_id'], employee__organization=org, status=ProbationReview.Status.PENDING)
                if item.employee.user_id == request.user.id:
                    return JsonResponse({'detail': 'Employees cannot decide their own probation review.'}, status=403)
                recommendation = payload['recommendation']
                if recommendation not in ('REGULARIZE', 'EXTEND', 'SEPARATION'):
                    return JsonResponse({'detail': 'Invalid probation recommendation.'}, status=400)
                item.recommendation = recommendation
                item.notes = str(payload.get('notes', '')).strip()
                if not item.notes:
                    return JsonResponse({'detail': 'Review notes are required.'}, status=400)
                item.reviewed_at = timezone.now()
                item.status = ProbationReview.Status.DECIDED
                if recommendation == 'EXTEND':
                    item.next_review_date = date.fromisoformat(payload['next_review_date'])
                    if item.next_review_date <= item.due_date:
                        return JsonResponse({'detail': 'The extension review date must be after the current review date.'}, status=400)
                    next_review = ProbationReview(employee=item.employee, reviewer=request.user, due_date=item.next_review_date)
                    next_review.full_clean()
                    next_review.save()
                elif recommendation == 'REGULARIZE':
                    employee = Employee.objects.select_for_update().get(id=item.employee_id, organization=org)
                    if not employee.is_active or employee.status != Employee.Status.PROBATIONARY:
                        return JsonResponse({'detail': 'Only an active probationary employee can be regularized.'}, status=409)
                    employee.status = Employee.Status.REGULAR
                    employee.regularization_date = date.fromisoformat(payload['effective_date']) if payload.get('effective_date') else timezone.localdate()
                    employee.save(update_fields=('status', 'regularization_date', 'updated_at'))
                    history = EmploymentHistory(employee=employee, status=Employee.Status.REGULAR, effective_date=employee.regularization_date, department=employee.department, position=employee.position, employment_type=employee.employment_type, manager=employee.manager, reason='Probation review regularization')
                    history.full_clean()
                    history.save()
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action='employee.probation_review.decided', entity=item, details={'recommendation': recommendation})
            return JsonResponse({'id': str(item.id), 'status': item.status, 'recommendation': item.recommendation})
        return JsonResponse({'detail': 'Unsupported probation review action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid probation review data.'}, status=400)
    except (Employee.DoesNotExist, ProbationReview.DoesNotExist):
        return JsonResponse({'detail': 'The requested probation review was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting probation review already exists.'}, status=409)


def my_interviews_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_interviews'):
        return JsonResponse({'detail': 'Interview access is not available.'}, status=403)
    return render(request, 'talent/my_interviews.html')
