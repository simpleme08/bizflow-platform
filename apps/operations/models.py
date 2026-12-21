from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseModel
from apps.core.upload_validation import validate_private_document


class ApprovalRequest(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        CANCELLED = 'CANCELLED', 'Cancelled'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='approval_requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='requested_approvals')
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='pending_approvals')
    category = models.CharField(max_length=50)
    title = models.CharField(max_length=180)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decision_note = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)


class EmployeeDocument(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        PUBLISHED = 'PUBLISHED', 'Published'
        ARCHIVED = 'ARCHIVED', 'Archived'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='employee_documents')
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=80, default='Policy')
    body = models.TextField(blank=True)
    # Legacy external URLs are retained for migration compatibility but must never be exposed to employees.
    file_url = models.URLField(blank=True)
    file = models.FileField(upload_to='organization-documents/%Y/%m/', blank=True, validators=[validate_private_document])
    requires_acknowledgement = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    expires_on = models.DateField(null=True, blank=True)


class DocumentAcknowledgement(BaseModel):
    document = models.ForeignKey(EmployeeDocument, on_delete=models.CASCADE, related_name='acknowledgements')
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='document_acknowledgements')
    acknowledged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('document', 'employee'), name='unique_document_acknowledgement')]

    def clean(self):
        super().clean()
        if self.document_id and self.employee_id and self.document.organization_id != self.employee.organization_id:
            raise ValidationError({'employee': 'The employee and policy document must belong to the same organization.'})


class Announcement(BaseModel):
    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='announcements')
    title = models.CharField(max_length=180)
    message = models.TextField()
    published_at = models.DateTimeField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    is_published = models.BooleanField(default=False)


class ProfileChangeRequest(BaseModel):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='profile_change_requests')
    requested_changes = models.JSONField(default=dict)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    remarks = models.TextField(blank=True)


class CompensationChange(BaseModel):
    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='compensation_changes')
    effective_date = models.DateField()
    previous_salary = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    proposed_salary = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=180)
    approval = models.OneToOneField(ApprovalRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='compensation_change')

    def clean(self):
        super().clean()
        if self.approval_id and self.employee_id and self.approval.organization_id != self.employee.organization_id:
            raise ValidationError({'approval': 'The approval request must belong to the employee organization.'})


class Project(BaseModel):
    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='projects')
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=140)
    is_billable = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'code'), name='unique_project_code_per_org')]


class TimesheetEntry(BaseModel):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SUBMITTED = 'SUBMITTED', 'Submitted'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    employee = models.ForeignKey('employees.Employee', on_delete=models.CASCADE, related_name='timesheet_entries')
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='timesheet_entries')
    work_date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    def clean(self):
        super().clean()
        if self.project_id and self.employee_id and self.project.organization_id != self.employee.organization_id:
            raise ValidationError({'project': 'The project and employee must belong to the same organization.'})
        if self.hours is not None and (self.hours <= 0 or self.hours > 24):
            raise ValidationError({'hours': 'Timesheet hours must be greater than zero and no more than 24.'})


class OffboardingTask(BaseModel):
    offboarding = models.ForeignKey('talent.OffboardingRecord', on_delete=models.CASCADE, related_name='tasks')
    title = models.CharField(max_length=160)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.offboarding_id and self.assigned_to_id:
            from apps.organization.models import OrganizationMembership
            organization_id = self.offboarding.employee.organization_id
            if not OrganizationMembership.objects.filter(organization_id=organization_id, user_id=self.assigned_to_id, is_active=True).exists():
                raise ValidationError({'assigned_to': 'The assignee must have active membership in the employee organization.'})


class ExternalConnector(BaseModel):
    class Kind(models.TextChoices):
        PAYROLL = 'PAYROLL', 'Payroll/tax provider'
        BENEFITS = 'BENEFITS', 'Benefits carrier'
        ESIGN = 'ESIGN', 'E-signature provider'
        BACKGROUND = 'BACKGROUND', 'Background checks'
        IDENTITY = 'IDENTITY', 'Identity provider'
        MESSAGING = 'MESSAGING', 'Email/SMS provider'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='external_connectors')
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    endpoint = models.URLField(blank=True)
    configuration = models.JSONField(default=dict, blank=True, help_text='Store non-secret connector settings only.')
    is_enabled = models.BooleanField(default=False)
    last_sync_at = models.DateTimeField(null=True, blank=True)



