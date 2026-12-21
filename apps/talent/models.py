from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import BaseModel


class JobOpening(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        OPEN = 'OPEN', 'Open'
        CLOSED = 'CLOSED', 'Closed'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='job_openings')
    title = models.CharField(max_length=150)
    department = models.ForeignKey('organization.Department', null=True, blank=True, on_delete=models.SET_NULL, related_name='job_openings')
    description = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    employment_type = models.ForeignKey('organization.EmploymentType', null=True, blank=True, on_delete=models.SET_NULL, related_name='job_openings')
    hiring_manager = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='managed_job_openings')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    target_start_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at',)


class Candidate(BaseModel):
    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='candidates')
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    source = models.CharField(max_length=80, blank=True)
    resume_url = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'email'), name='unique_candidate_email_per_org')]
        ordering = ('last_name', 'first_name')

    def __str__(self):
        return f'{self.first_name} {self.last_name}'


class JobApplication(BaseModel):
    class Stage(models.TextChoices):
        APPLIED = 'APPLIED', 'Applied'
        SCREENING = 'SCREENING', 'Screening'
        INTERVIEW = 'INTERVIEW', 'Interview'
        OFFER = 'OFFER', 'Offer'
        HIRED = 'HIRED', 'Hired'
        REJECTED = 'REJECTED', 'Rejected'

    job = models.ForeignKey(JobOpening, on_delete=models.CASCADE, related_name='applications')
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name='applications')
    stage = models.CharField(max_length=16, choices=Stage.choices, default=Stage.APPLIED)
    applied_at = models.DateTimeField(auto_now_add=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    converted_employee = models.OneToOneField('employees.Employee', null=True, blank=True, on_delete=models.PROTECT, related_name='hired_application')

    class Meta:
        constraints = [models.UniqueConstraint(fields=('job', 'candidate'), name='unique_job_candidate_application')]

    def clean(self):
        super().clean()
        if self.job_id and self.candidate_id and self.job.organization_id != self.candidate.organization_id:
            raise ValidationError('The job and candidate must belong to the same organization.')
        if self.converted_employee_id and self.job_id and self.converted_employee.organization_id != self.job.organization_id:
            raise ValidationError('The hired employee must belong to the job organization.')
        if self.stage == self.Stage.HIRED and not self.converted_employee_id:
            raise ValidationError({'converted_employee': 'A hired application must link to an employee record.'})


class PerformanceCycle(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        ACTIVE = 'ACTIVE', 'Active'
        CLOSED = 'CLOSED', 'Closed'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='performance_cycles')
    name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        ordering = ('-start_date',)


class EmployeeGoal(BaseModel):
    class Status(models.TextChoices):
        NOT_STARTED = 'NOT_STARTED', 'Not started'
        ON_TRACK = 'ON_TRACK', 'On track'
        AT_RISK = 'AT_RISK', 'At risk'
        COMPLETED = 'COMPLETED', 'Completed'

    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='goals')
    cycle = models.ForeignKey(PerformanceCycle, null=True, blank=True, on_delete=models.SET_NULL, related_name='goals')
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    due_date = models.DateField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NOT_STARTED)

    def clean(self):
        super().clean()
        if self.cycle_id and self.employee_id and self.cycle.organization_id != self.employee.organization_id:
            raise ValidationError('The performance cycle and employee must belong to the same organization.')
        if self.progress > 100:
            raise ValidationError({'progress': 'Goal progress cannot exceed 100 percent.'})


class PerformanceReview(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SUBMITTED = 'SUBMITTED', 'Submitted'
        ACKNOWLEDGED = 'ACKNOWLEDGED', 'Acknowledged'

    cycle = models.ForeignKey(PerformanceCycle, on_delete=models.CASCADE, related_name='reviews')
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='performance_reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='submitted_reviews')
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    strengths = models.TextField(blank=True)
    development_areas = models.TextField(blank=True)
    comments = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('cycle', 'employee'), name='unique_cycle_employee_review')]

    def clean(self):
        super().clean()
        if self.cycle_id and self.employee_id and self.cycle.organization_id != self.employee.organization_id:
            raise ValidationError('The performance cycle and employee must belong to the same organization.')
        if self.reviewer_id and self.employee_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.employee.organization_id, user_id=self.reviewer_id, is_active=True).exists():
                raise ValidationError({'reviewer': 'The reviewer must have active membership in the employee organization.'})


