from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from apps.attendance.views import attendance_page, attendance_logs, clock_action, clock_login, clock_page, dashboard, dashboard_page, import_timekeeping, record_attendance, timekeeping_template
from apps.attendance.private_media_views import attendance_proof
from apps.employees.views import employee_directory, employee_directory_page, employee_lifecycle_api, employee_profile_api
from apps.employees.private_media_views import employee_document_file as private_employee_document_file
from apps.employees.employee_201_views import employee_201_api, employee_201_page, employee_201_record_api
from apps.organization.views import current_user
from apps.organization.subscription_views import subscription_api
from apps.organization.billing_views import billing_cancel, billing_change_plan, billing_checkout, billing_invoices, paymongo_webhook, billing_page
from apps.leave.views import leave_api, leave_decision, leave_page, my_leave_api
from apps.payroll.views import apply_payroll_adjustments, create_payroll_adjustment, my_payroll_api, payroll_api, payroll_page
from apps.payroll.hardening_views import approve_payroll, mark_payroll_paid, payroll_preflight, process_payroll
from apps.payroll.payslip_views import payslip
from apps.payroll.loan_views import loans_api, payroll_loan_preview
from apps.payroll.final_pay_views import final_pay_api
from apps.payroll.remittance_views import payroll_remittance_export
from apps.payroll.disbursement_views import payroll_disbursement_export
from apps.payroll.summary import payroll_summary_api
from apps.training.views import training_api, training_page
from apps.reports.views import reports_api, reports_page
from apps.ess.views import ess_api, ess_page, ess_schedule_api
from apps.accounts.views import login_page, organization_select, signup, verify_email
from apps.core.views import health, readiness, website
from apps.core.audit_views import audit_api, retention_status
from apps.scheduling.views import scheduling_page, get_shifts, get_clients, get_assignable_employees, get_employee_schedule, assign_shift, delete_assignment, get_schedule_calendar, schedule_rule_api, schedule_exception_api, schedule_exception_decision, cover_shift_api, cover_shift_decision, shift_assignment_template, import_shift_assignments
from apps.onboarding.views import onboarding_page, onboarding_api, onboarding_status_update, onboarding_task_update
from apps.talent.views import benefits_api, my_interviews_page, offboarding_api, offboarding_clearance_evidence, offboarding_status, performance_api, probation_reviews_api, recruiting_api, recruiting_workflow_api, talent_page
from apps.operations.views import approval_decision, employee_hub_api, operations_api, operations_page, employee_hub_page, profile_request_decision, timesheet_decision
from apps.operations.private_media_views import employee_document_file

