import json
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.core.services import record_audit
from apps.employees.models import Employee
from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership

from .models import BenefitClaim, BenefitDependent, BenefitEnrollment, BenefitPlan, Candidate, EmployeeGoal, JobApplication, JobOpening, OffboardingClearanceEvidence, OffboardingRecord, PerformanceCycle, PerformanceFeedback, PerformanceImprovementPlan, PerformancePlanCheckIn, PerformanceReview


def _membership(request):
    return current_membership(request)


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
        with transaction.atomic():
            item.save()
            record_audit(organization=membership.organization, actor=request.user, action=f'recruiting.{kind}.created', entity=item)
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError, JobOpening.DoesNotExist, Candidate.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid recruiting data.'}, status=400)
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
        with transaction.atomic():
            item.save()
            record_audit(organization=membership.organization, actor=request.user, action=f'performance.{kind}.created', entity=item)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError, Employee.DoesNotExist, PerformanceCycle.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid performance data.'}, status=400)
    return JsonResponse({'id': str(item.id)}, status=201)


@require_http_methods(['GET', 'POST'])
def benefits_api(request):
    membership, error = _require(request, 'manage_benefits')
    if error:
        return error
    if request.method == 'GET':
        plans = BenefitPlan.objects.filter(organization=membership.organization)
        enrollments = BenefitEnrollment.objects.filter(employee__organization=membership.organization).select_related('employee', 'plan')
        return JsonResponse({'plans': [{'id': str(p.id), 'name': p.name, 'provider': p.provider, 'employee_cost': str(p.employee_cost), 'employer_cost': str(p.employer_cost), 'is_active': p.is_active} for p in plans], 'enrollments': [{'id': str(e.id), 'employee': str(e.employee), 'plan': e.plan.name, 'effective_date': e.effective_date.isoformat(), 'status': e.status} for e in enrollments], 'dependents': [{'id': str(d.id), 'employee': str(d.employee), 'name': d.full_name, 'relationship': d.relationship, 'birth_date': d.birth_date.isoformat() if d.birth_date else None, 'is_active': d.is_active} for d in BenefitDependent.objects.filter(employee__organization=membership.organization).select_related('employee')], 'claims': [{'id': str(c.id), 'employee': str(c.employee), 'plan': c.enrollment.plan.name, 'claim_type': c.claim_type, 'amount': str(c.amount), 'status': c.status, 'submitted_at': c.submitted_at.isoformat(), 'reviewed_by': c.reviewed_by.get_username() if c.reviewed_by else None} for c in BenefitClaim.objects.filter(employee__organization=membership.organization).select_related('employee', 'enrollment__plan', 'reviewed_by')]})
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
        with transaction.atomic():
            item.save()
            record_audit(organization=membership.organization, actor=request.user, action='benefits.created', entity=item)
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError, Employee.DoesNotExist, BenefitPlan.DoesNotExist):
        return JsonResponse({'detail': 'Provide valid benefit data.'}, status=400)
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
def benefits_self_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_self_benefits'):
        return JsonResponse({'detail': 'Employee benefits access is not available.'}, status=403)
    employee = Employee.objects.filter(user=request.user, organization=membership.organization, is_active=True).first()
    if employee is None:
        return JsonResponse({'detail': 'An active employee profile is required.'}, status=403)
    if request.method == 'GET':
        enrollments = BenefitEnrollment.objects.filter(employee=employee).select_related('plan')
        dependents = BenefitDependent.objects.filter(employee=employee)
        claims = BenefitClaim.objects.filter(employee=employee).select_related('enrollment__plan')
        return JsonResponse({
            'enrollments': [{'id': str(e.id), 'plan': e.plan.name, 'effective_date': e.effective_date.isoformat(), 'end_date': e.end_date.isoformat() if e.end_date else None, 'status': e.status} for e in enrollments],
            'dependents': [{'id': str(d.id), 'name': d.full_name, 'relationship': d.relationship, 'birth_date': d.birth_date.isoformat() if d.birth_date else None} for d in dependents],
            'claims': [{'id': str(c.id), 'plan': c.enrollment.plan.name, 'claim_type': c.claim_type, 'amount': str(c.amount), 'status': c.status, 'submitted_at': c.submitted_at.isoformat(), 'decision_note': c.decision_note} for c in claims],
        })
    try:
        payload = json.loads(request.body or '{}')
        if payload.get('kind') == 'dependent':
            item = BenefitDependent(employee=employee, full_name=payload['full_name'].strip(), relationship=payload['relationship'].strip(), birth_date=date.fromisoformat(payload['birth_date']) if payload.get('birth_date') else None)
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=membership.organization, actor=request.user, action='benefits.dependent.created', entity=item)
            return JsonResponse({'id': str(item.id)}, status=201)
        if payload.get('kind') == 'claim':
            enrollment = BenefitEnrollment.objects.get(id=payload['enrollment_id'], employee=employee, status=BenefitEnrollment.Status.ENROLLED)
            today = timezone.localdate()
            if enrollment.effective_date > today or (enrollment.end_date and enrollment.end_date < today):
                return JsonResponse({'detail': 'Claims can only be submitted for an active benefit enrollment.'}, status=409)
            item = BenefitClaim(enrollment=enrollment, employee=employee, claim_type=payload['claim_type'].strip(), amount=payload['amount'], description=payload['description'].strip(), submitted_by=request.user, submitted_at=timezone.now())
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=membership.organization, actor=request.user, action='benefits.claim.submitted', entity=item)
            return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)
        return JsonResponse({'detail': 'Unsupported benefits action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid benefits data.'}, status=400)
    except BenefitEnrollment.DoesNotExist:
        return JsonResponse({'detail': 'The requested benefit enrollment was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting benefits record already exists.'}, status=409)


