from django.contrib import admin

from .models import (
    BenefitClaim, BenefitDependent, BenefitEnrollment, BenefitPlan, Candidate,
    ApplicationStageEvent, EmployeeGoal, InterviewSchedule, JobApplication, JobOpening, JobRequisitionApproval, OffboardingClearanceEvidence,
    OffboardingRecord, OfferApproval, PerformanceCycle, PerformanceFeedback,
    PerformanceImprovementPlan, PerformancePlanCheckIn, PerformanceReview, ProbationReview,
)


@admin.register(JobOpening)
class JobOpeningAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'status', 'target_start_date')
    list_filter = ('status', 'organization')
    search_fields = ('title', 'organization__name')


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ('first_name', 'last_name', 'email', 'organization')
    search_fields = ('first_name', 'last_name', 'email')


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = ('job', 'candidate', 'stage', 'applied_at')
    list_filter = ('stage',)


@admin.register(BenefitPlan)
class BenefitPlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'provider', 'is_active')
    list_filter = ('is_active',)


@admin.register(BenefitEnrollment)
class BenefitEnrollmentAdmin(admin.ModelAdmin):
    list_display = ('employee', 'plan', 'effective_date', 'end_date', 'status')
    list_filter = ('status',)


@admin.register(BenefitDependent)
class BenefitDependentAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'employee', 'relationship', 'is_active')
    list_filter = ('relationship', 'is_active')


@admin.register(BenefitClaim)
class BenefitClaimAdmin(admin.ModelAdmin):
    list_display = ('employee', 'claim_type', 'amount', 'status', 'submitted_at', 'reviewed_by')
    list_filter = ('status', 'claim_type')
    search_fields = ('employee__employee_number', 'employee__first_name', 'employee__last_name')


@admin.register(PerformanceCycle)
class PerformanceCycleAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'start_date', 'end_date', 'status')
    list_filter = ('status',)


@admin.register(PerformanceReview)
class PerformanceReviewAdmin(admin.ModelAdmin):
    list_display = ('employee', 'cycle', 'reviewer', 'rating', 'status')
    list_filter = ('status',)


@admin.register(PerformanceFeedback)
class PerformanceFeedbackAdmin(admin.ModelAdmin):
    list_display = ('review', 'reviewer', 'relationship', 'rating', 'submitted_at')
    list_filter = ('relationship', 'rating')


@admin.register(PerformanceImprovementPlan)
class PerformanceImprovementPlanAdmin(admin.ModelAdmin):
    list_display = ('employee', 'title', 'owner', 'start_date', 'end_date', 'status')
    list_filter = ('status',)


@admin.register(PerformancePlanCheckIn)
class PerformancePlanCheckInAdmin(admin.ModelAdmin):
    list_display = ('plan', 'reviewer', 'check_in_date', 'progress')
    list_filter = ('progress',)


@admin.register(OffboardingRecord)
class OffboardingRecordAdmin(admin.ModelAdmin):
    list_display = ('employee', 'last_working_day', 'status')
    list_filter = ('status',)


@admin.register(OffboardingClearanceEvidence)
class OffboardingClearanceEvidenceAdmin(admin.ModelAdmin):
    list_display = ('offboarding', 'clearance_key', 'verified_by', 'verified_at')


@admin.register(JobRequisitionApproval)
class JobRequisitionApprovalAdmin(admin.ModelAdmin):
    list_display = ('job', 'status', 'requested_by', 'approved_by', 'decided_at')
    list_filter = ('status',)


@admin.register(ApplicationStageEvent)
class ApplicationStageEventAdmin(admin.ModelAdmin):
    list_display = ('application', 'from_stage', 'to_stage', 'changed_by', 'created_at')
    list_filter = ('to_stage',)


@admin.register(InterviewSchedule)
class InterviewScheduleAdmin(admin.ModelAdmin):
    list_display = ('application', 'interviewer', 'starts_at', 'status', 'score')
    list_filter = ('status', 'mode')


@admin.register(OfferApproval)
class OfferApprovalAdmin(admin.ModelAdmin):
    list_display = ('application', 'proposed_salary', 'currency', 'status', 'requested_by', 'decided_by')
    list_filter = ('status', 'currency')


@admin.register(ProbationReview)
class ProbationReviewAdmin(admin.ModelAdmin):
    list_display = ('employee', 'due_date', 'status', 'reviewer', 'recommendation')
    list_filter = ('status', 'recommendation')
