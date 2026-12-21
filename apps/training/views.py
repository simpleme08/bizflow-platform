import json
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.core.services import record_audit
from apps.employees.models import Employee
from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership

from .models import EmployeeCompetency, TrainingCertificate, TrainingCompetency, TrainingCourse, TrainingEnrollment, TrainingSession


def _access(request, permission=None):
    if not request.user.is_authenticated:
        return None, JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = current_membership(request)
    if membership is None:
        return None, JsonResponse({'detail': 'Select an active organization to continue.'}, status=403)
    if permission and not membership.has_permission(permission):
        return None, JsonResponse({'detail': 'You do not have access to this training action.'}, status=403)
    return membership, None


def _employee_for_user(user, organization):
    return Employee.objects.filter(user=user, organization=organization, is_active=True).first()


def _text(payload, field, required=False):
    value = payload.get(field, '')
    if not isinstance(value, str):
        raise ValidationError({field: 'Enter text.'})
    value = value.strip()
    if required and not value:
        raise ValidationError({field: 'This field is required.'})
    return value


def _lock_enrollment_and_session(enrollment_id, organization):
    session_id = TrainingEnrollment.objects.filter(
        id=enrollment_id, session__course__organization=organization
    ).values_list('session_id', flat=True).first()
    if session_id is None:
        raise TrainingEnrollment.DoesNotExist
    session = TrainingSession.objects.select_for_update().select_related('course').get(
        id=session_id, course__organization=organization
    )
    enrollment = TrainingEnrollment.objects.select_for_update().select_related(
        'employee', 'session__course'
    ).get(id=enrollment_id, session_id=session_id, session__course__organization=organization)
    return session, enrollment


def training_page(request):
    membership, error = _access(request)
    if error:
        return redirect('login') if not request.user.is_authenticated else error
    if not (membership.has_permission('manage_training') or membership.has_permission('view_self_training') or membership.has_permission('nominate_training')):
        return JsonResponse({'detail': 'Training access required.'}, status=403)
    return render(request, 'training/training.html', {'active_page': 'training'})