urlpatterns = [
    path('health/', health, name='health'), path('ready/', readiness, name='readiness'),
    path('admin/', admin.site.urls), path('', website, name='website'), path('workspace/', dashboard_page, name='workspace'),
    path('employees/', employee_directory_page, name='employees-page'), path('employees/<uuid:employee_id>/201/', employee_201_page, name='employee-201-page'), path('api/employees/<uuid:employee_id>/201/', employee_201_api, name='employee-201-api'), path('api/employees/<uuid:employee_id>/201/<str:section>/<uuid:record_id>/', employee_201_record_api, name='employee-201-record-api'), path('attendance/', attendance_page, name='attendance-page'), path('clock/', clock_page, name='clock-page'),
    path('clock/login/', clock_login, name='clock-login'), path('signup/', signup, name='signup'), path('verify-email/<str:token>/', verify_email, name='verify-email'), path('clock/action/', clock_action, name='clock-action'), path('login/', login_page, name='login'),
    path('password-reset/', auth_views.PasswordResetView.as_view(template_name='registration/password_reset_form.html', email_template_name='registration/password_reset_email.html', subject_template_name='registration/password_reset_subject.txt', success_url='/password-reset/done/'), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('password-reset/confirm/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='registration/password_reset_confirm.html', success_url='/password-reset/complete/'), name='password_reset_confirm'),
    path('password-reset/complete/', auth_views.PasswordResetCompleteView.as_view(template_name='registration/password_reset_complete.html'), name='password_reset_complete'), path('select-organization/', organization_select, name='organization-select'), path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('scheduling/', scheduling_page, name='scheduling-page'), path('api/dashboard/', dashboard, name='dashboard'), path('api/employees/', employee_directory, name='employee-directory'), path('api/employees/<uuid:employee_id>/', employee_profile_api, name='employee-profile-api'), path('api/employees/<uuid:employee_id>/lifecycle/', employee_lifecycle_api, name='employee-lifecycle-api'), path('api/employees/<uuid:employee_id>/documents/<uuid:document_id>/file/', private_employee_document_file, name='private-employee-document-file'), path('api/attendance/', record_attendance, name='record-attendance'), path('api/attendance/logs/', attendance_logs, name='attendance-logs'),
    path('api/attendance/import/', import_timekeeping, name='import-timekeeping'), path('api/attendance/template/', timekeeping_template, name='timekeeping-template'), path('api/attendance/<uuid:record_id>/proof/<str:proof_type>/', attendance_proof, name='attendance-proof'), path('api/employee-documents/<uuid:document_id>/file/', employee_document_file, name='employee-document-file'), path('api/me/', current_user, name='current-user'), path('api/audit/', audit_api, name='audit-api'), path('api/audit/retention/', retention_status, name='audit-retention-status'), path('api/subscription/', subscription_api, name='subscription-api'),
    path('billing/', billing_page, name='billing-page'), path('api/billing/checkout/', billing_checkout, name='billing-checkout'), path('api/billing/change-plan/', billing_change_plan, name='billing-change-plan'), path('api/billing/cancel/', billing_cancel, name='billing-cancel'), path('api/billing/invoices/', billing_invoices, name='billing-invoices'), path('api/billing/webhook/paymongo/', paymongo_webhook, name='paymongo-webhook'),
    path('leave/', leave_page, name='leave-page'), path('api/leave/', leave_api, name='leave-api'), path('api/leave/me/', my_leave_api, name='my-leave-api'), path('api/leave/<uuid:application_id>/decision/', leave_decision, name='leave-decision'),
    path('payroll/', payroll_page, name='payroll-page'), path('api/payroll/', payroll_api, name='payroll-api'), path('api/payroll/me/', my_payroll_api, name='my-payroll-api'), path('api/payroll/summary/', payroll_summary_api, name='payroll-summary-api'), path('api/payroll/preflight/', payroll_preflight, name='payroll-preflight'),
    path('api/payroll/process/', process_payroll, name='process-payroll'), path('api/payroll/<uuid:record_id>/adjustments/', create_payroll_adjustment, name='create-payroll-adjustment'), path('api/payroll/<uuid:record_id>/adjustments/apply/', apply_payroll_adjustments, name='apply-payroll-adjustments'), path('api/payroll/<uuid:record_id>/loan-preview/', payroll_loan_preview, name='payroll-loan-preview'), path('api/payroll/<uuid:record_id>/approve/', approve_payroll, name='approve-payroll'), path('api/payroll/<uuid:record_id>/pay/', mark_payroll_paid, name='mark-payroll-paid'), path('api/payroll/<uuid:record_id>/payslip/', payslip, name='payslip'),
    path('api/payroll/loans/', loans_api, name='payroll-loans'), path('api/payroll/final-pay/', final_pay_api, name='payroll-final-pay'), path('api/payroll/remittance/<uuid:period_id>/<str:export_type>/', payroll_remittance_export, name='payroll-remittance-export'), path('api/payroll/disbursement/<uuid:period_id>/', payroll_disbursement_export, name='payroll-disbursement-export'),
    path('reports/', reports_page, name='reports-page'), path('api/reports/', reports_api, name='reports-api'), path('ess/', ess_page, name='ess-page'), path('api/ess/', ess_api, name='ess-api'), path('api/ess/schedule/', ess_schedule_api, name='ess-schedule-api'),
    path('api/scheduling/shifts/', get_shifts, name='scheduling-shifts'), path('api/scheduling/clients/', get_clients, name='scheduling-clients'), path('api/scheduling/employees/', get_assignable_employees, name='scheduling-employees'), path('api/scheduling/employee-schedule/', get_employee_schedule, name='scheduling-employee-schedule'), path('api/scheduling/calendar/', get_schedule_calendar, name='scheduling-calendar'), path('api/scheduling/rules/', schedule_rule_api, name='scheduling-rule'), path('api/scheduling/exceptions/', schedule_exception_api, name='scheduling-exception'), path('api/scheduling/exceptions/<uuid:exception_id>/decision/', schedule_exception_decision, name='scheduling-exception-decision'), path('api/scheduling/cover-shifts/', cover_shift_api, name='cover-shift'), path('api/scheduling/cover-shifts/<uuid:cover_shift_id>/decision/', cover_shift_decision, name='cover-shift-decision'), path('api/scheduling/assign/', assign_shift, name='scheduling-assign'), path('api/scheduling/delete/', delete_assignment, name='scheduling-delete'), path('api/scheduling/assignment-template/', shift_assignment_template, name='shift-assignment-template'), path('api/scheduling/assignment-import/', import_shift_assignments, name='shift-assignment-import'),
    path('onboarding/', onboarding_page, name='onboarding-page'), path('api/onboarding/', onboarding_api, name='onboarding-api'), path('api/onboarding/<uuid:onboarding_id>/status/', onboarding_status_update, name='onboarding-status-update'), path('api/onboarding/<uuid:onboarding_id>/tasks/<uuid:task_id>/', onboarding_task_update, name='onboarding-task-update'),
    path('talent/', talent_page, name='talent-page'), path('my-interviews/', my_interviews_page, name='my-interviews-page'), path('api/recruiting/workflow/', recruiting_workflow_api, name='recruiting-workflow-api'), path('api/probation-reviews/', probation_reviews_api, name='probation-reviews-api'), path('training/', training_page, name='training-page'), path('api/training/', training_api, name='training-api'), path('api/recruiting/', recruiting_api, name='recruiting-api'), path('api/performance/', performance_api, name='performance-api'), path('api/benefits/', benefits_api, name='benefits-api'), path('api/offboarding/', offboarding_api, name='offboarding-api'), path('api/offboarding/<uuid:record_id>/status/', offboarding_status, name='offboarding-status'), path('api/offboarding/<uuid:record_id>/clearances/', offboarding_clearance_evidence, name='offboarding-clearance-evidence'),
    path('operations/', operations_page, name='operations-page'), path('employee-hub/', employee_hub_page, name='employee-hub-page'), path('api/operations/', operations_api, name='operations-api'), path('api/operations/employee/', employee_hub_api, name='employee-hub-api'), path('api/operations/approvals/<uuid:approval_id>/decision/', approval_decision, name='approval-decision'), path('api/operations/profile-requests/<uuid:request_id>/decision/', profile_request_decision, name='profile-request-decision'), path('api/operations/timesheets/<uuid:entry_id>/decision/', timesheet_decision, name='timesheet-decision'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