class EmployeeRelationsCase(BaseModel):
    class Category(models.TextChoices):
        GRIEVANCE = 'GRIEVANCE', 'Grievance'
        DISCIPLINARY = 'DISCIPLINARY', 'Disciplinary'
        HARASSMENT = 'HARASSMENT', 'Harassment'
        SAFETY = 'SAFETY', 'Safety'
        CONFLICT = 'CONFLICT', 'Workplace conflict'
        OTHER = 'OTHER', 'Other'

    class Priority(models.TextChoices):
        LOW = 'LOW', 'Low'
        NORMAL = 'NORMAL', 'Normal'
        HIGH = 'HIGH', 'High'
        URGENT = 'URGENT', 'Urgent'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        UNDER_REVIEW = 'UNDER_REVIEW', 'Under review'
        RESOLVED = 'RESOLVED', 'Resolved'
        CLOSED = 'CLOSED', 'Closed'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='employee_relations_cases')
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='relations_cases')
    case_number = models.CharField(max_length=32)
    category = models.CharField(max_length=16, choices=Category.choices)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    summary = models.TextField()
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='opened_relations_cases')
    case_owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='owned_relations_cases')
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-opened_at',)
        constraints = [models.UniqueConstraint(fields=('organization', 'case_number'), name='unique_relations_case_number_per_org')]

    def clean(self):
        super().clean()
        if self.employee_id and self.organization_id != self.employee.organization_id:
            raise ValidationError({'employee': 'The case employee must belong to the case organization.'})
        from apps.organization.models import OrganizationMembership
        for user_id in (self.opened_by_id, self.case_owner_id):
            if user_id and not OrganizationMembership.objects.filter(organization_id=self.organization_id, user_id=user_id, is_active=True).exists():
                raise ValidationError('Case owners and openers must have active organization membership.')


class EmployeeRelationsCaseAccess(BaseModel):
    class AccessLevel(models.TextChoices):
        INVESTIGATOR = 'INVESTIGATOR', 'Investigator'
        OBSERVER = 'OBSERVER', 'Observer'

    case = models.ForeignKey(EmployeeRelationsCase, on_delete=models.CASCADE, related_name='access_grants')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='relations_case_access')
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='granted_relations_case_access')
    access_level = models.CharField(max_length=16, choices=AccessLevel.choices, default=AccessLevel.INVESTIGATOR)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('case', 'user'), name='unique_relations_case_user_access')]

    def clean(self):
        super().clean()
        if self.case_id:
            from apps.organization.models import OrganizationMembership
            for user_id in (self.user_id, self.granted_by_id):
                if user_id and not OrganizationMembership.objects.filter(organization_id=self.case.organization_id, user_id=user_id, is_active=True).exists():
                    raise ValidationError('Case participants must have active membership in the case organization.')


class EmployeeRelationsCaseNote(BaseModel):
    case = models.ForeignKey(EmployeeRelationsCase, on_delete=models.CASCADE, related_name='notes')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='relations_case_notes')
    body = models.TextField()
    is_private = models.BooleanField(default=True)

    def clean(self):
        super().clean()
        if not self.body.strip():
            raise ValidationError({'body': 'A case note cannot be empty.'})
        if self.case_id and self.author_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.case.organization_id, user_id=self.author_id, is_active=True).exists():
                raise ValidationError({'author': 'The note author must have active membership in the case organization.'})



class EmployeeRelationsIntake(BaseModel):
    class Status(models.TextChoices):
        NEW = 'NEW', 'New'
        ACKNOWLEDGED = 'ACKNOWLEDGED', 'Acknowledged'
        CONVERTED = 'CONVERTED', 'Converted to case'
        CLOSED = 'CLOSED', 'Closed'

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='employee_relations_intakes')
    employee = models.ForeignKey('employees.Employee', on_delete=models.PROTECT, related_name='relations_intakes')
    category = models.CharField(max_length=16, choices=EmployeeRelationsCase.Category.choices)
    priority = models.CharField(max_length=12, choices=EmployeeRelationsCase.Priority.choices, default=EmployeeRelationsCase.Priority.NORMAL)
    summary = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    submitted_at = models.DateTimeField()
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='acknowledged_relations_intakes')
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    converted_case = models.OneToOneField(EmployeeRelationsCase, null=True, blank=True, on_delete=models.PROTECT, related_name='source_intake')

    class Meta:
        ordering = ('-submitted_at',)

    def clean(self):
        super().clean()
        if self.employee_id and (self.organization_id != self.employee.organization_id or not self.employee.is_active):
            raise ValidationError({'employee': 'The reporting employee must be active and belong to the intake organization.'})
        if self.acknowledged_by_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.organization_id, user_id=self.acknowledged_by_id, is_active=True).exists():
                raise ValidationError({'acknowledged_by': 'The acknowledging user must have active membership.'})
        if self.converted_case_id and self.converted_case.organization_id != self.organization_id:
            raise ValidationError({'converted_case': 'The converted case must belong to the intake organization.'})
        if self.status == self.Status.ACKNOWLEDGED and (not self.acknowledged_by_id or not self.acknowledged_at):
            raise ValidationError('Acknowledged reports require an HR actor and timestamp.')
        if self.status == self.Status.CONVERTED and not self.converted_case_id:
            raise ValidationError({'converted_case': 'A converted report must be linked to its confidential case.'})