class BenefitPlan(BaseModel):
    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='benefit_plans')
    name = models.CharField(max_length=140)
    provider = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    employee_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    employer_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)


class BenefitEnrollment(BaseModel):
    class Status(models.TextChoices):
        ENROLLED = 'ENROLLED', 'Enrolled'
        WAIVED = 'WAIVED', 'Waived'
        ENDED = 'ENDED', 'Ended'

    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='benefit_enrollments')
    plan = models.ForeignKey(BenefitPlan, on_delete=models.PROTECT, related_name='enrollments')
    effective_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ENROLLED)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('employee', 'plan', 'effective_date'), name='unique_benefit_enrollment')]

    def clean(self):
        super().clean()
        if self.plan_id and self.employee_id and self.plan.organization_id != self.employee.organization_id:
            raise ValidationError('The benefit plan and employee must belong to the same organization.')
        if self.end_date and self.end_date < self.effective_date:
            raise ValidationError('Benefit enrollment end date cannot be before its effective date.')


class OffboardingRecord(BaseModel):
    class Status(models.TextChoices):
        PLANNED = 'PLANNED', 'Planned'
        IN_PROGRESS = 'IN_PROGRESS', 'In progress'
        COMPLETED = 'COMPLETED', 'Completed'

    employee = models.OneToOneField('employees.Employee', on_delete=models.CASCADE, related_name='offboarding_record')
    last_working_day = models.DateField()
    reason = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLANNED)
    notes = models.TextField(blank=True)
    required_document_types = models.JSONField(default=list, blank=True)
    required_clearances = models.JSONField(default=list, blank=True)



class OffboardingClearanceEvidence(BaseModel):
    """Auditable, tenant-bound verification for one required offboarding clearance."""

    offboarding = models.ForeignKey(OffboardingRecord, on_delete=models.CASCADE, related_name='clearance_evidence')
    clearance_key = models.CharField(max_length=100)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='verified_offboarding_clearances')
    verified_at = models.DateTimeField()
    notes = models.TextField()
    evidence_reference = models.CharField(max_length=255, blank=True, help_text='Private evidence identifier only; never store a public URL or secret.')
    
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('offboarding', 'clearance_key'), name='unique_offboarding_clearance_evidence'),
        ]
        ordering = ('clearance_key',)

    def clean(self):
        super().clean()
        if self.offboarding_id and self.clearance_key not in (self.offboarding.required_clearances or []):
            raise ValidationError({'clearance_key': 'This clearance is not required for the offboarding record.'})
        if self.offboarding_id and self.verified_by_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(
                organization_id=self.offboarding.employee.organization_id,
                user_id=self.verified_by_id,
                is_active=True,
            ).exists():
                raise ValidationError({'verified_by': 'The verifier must have active membership in the employee organization.'})
        if not isinstance(self.notes, str) or not self.notes.strip():
            raise ValidationError({'notes': 'Verification notes are required.'})
        if self.evidence_reference and self.evidence_reference.strip().lower().startswith(('http://', 'https://')):
            raise ValidationError({'evidence_reference': 'Store a private evidence identifier, not a public URL.'})



class JobRequisitionApproval(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    job = models.OneToOneField(JobOpening, on_delete=models.PROTECT, related_name='requisition_approval')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='requested_job_requisitions')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='decided_job_requisitions')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decision_note = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.approved_by_id and self.approved_by_id == self.requested_by_id:
            raise ValidationError({'approved_by': 'The requester cannot approve their own job requisition.'})
        if self.job_id:
            from apps.organization.models import OrganizationMembership
            for user_id in (self.requested_by_id, self.approved_by_id):
                if user_id and not OrganizationMembership.objects.filter(organization_id=self.job.organization_id, user_id=user_id, is_active=True).exists():
                    raise ValidationError('Requisition actors must have active membership in the job organization.')


