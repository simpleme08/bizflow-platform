from django.contrib import admin
from .models import (
    ApprovalRequest, Announcement, CompensationChange, DocumentAcknowledgement,
    EmployeeDocument, EmployeeRelationsCase, EmployeeRelationsCaseAccess,
    EmployeeRelationsCaseNote, EmployeeRelationsIntake, ExternalConnector,
    OffboardingTask, ProfileChangeRequest, Project, TimesheetEntry,
)


class RelationsCaseAccessInline(admin.TabularInline):
    model = EmployeeRelationsCaseAccess
    extra = 0


class RelationsCaseNoteInline(admin.TabularInline):
    model = EmployeeRelationsCaseNote
    extra = 0
    readonly_fields = ('created_at', 'updated_at')


@admin.register(EmployeeRelationsCase)
class EmployeeRelationsCaseAdmin(admin.ModelAdmin):
    list_display = ('case_number', 'organization', 'employee', 'category', 'priority', 'status', 'case_owner')
    list_filter = ('organization', 'category', 'priority', 'status')
    search_fields = ('case_number', 'employee__employee_number')
    readonly_fields = ('created_at', 'updated_at', 'opened_at')
    inlines = (RelationsCaseAccessInline, RelationsCaseNoteInline)


@admin.register(EmployeeRelationsIntake)
class EmployeeRelationsIntakeAdmin(admin.ModelAdmin):
    list_display = ('organization', 'employee', 'category', 'priority', 'status', 'submitted_at')
    list_filter = ('organization', 'category', 'priority', 'status')
    search_fields = ('employee__employee_number',)
    readonly_fields = ('created_at', 'updated_at', 'submitted_at')


admin.site.register([ApprovalRequest, Announcement, CompensationChange, DocumentAcknowledgement,
                     EmployeeDocument, ExternalConnector, OffboardingTask, ProfileChangeRequest,
                     Project, TimesheetEntry])
