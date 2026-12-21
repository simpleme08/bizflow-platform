from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class Organization(BaseModel):
    class Plan(models.TextChoices):
        FREE = 'FREE', 'Free'
        STARTER = 'STARTER', 'Starter'
        GROWTH = 'GROWTH', 'Growth'
        BUSINESS = 'BUSINESS', 'Business'

    class SubscriptionStatus(models.TextChoices):
        TRIALING = 'TRIALING', 'Trialing'
        ACTIVE = 'ACTIVE', 'Active'
        PAST_DUE = 'PAST_DUE', 'Past due'
        CANCELED = 'CANCELED', 'Canceled'

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=80, unique=True)
    is_active = models.BooleanField(default=True)
    plan_code = models.CharField(max_length=20, choices=Plan.choices, default=Plan.FREE)
    subscription_status = models.CharField(max_length=20, choices=SubscriptionStatus.choices, default=SubscriptionStatus.TRIALING)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    billing_customer_id = models.CharField(max_length=120, blank=True)
    overage_rate = models.DecimalField(max_digits=10, decimal_places=2, default=50)
    brand_name = models.CharField(max_length=200, blank=True)
    logo_url = models.URLField(blank=True)
    primary_color = models.CharField(max_length=20, default='#1f2937')
    audit_retention_days = models.PositiveIntegerField(default=3650)
    document_retention_days = models.PositiveIntegerField(default=3650)
    attendance_photo_retention_days = models.PositiveIntegerField(default=90)
    clock_geofence_enabled = models.BooleanField(default=False)
    clock_geofence_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    clock_geofence_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    clock_geofence_radius_meters = models.PositiveIntegerField(default=250)
    clock_device_ids = models.JSONField(default=list, blank=True)
    attendance_grace_minutes = models.PositiveIntegerField(default=0)
    attendance_rounding_minutes = models.PositiveIntegerField(default=0)
    meal_break_minutes = models.PositiveIntegerField(default=0)
    overtime_rounding_minutes = models.PositiveIntegerField(default=0)
    overtime_after_minutes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ('name',)
        constraints = [
            models.CheckConstraint(condition=models.Q(overage_rate__gte=0), name='organization_overage_rate_nonnegative'),
        ]

    @property
    def organization_memberships(self):
        return self.memberships

    def __str__(self):
        return self.name


class Department(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='departments')
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'code'), name='unique_department_code_per_organization')]
        ordering = ('name',)

    def __str__(self):
        return f'{self.code} - {self.name}'


class Position(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='positions')
    code = models.CharField(max_length=20)
    title = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'code'), name='unique_position_code_per_organization')]
        ordering = ('title',)

    def __str__(self):
        return f'{self.code} - {self.title}'


class EmploymentType(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='employment_types')
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    eligible_for_overtime = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'code'), name='unique_employment_type_code_per_organization')]
        ordering = ('name',)

    def __str__(self):
        return f'{self.code} - {self.name}'


class CostCenter(BaseModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='cost_centers')
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'code'), name='unique_cost_center_code_per_organization')]
        ordering = ('name',)

    def __str__(self):
        return f'{self.code} - {self.name}'


class OrganizationMembership(BaseModel):
    class Role(models.TextChoices):
        OWNER = 'OWNER', 'Owner'
        ADMIN = 'ADMIN', 'Administrator'
        CEO = 'CEO', 'Chief Executive Officer'
        HR = 'HR', 'Human Resources'
        SME = 'SME', 'Subject Matter Expert'
        TEAM_LEADER = 'TEAM_LEADER', 'Team Leader'
        MANAGER = 'MANAGER', 'Manager'
        EMPLOYEE = 'EMPLOYEE', 'Employee'
        SUPER_USER = 'SUPER_USER', 'Super User'

    ROLE_PERMISSIONS = {
        'OWNER': {'view_employees', 'view_attendance', 'manage_organization', 'manage_users', 'manage_employees', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'view_payroll', 'manage_payroll', 'approve_payroll', 'pay_payroll', 'view_reports', 'manage_recruiting', 'manage_performance', 'manage_benefits', 'manage_offboarding', 'manage_employee_relations', 'report_employee_relations', 'manage_training', 'view_self_training', 'view_self_benefits', 'view_self_performance', 'view_interviews'},
        'SUPER_USER': {'view_employees', 'view_attendance', 'manage_organization', 'manage_users', 'manage_employees', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'view_payroll', 'manage_payroll', 'approve_payroll', 'pay_payroll', 'view_reports', 'manage_recruiting', 'manage_performance', 'manage_benefits', 'manage_offboarding', 'manage_employee_relations', 'report_employee_relations', 'manage_training', 'view_self_training', 'view_self_benefits', 'view_self_performance', 'view_interviews'},
        'CEO': {'view_employees', 'view_attendance', 'approve_leave', 'view_payroll', 'approve_payroll', 'view_reports', 'report_employee_relations', 'view_self_benefits', 'view_self_performance', 'view_interviews'},
        'HR': {'view_attendance', 'manage_users', 'manage_employees', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'view_payroll', 'manage_payroll', 'view_reports', 'manage_recruiting', 'manage_performance', 'manage_benefits', 'manage_offboarding', 'manage_employee_relations', 'report_employee_relations', 'manage_training', 'view_self_training', 'view_self_benefits', 'view_self_performance', 'view_interviews'},
        'ADMIN': {'manage_users', 'manage_employees', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'view_reports', 'manage_recruiting', 'manage_performance', 'manage_benefits', 'manage_offboarding', 'manage_training', 'view_self_training', 'view_self_benefits', 'view_self_performance', 'view_interviews'},
        'SME': {'view_employees', 'view_attendance', 'manage_scheduling', 'view_reports', 'report_employee_relations', 'view_self_training', 'view_self_benefits', 'view_self_performance'},
        'TEAM_LEADER': {'view_employees', 'view_attendance', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'report_employee_relations', 'view_self_training', 'nominate_training', 'view_self_benefits', 'view_self_performance', 'submit_team_performance_feedback', 'view_interviews'},
        'MANAGER': {'view_employees', 'view_attendance', 'manage_attendance', 'manage_scheduling', 'approve_leave', 'report_employee_relations', 'view_self_training', 'nominate_training', 'view_self_benefits', 'view_self_performance', 'submit_team_performance_feedback', 'view_interviews'},
        'EMPLOYEE': {'view_self', 'submit_leave', 'view_self_payroll', 'report_employee_relations', 'view_self_training', 'view_self_benefits', 'view_self_performance'},
    }

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='organization_memberships')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('organization', 'user'), name='unique_organization_membership')]
        ordering = ('organization', 'user')

    def has_permission(self, permission):
        return self.is_active and self.organization.is_active and permission in self.ROLE_PERMISSIONS.get(self.role, set())