class ApplicationStageEvent(BaseModel):
    application = models.ForeignKey(JobApplication, on_delete=models.PROTECT, related_name='stage_events')
    from_stage = models.CharField(max_length=16, choices=JobApplication.Stage.choices, blank=True)
    to_stage = models.CharField(max_length=16, choices=JobApplication.Stage.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='application_stage_events')
    note = models.TextField(blank=True)

    class Meta:
        ordering = ('created_at', 'id')

    def clean(self):
        super().clean()
        if self.application_id and self.changed_by_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.application.job.organization_id, user_id=self.changed_by_id, is_active=True).exists():
                raise ValidationError({'changed_by': 'The actor must have active membership in the application organization.'})


class InterviewSchedule(BaseModel):
    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    class Mode(models.TextChoices):
        IN_PERSON = 'IN_PERSON', 'In person'
        VIRTUAL = 'VIRTUAL', 'Virtual'
        PHONE = 'PHONE', 'Phone'

    application = models.ForeignKey(JobApplication, on_delete=models.PROTECT, related_name='interviews')
    interviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='candidate_interviews')
    scheduled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='scheduled_candidate_interviews')
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    mode = models.CharField(max_length=12, choices=Mode.choices, default=Mode.IN_PERSON)
    location = models.CharField(max_length=180, blank=True)
    meeting_url = models.URLField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    evaluation = models.TextField(blank=True)
    evaluated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('starts_at',)
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='interview_end_after_start'),
            models.CheckConstraint(condition=models.Q(score__isnull=True) | (models.Q(score__gte=1) & models.Q(score__lte=5)), name='interview_score_range'),
        ]

    def clean(self):
        super().clean()
        if self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'Interview end must be after its start.'})
        if self.score is not None and self.score > 5:
            raise ValidationError({'score': 'Interview score must be between 1 and 5.'})
        if self.application_id:
            from apps.organization.models import OrganizationMembership
            interviewer_membership = OrganizationMembership.objects.filter(organization_id=self.application.job.organization_id, user_id=self.interviewer_id, is_active=True).first()
            if self.interviewer_id and (interviewer_membership is None or interviewer_membership.role not in {'OWNER', 'SUPER_USER', 'CEO', 'HR', 'ADMIN', 'MANAGER', 'TEAM_LEADER'}):
                raise ValidationError({'interviewer': 'The interviewer must have an eligible role in the application organization.'})
            if self.scheduled_by_id and not OrganizationMembership.objects.filter(organization_id=self.application.job.organization_id, user_id=self.scheduled_by_id, is_active=True).exists():
                raise ValidationError({'scheduled_by': 'The scheduler must have active membership in the application organization.'})


class OfferApproval(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending approval'
        APPROVED = 'APPROVED', 'Approved'
        DECLINED = 'DECLINED', 'Declined'
        ACCEPTED = 'ACCEPTED', 'Accepted by candidate'
        WITHDRAWN = 'WITHDRAWN', 'Withdrawn'

    application = models.OneToOneField(JobApplication, on_delete=models.PROTECT, related_name='offer')
    proposed_salary = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='PHP')
    proposed_start_date = models.DateField()
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='requested_candidate_offers')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='decided_candidate_offers')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    decision_note = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(proposed_salary__gt=0), name='candidate_offer_salary_positive')]

    def clean(self):
        super().clean()
        if self.proposed_salary <= 0:
            raise ValidationError({'proposed_salary': 'Offer salary must be greater than zero.'})
        if self.decided_by_id and self.decided_by_id == self.requested_by_id:
            raise ValidationError({'decided_by': 'The offer requester cannot approve their own offer.'})
        if self.status == self.Status.APPROVED and (not self.decided_by_id or not self.approved_at):
            raise ValidationError('Approved offers require an independent approver and timestamp.')
        if self.status == self.Status.DECLINED and not self.decided_by_id:
            raise ValidationError('Declined offers require a decision maker.')
        if self.status == self.Status.ACCEPTED and (not self.accepted_at or not self.decision_note.strip()):
            raise ValidationError('Accepted offers require a recorded acceptance note and timestamp.')
        if self.application_id:
            from apps.organization.models import OrganizationMembership
            for user_id in (self.requested_by_id, self.decided_by_id):
                if user_id and not OrganizationMembership.objects.filter(organization_id=self.application.job.organization_id, user_id=user_id, is_active=True).exists():
                    raise ValidationError('Offer actors must have active membership in the application organization.')


