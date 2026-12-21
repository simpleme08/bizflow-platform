from django.contrib import admin

from .models import EmployeeCompetency, TrainingCertificate, TrainingCompetency, TrainingCourse, TrainingEnrollment, TrainingSession


@admin.register(TrainingCourse)
class TrainingCourseAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'category', 'status', 'mandatory')
    list_filter = ('status', 'mandatory', 'category')
    search_fields = ('title', 'organization__name')


@admin.register(TrainingSession)
class TrainingSessionAdmin(admin.ModelAdmin):
    list_display = ('course', 'starts_at', 'ends_at', 'capacity', 'status')
    list_filter = ('status', 'delivery_mode')


@admin.register(TrainingEnrollment)
class TrainingEnrollmentAdmin(admin.ModelAdmin):
    list_display = ('employee', 'session', 'status', 'enrolled_at', 'completed_at')
    list_filter = ('status',)
    search_fields = ('employee__employee_number', 'employee__first_name', 'employee__last_name')


@admin.register(TrainingCompetency)
class TrainingCompetencyAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization')
    search_fields = ('name', 'organization__name')


@admin.register(EmployeeCompetency)
class EmployeeCompetencyAdmin(admin.ModelAdmin):
    list_display = ('employee', 'competency', 'proficiency', 'verified_at')
    list_filter = ('proficiency',)


@admin.register(TrainingCertificate)
class TrainingCertificateAdmin(admin.ModelAdmin):
    list_display = ('certificate_number', 'enrollment', 'issued_at', 'expires_at', 'revoked_at')
    search_fields = ('certificate_number',)
