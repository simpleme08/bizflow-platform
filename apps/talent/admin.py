from django.contrib import admin

from .models import ApplicationStageEvent, BenefitEnrollment, BenefitPlan, Candidate, EmployeeGoal, InterviewSchedule, JobApplication, JobOpening, JobRequisitionApproval, OffboardingRecord, OfferApproval, PerformanceCycle, PerformanceReview, ProbationReview


@admin.register(JobOpening, Candidate, JobApplication, PerformanceCycle, EmployeeGoal, PerformanceReview, BenefitPlan, BenefitEnrollment, OffboardingRecord)
class TalentAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'updated_at')


@admin.register(JobRequisitionApproval, ApplicationStageEvent, InterviewSchedule, OfferApproval, ProbationReview)
class RecruitingWorkflowAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'updated_at')
    readonly_fields = ('created_at', 'updated_at')