@require_http_methods(['GET', 'POST'])
def benefit_claim_admin_api(request):
    membership, error = _require(request, 'manage_benefits')
    if error:
        return error
    org = membership.organization
    if request.method == 'GET':
        claims = BenefitClaim.objects.filter(employee__organization=org).select_related('employee', 'enrollment__plan', 'submitted_by', 'reviewed_by')
        return JsonResponse({'claims': [{'id': str(c.id), 'employee': str(c.employee), 'plan': c.enrollment.plan.name, 'claim_type': c.claim_type, 'amount': str(c.amount), 'status': c.status, 'submitted_by': c.submitted_by.get_username(), 'reviewed_by': c.reviewed_by.get_username() if c.reviewed_by else None, 'decision_note': c.decision_note} for c in claims]})
    try:
        payload = json.loads(request.body or '{}')
        if payload.get('kind') == 'decide':
            with transaction.atomic():
                claim = BenefitClaim.objects.select_for_update().get(id=payload['claim_id'], employee__organization=org, status=BenefitClaim.Status.PENDING)
                decision = payload['decision']
                if decision not in (BenefitClaim.Status.APPROVED, BenefitClaim.Status.REJECTED):
                    return JsonResponse({'detail': 'Invalid claim decision.'}, status=400)
                claim.reviewed_by = request.user
                claim.status = decision
                claim.decision_note = str(payload.get('note', '')).strip()
                claim.decided_at = timezone.now()
                claim.full_clean()
                claim.save()
                record_audit(organization=org, actor=request.user, action='benefits.claim.decided', entity=claim, details={'decision': decision})
            return JsonResponse({'id': str(claim.id), 'status': claim.status})
        if payload.get('kind') == 'pay':
            reference = str(payload.get('payment_reference', '')).strip()
            if not reference:
                return JsonResponse({'detail': 'A reconciliation reference is required.'}, status=400)
            with transaction.atomic():
                claim = BenefitClaim.objects.select_for_update().get(id=payload['claim_id'], employee__organization=org, status=BenefitClaim.Status.APPROVED)
                claim.status = BenefitClaim.Status.PAID
                claim.paid_at = timezone.now()
                claim.payment_reference = reference[:120]
                claim.full_clean()
                claim.save(update_fields=('status', 'paid_at', 'payment_reference', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='benefits.claim.payment_recorded', entity=claim, details={'payment_reference': claim.payment_reference})
            return JsonResponse({'id': str(claim.id), 'status': claim.status})
        return JsonResponse({'detail': 'Unsupported claim action.'}, status=400)
    except (KeyError, ValueError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid claim data.'}, status=400)
    except BenefitClaim.DoesNotExist:
        return JsonResponse({'detail': 'The requested benefit claim was not found.'}, status=404)


@require_http_methods(['GET', 'POST'])
def performance_workflows_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None:
        return JsonResponse({'detail': 'Select an active organization to continue.'}, status=403)
    can_manage = membership.has_permission('manage_performance')
    can_self = membership.has_permission('view_self_performance')
    if not (can_manage or can_self):
        return JsonResponse({'detail': 'Performance workflow access is not available.'}, status=403)
    org = membership.organization
    employee = Employee.objects.filter(user=request.user, organization=org, is_active=True).first()
    if request.method == 'GET':
        feedback = PerformanceFeedback.objects.filter(review__employee__organization=org).select_related('review', 'review__employee', 'reviewer')
        plans = PerformanceImprovementPlan.objects.filter(employee__organization=org).select_related('employee', 'owner')
        if not can_manage:
            feedback = feedback.filter(review__employee=employee) if employee else feedback.none()
            plans = plans.filter(employee=employee) if employee else plans.none()
        return JsonResponse({
            'reviews': [{'id': str(r.id), 'cycle': r.cycle.name, 'status': r.status, 'cycle_status': r.cycle.status, 'employee': str(r.employee)} for r in (PerformanceReview.objects.filter(employee__organization=org).select_related('employee', 'cycle') if can_manage else PerformanceReview.objects.filter(employee=employee).select_related('employee', 'cycle') if employee else PerformanceReview.objects.none())],
            'feedback': [{'id': str(f.id), 'review_id': str(f.review_id), 'employee': str(f.review.employee), 'relationship': f.relationship, 'rating': f.rating, 'strengths': f.strengths, 'development_areas': f.development_areas, 'comments': f.comments, 'reviewer': f.reviewer.get_username() if can_manage else None} for f in feedback],
            'plans': [{'id': str(p.id), 'employee_id': str(p.employee_id), 'employee': str(p.employee), 'title': p.title, 'objectives': p.objectives, 'start_date': p.start_date.isoformat(), 'end_date': p.end_date.isoformat(), 'status': p.status, 'owner': p.owner.get_username()} for p in plans],
        })
    try:
        payload = json.loads(request.body or '{}')
        kind = payload.get('kind')
        if kind == 'feedback':
            review = PerformanceReview.objects.get(id=payload['review_id'], employee__organization=org)
            relationship = payload['relationship']
            if review.cycle.status != PerformanceCycle.Status.ACTIVE:
                return JsonResponse({'detail': 'Self-assessments are available only during active review cycles.'}, status=409)
            if relationship == PerformanceFeedback.Relationship.SELF:
                if employee is None or review.employee_id != employee.id:
                    return JsonResponse({'detail': 'You may submit self-feedback only for your own review.'}, status=403)
            elif membership.has_permission('submit_team_performance_feedback'):
                if relationship != PerformanceFeedback.Relationship.MANAGER:
                    return JsonResponse({'detail': 'Managers may submit manager feedback for their direct reports only.'}, status=403)
                try:
                    manager_profile = request.user.employee_profile
                except Employee.DoesNotExist:
                    manager_profile = None
                if manager_profile is None or review.employee.manager_id != manager_profile.id:
                    return JsonResponse({'detail': 'You may submit manager feedback only for your direct reports.'}, status=403)
            elif not can_manage:
                return JsonResponse({'detail': 'Manager or HR feedback submission access is required.'}, status=403)
            item = PerformanceFeedback(review=review, reviewer=request.user, relationship=relationship, rating=int(payload['rating']), strengths=payload.get('strengths', ''), development_areas=payload.get('development_areas', ''), comments=payload.get('comments', ''), submitted_at=timezone.now())
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=org, actor=request.user, action='performance.feedback.submitted', entity=item)
            return JsonResponse({'id': str(item.id)}, status=201)
        if kind == 'pip':
            if not can_manage:
                return JsonResponse({'detail': 'Performance administrator access required.'}, status=403)
            target = Employee.objects.get(id=payload['employee_id'], organization=org, is_active=True)
            cycle = PerformanceCycle.objects.get(id=payload['cycle_id'], organization=org) if payload.get('cycle_id') else None
            item = PerformanceImprovementPlan(employee=target, cycle=cycle, owner=request.user, title=payload['title'].strip(), objectives=payload['objectives'].strip(), start_date=date.fromisoformat(payload['start_date']), end_date=date.fromisoformat(payload['end_date']))
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=org, actor=request.user, action='performance.pip.created', entity=item)
            return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)
        if kind == 'pip_status':
            if not can_manage:
                return JsonResponse({'detail': 'Performance administrator access required.'}, status=403)
            with transaction.atomic():
                item = PerformanceImprovementPlan.objects.select_for_update().get(id=payload['plan_id'], employee__organization=org)
                target = payload['status']
                allowed = {
                    PerformanceImprovementPlan.Status.DRAFT: {PerformanceImprovementPlan.Status.ACTIVE, PerformanceImprovementPlan.Status.CANCELLED},
                    PerformanceImprovementPlan.Status.ACTIVE: {PerformanceImprovementPlan.Status.COMPLETED, PerformanceImprovementPlan.Status.CANCELLED},
                    PerformanceImprovementPlan.Status.COMPLETED: set(),
                    PerformanceImprovementPlan.Status.CANCELLED: set(),
                }
                if target not in allowed[item.status]:
                    return JsonResponse({'detail': 'Invalid improvement plan status transition.'}, status=409)
                item.status = target
                item.save(update_fields=('status', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='performance.pip.status_changed', entity=item, details={'status': target})
            return JsonResponse({'id': str(item.id), 'status': item.status})
        if kind == 'checkin':
            with transaction.atomic():
                item = PerformanceImprovementPlan.objects.select_for_update().get(id=payload['plan_id'], employee__organization=org, status=PerformanceImprovementPlan.Status.ACTIVE)
                if not can_manage and item.employee_id != getattr(employee, 'id', None):
                    return JsonResponse({'detail': 'You may only view your own improvement plan.'}, status=403)
                checkin = PerformancePlanCheckIn(plan=item, reviewer=request.user, check_in_date=date.fromisoformat(payload['check_in_date']), progress=int(payload['progress']), notes=payload['notes'].strip())
                checkin.full_clean()
                checkin.save()
                record_audit(organization=org, actor=request.user, action='performance.pip.checkin_recorded', entity=checkin)
            return JsonResponse({'id': str(checkin.id)}, status=201)
        return JsonResponse({'detail': 'Unsupported performance workflow action.'}, status=400)
    except (KeyError, ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid performance workflow data.'}, status=400)
    except (Employee.DoesNotExist, PerformanceCycle.DoesNotExist, PerformanceReview.DoesNotExist, PerformanceImprovementPlan.DoesNotExist):
        return JsonResponse({'detail': 'The requested performance record was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting performance record already exists.'}, status=409)


def benefits_self_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_self_benefits'):
        return JsonResponse({'detail': 'Employee benefits access is not available.'}, status=403)
    return render(request, 'benefits/self_service.html')


def performance_self_page(request):
    if not request.user.is_authenticated:
        return redirect('login')
    membership = current_membership(request)
    if membership is None or not membership.has_permission('view_self_performance'):
        return JsonResponse({'detail': 'Employee performance access is not available.'}, status=403)
    return render(request, 'performance/self_service.html')
