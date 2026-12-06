from django.contrib import admin

from .models import TrainingCourse, TrainingEnrollment, TrainingSession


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