@require_http_methods(['GET', 'POST'])
def training_api(request):
    membership, error = _access(request)
    if error:
        return error
    org = membership.organization

    if request.method == 'GET':
        can_manage = membership.has_permission('manage_training')
        if not (can_manage or membership.has_permission('view_self_training') or membership.has_permission('nominate_training')):
            return JsonResponse({'detail': 'You do not have access to training records.'}, status=403)
        courses = TrainingCourse.objects.filter(organization=org).select_related('instructor').prefetch_related('competencies')
        if not can_manage:
            courses = courses.filter(status=TrainingCourse.Status.PUBLISHED)
        sessions = TrainingSession.objects.filter(course__organization=org).select_related('course').annotate(
            enrolled_count=Count(
                'enrollments',
                filter=Q(enrollments__status__in=[TrainingEnrollment.Status.ENROLLED, TrainingEnrollment.Status.COMPLETED]),
            )
        )
        if not can_manage:
            sessions = sessions.filter(course__status=TrainingCourse.Status.PUBLISHED, status=TrainingSession.Status.SCHEDULED)
        employee = _employee_for_user(request.user, org)
        direct_reports = (
            Employee.objects.filter(organization=org, manager=employee, is_active=True).order_by('last_name', 'first_name')
            if employee and membership.role in (OrganizationMembership.Role.MANAGER, OrganizationMembership.Role.TEAM_LEADER)
            else Employee.objects.none()
        )
        enrollments = TrainingEnrollment.objects.filter(session__course__organization=org).select_related('session', 'session__course', 'employee').prefetch_related('certificate') if can_manage else TrainingEnrollment.objects.filter(employee=employee).select_related('session', 'session__course').prefetch_related('certificate') if employee else TrainingEnrollment.objects.none()
        competency_awards = EmployeeCompetency.objects.filter(employee__organization=org).select_related('employee', 'competency', 'verified_by') if can_manage else EmployeeCompetency.objects.filter(employee=employee).select_related('competency', 'verified_by') if employee else EmployeeCompetency.objects.none()
        nominations = TrainingEnrollment.objects.filter(
            session__course__organization=org, nominated_by__isnull=False
        ).select_related('employee', 'session__course')
        if not can_manage:
            nominations = nominations.filter(nominated_by=request.user)
        return JsonResponse({
            'permissions': {'manage': can_manage, 'nominate': membership.has_permission('nominate_training'), 'self_enroll': membership.has_permission('view_self_training')},
            'direct_reports': [
                {'id': str(e.id), 'employee_number': e.employee_number, 'name': f'{e.first_name} {e.last_name}'.strip()}
                for e in direct_reports
            ],
            'courses': [{'id': str(c.id), 'title': c.title, 'category': c.category, 'description': c.description, 'duration_minutes': c.duration_minutes, 'mandatory': c.mandatory, 'status': c.status, 'competencies': [competency.name for competency in c.competencies.all()], 'instructor': (c.instructor.get_full_name() or c.instructor.get_username()) if c.instructor_id else None} for c in courses],
            'sessions': [{'id': str(s.id), 'course_id': str(s.course_id), 'course': s.course.title, 'starts_at': s.starts_at.isoformat(), 'ends_at': s.ends_at.isoformat(), 'capacity': s.capacity, 'enrolled': s.enrolled_count, 'location': s.location, 'delivery_mode': s.delivery_mode, 'status': s.status} for s in sessions],
            'competencies': [{'id': str(c.id), 'name': c.name, 'description': c.description} for c in TrainingCompetency.objects.filter(organization=org)],
            'competency_awards': [{'employee': str(a.employee) if can_manage else None, 'competency': a.competency.name, 'proficiency': a.get_proficiency_display(), 'verified_at': a.verified_at.isoformat() if a.verified_at else None, 'verified_by': a.verified_by.get_username() if a.verified_by and can_manage else None} for a in competency_awards],
            'nominations': [{'id': str(e.id), 'employee': str(e.employee), 'course': e.session.course.title, 'status': e.status, 'session_id': str(e.session_id)} for e in nominations],
            'my_enrollments': [{
                'id': str(e.id),
                'session_id': str(e.session_id),
                'employee': str(e.employee),
                'course': e.session.course.title,
                'status': e.status,
                'session_status': e.session.status,
                'delivery_mode': e.session.delivery_mode,
                'completed_at': e.completed_at.isoformat() if e.completed_at else None,
                'assessment_score': str(e.assessment_score) if e.assessment_score is not None else None,
                'certificate_number': e.certificate.certificate_number if hasattr(e, 'certificate') else None,
                'certificate_expires_at': e.certificate.expires_at.isoformat() if hasattr(e, 'certificate') and e.certificate.expires_at else None,
            } for e in enrollments],
        })

    try:
        payload = json.loads(request.body or '{}')
        if not isinstance(payload, dict):
            raise ValidationError('Provide a JSON object.')
        kind = payload.get('kind')
        if kind == 'course':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            mandatory = payload.get('mandatory', False)
            if not isinstance(mandatory, bool):
                raise ValidationError({'mandatory': 'Use true or false.'})
            competency_ids = payload.get('competency_ids', [])
            if not isinstance(competency_ids, list) or any(not isinstance(item_id, str) for item_id in competency_ids):
                raise ValidationError({'competency_ids': 'Select valid competencies.'})
            item = TrainingCourse(
                organization=org, title=_text(payload, 'title', required=True), category=_text(payload, 'category'),
                description=_text(payload, 'description'), learning_objectives=_text(payload, 'learning_objectives'),
                duration_minutes=int(payload.get('duration_minutes', 60)), mandatory=mandatory, certificate_valid_days=int(payload['certificate_valid_days']) if payload.get('certificate_valid_days') not in (None, '') else None,
                status=payload.get('status', TrainingCourse.Status.DRAFT), instructor=request.user, created_by=request.user,
            )
            item.full_clean()
            with transaction.atomic():
                item.save()
                if competency_ids:
                    competencies = TrainingCompetency.objects.filter(organization=org, id__in=competency_ids)
                    if competencies.count() != len(set(competency_ids)):
                        raise ValidationError('Select competencies from the active organization only.')
                    item.competencies.set(competencies)
                record_audit(organization=org, actor=request.user, action='training.course.created', entity=item)
            return JsonResponse({'id': str(item.id)}, status=201)

        if kind == 'competency':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            item = TrainingCompetency(organization=org, name=_text(payload, 'name', required=True), description=_text(payload, 'description'))
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=org, actor=request.user, action='training.competency.created', entity=item)
            return JsonResponse({'id': str(item.id)}, status=201)

        if kind == 'session':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            course = TrainingCourse.objects.get(id=payload['course_id'], organization=org)
            item = TrainingSession(
                course=course, starts_at=datetime.fromisoformat(_text(payload, 'starts_at', required=True)),
                ends_at=datetime.fromisoformat(_text(payload, 'ends_at', required=True)), capacity=int(payload['capacity']) if payload.get('capacity') not in (None, '') else None,
                location=_text(payload, 'location'), delivery_mode=payload.get('delivery_mode', 'IN_PERSON'),
                meeting_url=_text(payload, 'meeting_url'), status=payload.get('status', TrainingSession.Status.SCHEDULED),
            )
            if timezone.is_naive(item.starts_at):
                item.starts_at = timezone.make_aware(item.starts_at)
            if timezone.is_naive(item.ends_at):
                item.ends_at = timezone.make_aware(item.ends_at)
            item.full_clean()
            with transaction.atomic():
                item.save()
                record_audit(organization=org, actor=request.user, action='training.session.created', entity=item)
            return JsonResponse({'id': str(item.id)}, status=201)

        if kind in ('enroll', 'nominate'):
            session_id = payload['session_id']
            if kind == 'nominate':
                if not membership.has_permission('nominate_training'):
                    return JsonResponse({'detail': 'Manager nomination access required.'}, status=403)
                employee = Employee.objects.get(id=payload['employee_id'], organization=org, is_active=True)
                try:
                    manager_profile = request.user.employee_profile
                except Employee.DoesNotExist:
                    manager_profile = None
                if membership.role in (OrganizationMembership.Role.MANAGER, OrganizationMembership.Role.TEAM_LEADER):
                    if manager_profile is None or not manager_profile.is_active or manager_profile.organization_id != org.id or employee.manager_id != manager_profile.id:
                        return JsonResponse({'detail': 'You may nominate only your direct reports.'}, status=403)
            else:
                if not membership.has_permission('view_self_training'):
                    return JsonResponse({'detail': 'Employee training access is not available.'}, status=403)
                employee = _employee_for_user(request.user, org)
                if employee is None:
                    return JsonResponse({'detail': 'An active employee profile is required to self-enroll.'}, status=403)

            with transaction.atomic():
                session = TrainingSession.objects.select_for_update().select_related('course').get(
                    id=session_id, course__organization=org, status=TrainingSession.Status.SCHEDULED,
                    course__status=TrainingCourse.Status.PUBLISHED,
                )
                if session.starts_at <= timezone.now():
                    return JsonResponse({'detail': 'This session has already started; new enrolments and nominations are closed.'}, status=409)
                if TrainingEnrollment.objects.filter(session=session, employee=employee).exists():
                    return JsonResponse({'detail': 'This employee already has an enrollment for the session.'}, status=409)
                occupied = session.enrollments.filter(status__in=[TrainingEnrollment.Status.ENROLLED, TrainingEnrollment.Status.COMPLETED]).count()
                status = TrainingEnrollment.Status.NOMINATED if kind == 'nominate' else (
                    TrainingEnrollment.Status.WAITLISTED if session.capacity and occupied >= session.capacity else TrainingEnrollment.Status.ENROLLED
                )
                item = TrainingEnrollment(
                    session=session, employee=employee, nominated_by=request.user if kind == 'nominate' else None,
                    status=status, enrolled_at=timezone.now() if status == TrainingEnrollment.Status.ENROLLED else None,
                )
                item.full_clean()
                item.save()
                record_audit(organization=org, actor=request.user, action=f'training.{kind}d', entity=item)
            return JsonResponse({'id': str(item.id), 'status': item.status}, status=201)

        if kind == 'approve':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            with transaction.atomic():
                session, item = _lock_enrollment_and_session(payload['enrollment_id'], org)
                if item.status != TrainingEnrollment.Status.NOMINATED:
                    return JsonResponse({'detail': 'This nomination is no longer pending.'}, status=409)
                if (
                    session.status != TrainingSession.Status.SCHEDULED
                    or session.course.status != TrainingCourse.Status.PUBLISHED
                    or session.starts_at <= timezone.now()
                ):
                    return JsonResponse({'detail': 'Only upcoming sessions for published courses can be approved.'}, status=409)
                occupied = session.enrollments.filter(status__in=[TrainingEnrollment.Status.ENROLLED, TrainingEnrollment.Status.COMPLETED]).count()
                item.status = TrainingEnrollment.Status.WAITLISTED if session.capacity and occupied >= session.capacity else TrainingEnrollment.Status.ENROLLED
                item.enrolled_at = timezone.now() if item.status == TrainingEnrollment.Status.ENROLLED else None
                item.save(update_fields=('status', 'enrolled_at', 'updated_at'))
                record_audit(organization=org, actor=request.user, action='training.nomination.decided', entity=item, details={'status': item.status})
            return JsonResponse({'id': str(item.id), 'status': item.status})

        if kind == 'cancel':
            with transaction.atomic():
                session, item = _lock_enrollment_and_session(payload['enrollment_id'], org)
                if not membership.has_permission('manage_training') and (not membership.has_permission('view_self_training') or item.employee.user_id != request.user.id):
                    return JsonResponse({'detail': 'You may cancel only your own enrollment.'}, status=403)
                if item.status not in (TrainingEnrollment.Status.ENROLLED, TrainingEnrollment.Status.WAITLISTED, TrainingEnrollment.Status.NOMINATED):
                    return JsonResponse({'detail': 'This enrollment cannot be cancelled.'}, status=409)
                was_enrolled = item.status == TrainingEnrollment.Status.ENROLLED
                item.status = TrainingEnrollment.Status.CANCELLED
                item.save(update_fields=('status', 'updated_at'))
                promoted = None
                if was_enrolled:
                    promoted = TrainingEnrollment.objects.select_for_update().filter(session=session, status=TrainingEnrollment.Status.WAITLISTED).order_by('created_at').first()
                    if promoted:
                        promoted.status = TrainingEnrollment.Status.ENROLLED
                        promoted.enrolled_at = timezone.now()
                        promoted.save(update_fields=('status', 'enrolled_at', 'updated_at'))
                        record_audit(organization=org, actor=request.user, action='training.enrollment.waitlist_promoted', entity=promoted)
                record_audit(organization=org, actor=request.user, action='training.enrollment.cancelled', entity=item)
            return JsonResponse({'id': str(item.id), 'status': item.status, 'promoted_enrollment_id': str(promoted.id) if promoted else None})

        if kind == 'session_status':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            with transaction.atomic():
                session = TrainingSession.objects.select_for_update().get(id=payload['session_id'], course__organization=org)
                target = payload['status']
                if session.status != TrainingSession.Status.SCHEDULED or target not in (TrainingSession.Status.COMPLETED, TrainingSession.Status.CANCELLED):
                    return JsonResponse({'detail': 'This session cannot transition to the requested status.'}, status=409)
                if target == TrainingSession.Status.COMPLETED and session.delivery_mode != 'SELF_PACED' and session.ends_at > timezone.now():
                    return JsonResponse({'detail': 'A scheduled session can be completed only after its end time.'}, status=409)
                session.status = target
                session.save(update_fields=('status', 'updated_at'))
                cancelled_count = 0
                if target == TrainingSession.Status.CANCELLED:
                    active_enrollments = TrainingEnrollment.objects.select_for_update().filter(session=session, status__in=[TrainingEnrollment.Status.NOMINATED, TrainingEnrollment.Status.ENROLLED, TrainingEnrollment.Status.WAITLISTED])
                    cancelled_count = active_enrollments.count()
                    active_enrollments.update(status=TrainingEnrollment.Status.CANCELLED, updated_at=timezone.now())
                record_audit(organization=org, actor=request.user, action='training.session.status_changed', entity=session, details={'status': target, 'cancelled_enrollments': cancelled_count})
            return JsonResponse({'id': str(session.id), 'status': session.status})

        if kind == 'complete':
            if not membership.has_permission('manage_training'):
                return JsonResponse({'detail': 'Training administrator access required.'}, status=403)
            with transaction.atomic():
                session, item = _lock_enrollment_and_session(payload['enrollment_id'], org)
                if item.status != TrainingEnrollment.Status.ENROLLED:
                    return JsonResponse({'detail': 'Only active enrollments can be completed.'}, status=409)
                if session.status == TrainingSession.Status.CANCELLED or (
                    session.status != TrainingSession.Status.COMPLETED and session.delivery_mode != 'SELF_PACED'
                ):
                    return JsonResponse({'detail': 'Complete a non-cancelled session before recording employee completion.'}, status=409)
                item.status = TrainingEnrollment.Status.COMPLETED
                item.completed_at = timezone.now()
                item.attendance_minutes = int(payload.get('attendance_minutes', item.session.course.duration_minutes))
                if payload.get('assessment_score') not in (None, ''):
                    item.assessment_score = Decimal(str(payload['assessment_score']))
                item.feedback = payload.get('feedback', '')
                item.full_clean()
                item.save()
                course_competencies = item.session.course.competencies.filter(organization=org)
                if course_competencies.count() != item.session.course.competencies.count():
                    raise ValidationError('A course competency is not assigned to the active organization.')
                for competency in course_competencies:
                    award = EmployeeCompetency.objects.filter(employee=item.employee, competency=competency).first()
                    if award is None:
                        award = EmployeeCompetency(employee=item.employee, competency=competency, proficiency=EmployeeCompetency.Proficiency.BASIC, verified_by=request.user, verified_at=timezone.now(), source_enrollment=item)
                        award.full_clean()
                        award.save()
                    elif award.proficiency < EmployeeCompetency.Proficiency.BASIC:
                        award.proficiency = EmployeeCompetency.Proficiency.BASIC
                        award.verified_by = request.user
                        award.verified_at = timezone.now()
                        award.source_enrollment = item
                        award.save(update_fields=('proficiency', 'verified_by', 'verified_at', 'source_enrollment', 'updated_at'))
                certificate_number = f'BF-{item.id.hex[:20].upper()}'
                expires_at = timezone.now() + timedelta(days=session.course.certificate_valid_days) if session.course.certificate_valid_days else None
                certificate = TrainingCertificate(enrollment=item, certificate_number=certificate_number, issued_at=timezone.now(), expires_at=expires_at)
                certificate.full_clean()
                certificate.save()
                record_audit(organization=org, actor=request.user, action='training.enrollment.completed', entity=item, details={'certificate_number': certificate_number})
            return JsonResponse({'id': str(item.id), 'status': item.status})

        return JsonResponse({'detail': 'Unsupported training action.'}, status=400)
    except (KeyError, ValueError, TypeError, InvalidOperation, ValidationError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Provide valid training data.'}, status=400)
    except (TrainingCourse.DoesNotExist, TrainingSession.DoesNotExist, Employee.DoesNotExist, TrainingEnrollment.DoesNotExist):
        return JsonResponse({'detail': 'The requested training record was not found.'}, status=404)
    except IntegrityError:
        return JsonResponse({'detail': 'A conflicting training record already exists.'}, status=409)