class ProbationReview(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        RECOMMEND_REGULARIZATION = 'RECOMMEND_REGULARIZATION', 'Recommend regularization'
        RECOMMEND_EXTENSION = 'RECOMMEND_EXTENSION', 'Recommend extension'
        RECOMMEND_SEPARATION = 'RECOMMEND_SEPARATION', 'Recommend separation'
        DECIDED = 'DECIDED', 'Decision recorded'

    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='probation_reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='probation_reviews')
    due_date = models.DateField()
    reviewed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
    recommendation = models.CharField(max_length=32, blank=True)
    notes = models.TextField(blank=True)
    next_review_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ('due_date',)
        constraints = [models.UniqueConstraint(fields=('employee', 'due_date'), name='unique_employee_probation_review_date')]

    def clean(self):
        super().clean()
        if self.employee_id and self.reviewer_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.employee.organization_id, user_id=self.reviewer_id, is_active=True).exists():
                raise ValidationError({'reviewer': 'The reviewer must have active membership in the employee organization.'})
        if self.status == self.Status.DECIDED and (not self.reviewed_at or not self.recommendation or not self.notes.strip()):
            raise ValidationError('A decided probation review requires a timestamp, recommendation and notes.')
        if self.recommendation == 'EXTEND' and not self.next_review_date:
            raise ValidationError({'next_review_date': 'An extension requires a new review date.'})

class BenefitDependent(BaseModel):
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='benefit_dependents')
    full_name = models.CharField(max_length=180)
    relationship = models.CharField(max_length=40)
    birth_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ('full_name',)

    def clean(self):
        super().clean()
        if self.employee_id and not self.employee.is_active:
            raise ValidationError('Dependents can only be added to active employee records.')
        if not self.full_name.strip() or not self.relationship.strip():
            raise ValidationError('Dependent name and relationship are required.')
        if self.birth_date and self.birth_date > timezone.localdate():
            raise ValidationError({'birth_date': 'Dependent birth date cannot be in the future.'})


class BenefitClaim(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending review'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        PAID = 'PAID', 'Paid'
        WITHDRAWN = 'WITHDRAWN', 'Withdrawn'

    enrollment = models.ForeignKey(BenefitEnrollment, on_delete=models.PROTECT, related_name='claims')
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='benefit_claims')
    claim_type = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.TextField()
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='submitted_benefit_claims')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='reviewed_benefit_claims')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decision_note = models.TextField(blank=True)
    submitted_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ('-submitted_at',)
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name='benefit_claim_amount_positive')]

    def clean(self):
        super().clean()
        if self.enrollment_id and self.employee_id and self.enrollment.employee_id != self.employee_id:
            raise ValidationError('The claim employee must match the benefit enrollment employee.')
        if self.reviewed_by_id and self.reviewed_by_id == self.submitted_by_id:
            raise ValidationError({'reviewed_by': 'A claimant cannot review their own benefit claim.'})
        if self.employee_id and self.submitted_by_id and self.employee.user_id != self.submitted_by_id:
            raise ValidationError({'submitted_by': 'A benefit claim must be submitted by the employee.'})
        if self.enrollment_id and self.submitted_at:
            claim_date = self.submitted_at.date()
            if self.enrollment.status != BenefitEnrollment.Status.ENROLLED or self.enrollment.effective_date > claim_date or (self.enrollment.end_date and self.enrollment.end_date < claim_date):
                raise ValidationError({'enrollment': 'A claim requires an active benefit enrollment on the submission date.'})
        if self.status in (self.Status.APPROVED, self.Status.REJECTED) and (not self.reviewed_by_id or not self.decided_at):
            raise ValidationError('A claim decision requires a reviewer and decision timestamp.')
        if self.status == self.Status.PAID and (not self.paid_at or not self.payment_reference.strip()):
            raise ValidationError('A paid claim requires a payment timestamp and reconciliation reference.')


