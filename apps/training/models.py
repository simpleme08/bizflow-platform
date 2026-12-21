from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel


class TrainingCourse(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        PUBLISHED = 'PUBLISHED', 'Published'
        ARCHIVED = 'ARCHIVED', 'Archived'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='training_courses')
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    learning_objectives = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(default=60)
    mandatory = models.BooleanField(default=False)
    certificate_valid_days = models.PositiveIntegerField(null=True, blank=True)
    competencies = models.ManyToManyField('TrainingCompetency', blank=True, related_name='courses')
    instructor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='training_courses')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_training_courses')

    class Meta:
        ordering = ('title',)
        constraints = [
            models.CheckConstraint(condition=Q(duration_minutes__gt=0), name='training_course_duration_positive'),
        ]

    def clean(self):
        super().clean()
        if self.instructor_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.organization_id, user_id=self.instructor_id, is_active=True).exists():
                raise ValidationError({'instructor': 'The instructor must have active membership in this organization.'})
        if self.created_by_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.organization_id, user_id=self.created_by_id, is_active=True).exists():
                raise ValidationError({'created_by': 'The creator must have active membership in this organization.'})

    def __str__(self):
        return self.title


class TrainingSession(BaseModel):
    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    course = models.ForeignKey(TrainingCourse, on_delete=models.PROTECT, related_name='sessions')
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveIntegerField(null=True, blank=True)
    location = models.CharField(max_length=180, blank=True)
    delivery_mode = models.CharField(max_length=20, choices=(('IN_PERSON', 'In person'), ('VIRTUAL', 'Virtual'), ('SELF_PACED', 'Self-paced')), default='IN_PERSON')
    meeting_url = models.URLField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)

    class Meta:
        ordering = ('starts_at',)
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='training_session_end_after_start'),
            models.CheckConstraint(condition=Q(capacity__isnull=True) | Q(capacity__gt=0), name='training_session_capacity_positive'),
        ]

    def clean(self):
        super().clean()
        if self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'Session end must be after its start.'})


class TrainingEnrollment(BaseModel):
    class Status(models.TextChoices):
        NOMINATED = 'NOMINATED', 'Nominated'
        ENROLLED = 'ENROLLED', 'Enrolled'
        WAITLISTED = 'WAITLISTED', 'Waitlisted'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    session = models.ForeignKey(TrainingSession, on_delete=models.PROTECT, related_name='enrollments')
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='training_enrollments')
    nominated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='training_nominations')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ENROLLED)
    enrolled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    attendance_minutes = models.PositiveIntegerField(default=0)
    assessment_score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    feedback = models.TextField(blank=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(fields=('session', 'employee'), name='unique_training_session_employee'),
            models.CheckConstraint(condition=Q(assessment_score__isnull=True) | (Q(assessment_score__gte=0) & Q(assessment_score__lte=100)), name='training_assessment_score_range'),
        ]

    def clean(self):
        super().clean()
        if self.session_id and self.employee_id and self.session.course.organization_id != self.employee.organization_id:
            raise ValidationError('The session and employee must belong to the same organization.')
        if self.status == self.Status.COMPLETED and not self.completed_at:
            raise ValidationError({'completed_at': 'Completion timestamp is required.'})



class TrainingCompetency(BaseModel):
    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='training_competencies')
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ('name',)
        constraints = [models.UniqueConstraint(fields=('organization', 'name'), name='unique_training_competency_per_org')]

    def __str__(self):
        return self.name


class EmployeeCompetency(BaseModel):
    class Proficiency(models.IntegerChoices):
        AWARENESS = 1, 'Awareness'
        BASIC = 2, 'Basic'
        WORKING = 3, 'Working'
        ADVANCED = 4, 'Advanced'
        EXPERT = 5, 'Expert'

    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='competencies')
    competency = models.ForeignKey(TrainingCompetency, on_delete=models.PROTECT, related_name='employee_competencies')
    proficiency = models.PositiveSmallIntegerField(choices=Proficiency.choices, default=1)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='verified_employee_competencies')
    verified_at = models.DateTimeField(null=True, blank=True)
    source_enrollment = models.ForeignKey('TrainingEnrollment', null=True, blank=True, on_delete=models.SET_NULL, related_name='competency_awards')

    class Meta:
        constraints = [models.UniqueConstraint(fields=('employee', 'competency'), name='unique_employee_competency')]

    def clean(self):
        super().clean()
        if self.employee_id and self.competency_id and self.employee.organization_id != self.competency.organization_id:
            raise ValidationError('The employee and competency must belong to the same organization.')
        if self.source_enrollment_id:
            if self.source_enrollment.employee_id != self.employee_id:
                raise ValidationError({'source_enrollment': 'The source enrollment must belong to this employee.'})
            if self.source_enrollment.session.course.organization_id != self.competency.organization_id:
                raise ValidationError({'source_enrollment': 'The source enrollment must belong to this organization.'})
            if self.source_enrollment.status != TrainingEnrollment.Status.COMPLETED:
                raise ValidationError({'source_enrollment': 'Competency awards require a completed enrollment.'})
            if not self.source_enrollment.session.course.competencies.filter(pk=self.competency_id).exists():
                raise ValidationError({'source_enrollment': 'The completed course must include this competency.'})


class TrainingCertificate(BaseModel):
    enrollment = models.OneToOneField('TrainingEnrollment', on_delete=models.PROTECT, related_name='certificate')
    certificate_number = models.CharField(max_length=40, unique=True)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.CharField(max_length=180, blank=True)

    class Meta:
        ordering = ('-issued_at',)

    def clean(self):
        super().clean()
        if self.enrollment_id and self.enrollment.status != TrainingEnrollment.Status.COMPLETED:
            raise ValidationError('A certificate can only be issued for a completed enrollment.')
        if self.expires_at and self.expires_at <= self.issued_at:
            raise ValidationError({'expires_at': 'Certificate expiry must be after issue time.'})
