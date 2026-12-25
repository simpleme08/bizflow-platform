from django.contrib import admin

from apps.organization.context import current_membership
from apps.organization.models import OrganizationMembership

from .models import AttendanceRecord
from .services import AttendanceCalculator


LOCATION_FIELDS = (
    'clock_in_latitude',
    'clock_in_longitude',
    'clock_in_accuracy_meters',
    'clock_in_location_captured_at',
)
LOCATION_ROLES = (
    OrganizationMembership.Role.OWNER,
    OrganizationMembership.Role.SUPER_USER,
    OrganizationMembership.Role.CEO,
    OrganizationMembership.Role.HR,
    OrganizationMembership.Role.ADMIN,
)


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = (
        'attendance_date',
        'employee',
        'status',
        'time_in',
        'time_out',
        *LOCATION_FIELDS[:3],
        'late_minutes',
        'overtime_minutes',
    )
    list_filter = ('status', 'attendance_date')
    search_fields = ('employee__employee_number', 'employee__first_name', 'employee__last_name')
    readonly_fields = (*LOCATION_FIELDS, 'late_minutes', 'undertime_minutes', 'overtime_minutes')

    def _can_view_location(self, request):
        if request.user.is_superuser:
            return True
        membership = current_membership(request)
        return membership is not None and membership.role in LOCATION_ROLES

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        membership = current_membership(request)
        if membership is None:
            return queryset.none()
        return queryset.filter(employee__organization=membership.organization)

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        if not self._can_view_location(request):
            return tuple(field for field in fields if field not in LOCATION_FIELDS)
        return fields

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if not self._can_view_location(request):
            return tuple(field for field in fields if field not in LOCATION_FIELDS)
        return fields

    def save_model(self, request, obj, form, change):
        metrics = AttendanceCalculator.calculate(obj)
        for field, value in metrics.items():
            setattr(obj, field, value)
        super().save_model(request, obj, form, change)