class PerformanceFeedback(BaseModel):
    class Relationship(models.TextChoices):
        SELF = 'SELF', 'Self'
        MANAGER = 'MANAGER', 'Manager'
        PEER = 'PEER', 'Peer'
        DIRECT_REPORT = 'DIRECT_REPORT', 'Direct report'

    review = models.ForeignKey(PerformanceReview, on_delete=models.CASCADE, related_name='feedback_entries')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='performance_feedback_given')
    relationship = models.CharField(max_length=16, choices=Relationship.choices)
    rating = models.PositiveSmallIntegerField()
    strengths = models.TextField(blank=True)
    development_areas = models.TextField(blank=True)
    comments = models.TextField(blank=True)
    submitted_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('review', 'reviewer'), name='unique_review_feedback_reviewer'),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name='performance_feedback_rating_range'),
        ]

    def clean(self):
        super().clean()
        if self.review_id and self.reviewer_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.review.employee.organization_id, user_id=self.reviewer_id, is_active=True).exists():
                raise ValidationError({'reviewer': 'The reviewer must have active membership in the employee organization.'})
            if self.relationship == self.Relationship.SELF and self.review.employee.user_id != self.reviewer_id:
                raise ValidationError({'relationship': 'Self feedback must be submitted by the employee.'})
            if self.relationship != self.Relationship.SELF and self.review.employee.user_id == self.reviewer_id:
                raise ValidationError({'relationship': 'The employee must use the self relationship for their own feedback.'})


class PerformanceImprovementPlan(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        ACTIVE = 'ACTIVE', 'Active'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='improvement_plans')
    cycle = models.ForeignKey(PerformanceCycle, null=True, blank=True, on_delete=models.SET_NULL, related_name='improvement_plans')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='owned_improvement_plans')
    title = models.CharField(max_length=180)
    objectives = models.TextField()
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        ordering = ('-start_date',)

    def clean(self):
        super().clean()
        if self.end_date < self.start_date:
            raise ValidationError({'end_date': 'The plan end date must not precede its start date.'})
        if self.employee_id and self.cycle_id and self.employee.organization_id != self.cycle.organization_id:
            raise ValidationError('The employee and performance cycle must belong to the same organization.')
        if self.employee_id and self.owner_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.employee.organization_id, user_id=self.owner_id, is_active=True).exists():
                raise ValidationError({'owner': 'The plan owner must have active membership in the employee organization.'})


class PerformancePlanCheckIn(BaseModel):
    plan = models.ForeignKey(PerformanceImprovementPlan, on_delete=models.CASCADE, related_name='check_ins')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='performance_plan_check_ins')
    check_in_date = models.DateField()
    progress = models.PositiveSmallIntegerField()
    notes = models.TextField()

    class Meta:
        ordering = ('-check_in_date',)
        constraints = [models.CheckConstraint(condition=models.Q(progress__lte=100), name='performance_plan_progress_range')]

    def clean(self):
        super().clean()
        if self.progress > 100:
            raise ValidationError({'progress': 'Progress cannot exceed 100 percent.'})
        if self.plan_id and self.reviewer_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.plan.employee.organization_id, user_id=self.reviewer_id, is_active=True).exists():
                raise ValidationError({'reviewer': 'The reviewer must have active membership in the employee organization.'})
