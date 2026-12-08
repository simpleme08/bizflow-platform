from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import BaseModel


class SavedReportDefinition(BaseModel):
    class Dataset(models.TextChoices):
        ATTENDANCE = 'ATTENDANCE', 'Attendance'
        LEAVE = 'LEAVE', 'Leave'
        PAYROLL = 'PAYROLL', 'Payroll'

    FILTERS = {'start', 'end', 'department_id', 'status'}
    COLUMNS = {
        Dataset.ATTENDANCE: {'employee_number', 'employee_name', 'date', 'status', 'late_minutes', 'overtime_minutes'},
        Dataset.LEAVE: {'employee_number', 'employee_name', 'leave_type', 'start_date', 'end_date', 'total_days', 'status'},
        Dataset.PAYROLL: {'employee_number', 'employee_name', 'period', 'gross_pay', 'net_pay', 'status'},
    }

    organization = models.ForeignKey('organization.Organization', on_delete=models.PROTECT, related_name='saved_report_definitions')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='saved_report_definitions')
    name = models.CharField(max_length=120)
    dataset = models.CharField(max_length=16, choices=Dataset.choices)
    columns = models.JSONField(default=list)
    filters = models.JSONField(default=dict, blank=True)
    is_shared = models.BooleanField(default=False)

    class Meta:
        ordering = ('name',)
        constraints = [models.UniqueConstraint(fields=('organization', 'created_by', 'name'), name='unique_saved_report_name_per_owner')]

    def clean(self):
        super().clean()
        if not self.name.strip():
            raise ValidationError({'name': 'A report name is required.'})
        if not isinstance(self.columns, list) or not self.columns or not all(isinstance(column, str) for column in self.columns):
            raise ValidationError({'columns': 'Select one or more report columns.'})
        allowed = self.COLUMNS.get(self.dataset, set())
        if len(set(self.columns)) != len(self.columns) or any(column not in allowed for column in self.columns):
            raise ValidationError({'columns': 'The selected report contains unsupported or duplicate columns.'})
        if not isinstance(self.filters, dict) or set(self.filters) - self.FILTERS:
            raise ValidationError({'filters': 'Report filters contain unsupported fields.'})
        if self.created_by_id:
            from apps.organization.models import OrganizationMembership
            if not OrganizationMembership.objects.filter(organization_id=self.organization_id, user_id=self.created_by_id, is_active=True).exists():
                raise ValidationError({'created_by': 'The report owner must have active organization membership.'})


class ReportRun(BaseModel):
    definition = models.ForeignKey(SavedReportDefinition, on_delete=models.PROTECT, related_name='runs')
    generated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='report_runs')
    generated_at = models.DateTimeField()
    row_count = models.PositiveIntegerField(default=0)
    filters_snapshot = models.JSONField(default=dict, blank=True)
    output_format = models.CharField(max_length=8, default='CSV')
