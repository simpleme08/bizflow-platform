import json
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.employees.models import Employee, EmploymentHistory
from apps.organization.models import Organization, OrganizationMembership
from .models import ApplicationStageEvent, BenefitClaim, BenefitDependent, BenefitEnrollment, BenefitPlan, Candidate, EmployeeGoal, InterviewSchedule, JobApplication, JobOpening, JobRequisitionApproval, OffboardingRecord, OffboardingClearanceEvidence, OfferApproval, PerformanceCycle, PerformanceFeedback, PerformanceImprovementPlan, PerformancePlanCheckIn, PerformanceReview, ProbationReview


class TalentModelsTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Acme', slug='acme')
        self.user = get_user_model().objects.create_user(username='hr', password='test-pass')
        OrganizationMembership.objects.create(organization=self.org, user=self.user, role=OrganizationMembership.Role.HR)
        self.employee = Employee.objects.create(organization=self.org, user=self.user, employee_number='E-1', first_name='Jane', last_name='Doe')

    def test_candidate_cannot_apply_twice_to_same_job(self):
        job = JobOpening.objects.create(organization=self.org, title='Designer')
        candidate = Candidate.objects.create(organization=self.org, first_name='Sam', last_name='Smith', email='sam@example.com')
        JobApplication.objects.create(job=job, candidate=candidate)
        with self.assertRaises(Exception):
            JobApplication.objects.create(job=job, candidate=candidate)

    def test_review_is_unique_per_cycle_and_employee(self):
        cycle = PerformanceCycle.objects.create(organization=self.org, name='2026 Review', start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        PerformanceReview.objects.create(cycle=cycle, employee=self.employee, reviewer=self.user)
        with self.assertRaises(Exception):
            PerformanceReview.objects.create(cycle=cycle, employee=self.employee, reviewer=self.user)

    def test_benefit_plan_is_scoped_to_organization(self):
        plan = BenefitPlan.objects.create(organization=self.org, name='Medical')
        self.assertEqual(plan.organization, self.org)


class TalentTenantRelationshipValidationTests(TestCase):
    def setUp(self):
        self.org_one = Organization.objects.create(name='Talent One', slug='talent-one')
        self.org_two = Organization.objects.create(name='Talent Two', slug='talent-two')
        self.user_one = get_user_model().objects.create_user(username='talent-one-hr')
        self.user_two = get_user_model().objects.create_user(username='talent-two-hr')
        OrganizationMembership.objects.create(organization=self.org_one, user=self.user_one, role=OrganizationMembership.Role.HR)
        OrganizationMembership.objects.create(organization=self.org_two, user=self.user_two, role=OrganizationMembership.Role.HR)
        self.employee_one = Employee.objects.create(
            organization=self.org_one, user=self.user_one, employee_number='TAL-001',
            first_name='One', last_name='Employee',
        )
        self.employee_two = Employee.objects.create(
            organization=self.org_two, user=self.user_two, employee_number='TAL-002',
            first_name='Two', last_name='Employee',
        )
        self.cycle_two = PerformanceCycle.objects.create(
            organization=self.org_two, name='Other cycle',
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )

    def test_job_application_cannot_pair_cross_tenant_job_and_candidate(self):
        job = JobOpening.objects.create(organization=self.org_one, title='Engineer')
        candidate = Candidate.objects.create(
            organization=self.org_two, first_name='Other', last_name='Candidate',
            email='candidate@other.example',
        )
        application = JobApplication(job=job, candidate=candidate)
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            application.full_clean()

    def test_employee_goal_cannot_use_another_tenant_cycle(self):
        goal = EmployeeGoal(employee=self.employee_one, cycle=self.cycle_two, title='Cross tenant goal')
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            goal.full_clean()

    def test_performance_review_cannot_use_another_tenant_cycle(self):
        review = PerformanceReview(cycle=self.cycle_two, employee=self.employee_one, reviewer=self.user_one)
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            review.full_clean()

    def test_benefit_enrollment_cannot_use_another_tenant_plan(self):
        plan = BenefitPlan.objects.create(organization=self.org_two, name='Other tenant plan')
        enrollment = BenefitEnrollment(employee=self.employee_one, plan=plan, effective_date=date(2026, 1, 1))
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            enrollment.full_clean()


class OffboardingClearanceWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Offboarding Org', slug='offboarding-org')
        self.hr = User.objects.create_user(username='offboarding-hr', password='password')
        self.employee_user = User.objects.create_user(username='offboarding-employee', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(
            employee_number='OFF-001', user=self.employee_user, organization=self.org,
            first_name='Leaving', last_name='Employee',
        )
        self.record = OffboardingRecord.objects.create(
            employee=self.employee,
            last_working_day=date(2026, 11, 30),
            required_clearances=['IT', 'FINANCE'],
        )
        self.client.login(username='offboarding-hr', password='password')

    def test_client_clearance_booleans_cannot_complete_offboarding(self):
        self.record.status = OffboardingRecord.Status.IN_PROGRESS
        self.record.save(update_fields=('status', 'updated_at'))
        response = self.client.patch(
            f'/api/offboarding/{self.record.id}/status/',
            data='{"status":"COMPLETED","clearances":{"IT":true,"FINANCE":true}}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, OffboardingRecord.Status.IN_PROGRESS)

    def test_required_clearance_evidence_is_persisted_and_completion_requires_it(self):
        self.record.status = OffboardingRecord.Status.IN_PROGRESS
        self.record.save(update_fields=('status', 'updated_at'))
        self.employee.separation_date = self.record.last_working_day
        self.employee.status = Employee.Status.RESIGNED
        self.employee.is_active = False
        self.employee.save(update_fields=('separation_date', 'status', 'is_active', 'updated_at'))
        for key in ('IT', 'FINANCE'):
            response = self.client.post(
                f'/api/offboarding/{self.record.id}/clearances/',
                data=json.dumps({
                    'clearance_key': key,
                    'notes': f'{key} clearance checked and verified',
                    'evidence_reference': f'CASE-{key}-001',
                }),
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 201)
        self.assertEqual(self.record.clearance_evidence.count(), 2)
        response = self.client.patch(
            f'/api/offboarding/{self.record.id}/status/',
            data='{"status":"COMPLETED","clearances":{"IT":false}}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, OffboardingRecord.Status.COMPLETED)
        employee_membership = OrganizationMembership.objects.get(
            organization=self.org, user=self.employee_user,
        )
        self.assertFalse(employee_membership.is_active)

    def test_completion_requires_terminal_inactive_employee_lifecycle(self):
        self.record.status = OffboardingRecord.Status.IN_PROGRESS
        self.record.required_clearances = []
        self.record.save(update_fields=('status', 'required_clearances', 'updated_at'))
        self.employee.separation_date = self.record.last_working_day
        self.employee.save(update_fields=('separation_date', 'updated_at'))

        response = self.client.patch(
            f'/api/offboarding/{self.record.id}/status/',
            data='{"status":"COMPLETED"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn('separation lifecycle', response.json()['detail'])
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, OffboardingRecord.Status.IN_PROGRESS)

    def test_completion_revokes_only_membership_for_employee_organization(self):
        other_org = Organization.objects.create(name='Other Membership Org', slug='other-membership-org')
        other_membership = OrganizationMembership.objects.create(
            organization=other_org, user=self.employee_user, role='EMPLOYEE',
        )
        self.record.status = OffboardingRecord.Status.IN_PROGRESS
        self.record.required_clearances = []
        self.record.save(update_fields=('status', 'required_clearances', 'updated_at'))
        self.employee.separation_date = self.record.last_working_day
        self.employee.status = Employee.Status.RESIGNED
        self.employee.is_active = False
        self.employee.save(update_fields=('separation_date', 'status', 'is_active', 'updated_at'))

        response = self.client.patch(
            f'/api/offboarding/{self.record.id}/status/',
            data='{"status":"COMPLETED"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(OrganizationMembership.objects.get(organization=self.org, user=self.employee_user).is_active)
        other_membership.refresh_from_db()
        self.assertTrue(other_membership.is_active)

    def test_offboarding_completion_rolls_back_when_audit_write_fails(self):
        self.record.status = OffboardingRecord.Status.IN_PROGRESS
        self.record.required_clearances = []
        self.record.save(update_fields=('status', 'required_clearances', 'updated_at'))
        self.employee.separation_date = self.record.last_working_day
        self.employee.status = Employee.Status.RESIGNED
        self.employee.is_active = False
        self.employee.save(update_fields=('separation_date', 'status', 'is_active', 'updated_at'))

        with patch('apps.talent.views.record_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaisesMessage(RuntimeError, 'audit unavailable'):
                self.client.patch(
                    f'/api/offboarding/{self.record.id}/status/',
                    data='{"status":"COMPLETED"}',
                    content_type='application/json',
                )

        self.record.refresh_from_db()
        self.assertEqual(self.record.status, OffboardingRecord.Status.IN_PROGRESS)
        employee_membership = OrganizationMembership.objects.get(
            organization=self.org, user=self.employee_user,
        )
        self.assertTrue(employee_membership.is_active)

    def test_unconfigured_clearance_evidence_is_rejected(self):
        response = self.client.post(
            f'/api/offboarding/{self.record.id}/clearances/',
            data=json.dumps({'clearance_key': 'UNLISTED', 'notes': 'Not configured'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(OffboardingClearanceEvidence.objects.count(), 0)

    def test_completed_offboarding_cannot_be_reopened(self):
        self.record.status = OffboardingRecord.Status.COMPLETED
        self.record.save(update_fields=('status', 'updated_at'))
        response = self.client.patch(
            f'/api/offboarding/{self.record.id}/status/',
            data='{"status":"IN_PROGRESS"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)


class RecruitingWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Recruiting Org', slug='recruiting-org')
        self.hr = User.objects.create_user(username='recruiting-hr', password='password', email='hr@example.com')
        self.other_hr = User.objects.create_user(username='recruiting-approver', password='password', email='approver@example.com')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.other_hr, role='HR')
        self.job = JobOpening.objects.create(organization=self.org, title='Support Engineer')
        self.candidate = Candidate.objects.create(organization=self.org, first_name='Alex', last_name='Candidate', email='alex@example.com')
        self.application = JobApplication.objects.create(job=self.job, candidate=self.candidate, stage=JobApplication.Stage.INTERVIEW)

    def test_requisition_requester_cannot_approve_own_job(self):
        self.client.login(username='recruiting-hr', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'request_requisition', 'job_id': str(self.job.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        approval = JobRequisitionApproval.objects.get(job=self.job)
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'decide_requisition', 'approval_id': str(approval.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        approval.refresh_from_db()
        self.assertEqual(approval.status, JobRequisitionApproval.Status.PENDING)

    def test_other_hr_can_approve_requisition_and_open_job(self):
        approval = JobRequisitionApproval.objects.create(job=self.job, requested_by=self.hr)
        self.client.login(username='recruiting-approver', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'decide_requisition', 'approval_id': str(approval.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobOpening.Status.OPEN)

    def test_interviewer_only_can_submit_interview_evaluation(self):
        interview = InterviewSchedule.objects.create(application=self.application, interviewer=self.other_hr, scheduled_by=self.hr, starts_at=timezone.now(), ends_at=timezone.now() + timezone.timedelta(hours=1))
        self.client.login(username='recruiting-hr', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'evaluate_interview', 'interview_id': str(interview.id), 'score': 4, 'evaluation': 'Strong technical discussion'}), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.client.logout()
        self.client.login(username='recruiting-approver', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'evaluate_interview', 'interview_id': str(interview.id), 'score': 4, 'evaluation': 'Strong technical discussion'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_offer_requires_separate_approver_and_acceptance_before_hire(self):
        self.client.login(username='recruiting-hr', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'request_offer', 'application_id': str(self.application.id), 'proposed_salary': '45000', 'proposed_start_date': '2027-01-05'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        offer = OfferApproval.objects.get(application=self.application)
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'decide_offer', 'offer_id': str(offer.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        offer.refresh_from_db()
        self.assertEqual(offer.status, OfferApproval.Status.PENDING)
        self.client.logout()
        self.client.login(username='recruiting-approver', password='password')
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'decide_offer', 'offer_id': str(offer.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'record_offer_acceptance', 'offer_id': str(offer.id), 'acceptance_note': 'Candidate confirmed by email'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        offer.refresh_from_db()
        self.assertIsNotNone(offer.accepted_at)
        self.application.refresh_from_db()
        self.assertEqual(self.application.stage, JobApplication.Stage.OFFER)
        hired_user = get_user_model().objects.create_user(username='hired-candidate', password='password', email=self.candidate.email)
        OrganizationMembership.objects.create(organization=self.org, user=hired_user, role='EMPLOYEE')
        employee = Employee.objects.create(organization=self.org, user=hired_user, employee_number='HIRE-001', first_name='Alex', last_name='Candidate', work_email=self.candidate.email)
        response = self.client.post('/api/recruiting/workflow/', data=json.dumps({'kind': 'hire', 'application_id': str(self.application.id), 'employee_id': str(employee.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.application.refresh_from_db()
        self.assertEqual(self.application.stage, JobApplication.Stage.HIRED)
        self.assertEqual(self.application.converted_employee_id, employee.id)



class ProbationReviewWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Probation Org', slug='probation-org')
        self.hr = User.objects.create_user(username='probation-hr', password='password')
        self.employee_user = User.objects.create_user(username='probation-employee', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='PROB-001', first_name='Probation', last_name='Employee', status=Employee.Status.PROBATIONARY)

    def test_regularization_decision_updates_employee_and_history(self):
        review = ProbationReview.objects.create(employee=self.employee, reviewer=self.hr, due_date=date(2026, 12, 31))
        self.client.login(username='probation-hr', password='password')
        response = self.client.post('/api/probation-reviews/', data=json.dumps({'kind': 'decide', 'review_id': str(review.id), 'recommendation': 'REGULARIZE', 'notes': 'Successfully completed probation', 'effective_date': '2027-01-01'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.status, Employee.Status.REGULAR)
        self.assertEqual(self.employee.regularization_date, date(2027, 1, 1))
        self.assertTrue(EmploymentHistory.objects.filter(employee=self.employee, status=Employee.Status.REGULAR, effective_date=date(2027, 1, 1)).exists())

    def test_extension_requires_future_review_date(self):
        review = ProbationReview.objects.create(employee=self.employee, reviewer=self.hr, due_date=date(2026, 12, 31))
        self.client.login(username='probation-hr', password='password')
        response = self.client.post('/api/probation-reviews/', data=json.dumps({'kind': 'decide', 'review_id': str(review.id), 'recommendation': 'EXTEND', 'notes': 'Additional coaching needed', 'next_review_date': '2026-12-15'}), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ProbationReview.objects.filter(employee=self.employee, due_date=date(2026, 12, 15)).exists())


class BenefitSelfServiceTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Benefits Org', slug='benefits-org')
        self.hr = User.objects.create_user(username='benefits-hr', password='password')
        self.employee_user = User.objects.create_user(username='benefits-employee', password='password')
        self.approver = User.objects.create_user(username='benefits-approver', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        OrganizationMembership.objects.create(organization=self.org, user=self.approver, role='HR')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='BEN-001', first_name='Benefit', last_name='Employee')
        self.plan = BenefitPlan.objects.create(organization=self.org, name='Medical')
        self.enrollment = BenefitEnrollment.objects.create(employee=self.employee, plan=self.plan, effective_date=date(2026, 1, 1))

    def test_employee_can_add_dependent_and_submit_active_enrollment_claim(self):
        self.client.login(username='benefits-employee', password='password')
        response = self.client.post('/api/benefits/me/', data=json.dumps({'kind': 'dependent', 'full_name': 'Taylor Employee', 'relationship': 'Child'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        response = self.client.post('/api/benefits/me/', data=json.dumps({'kind': 'claim', 'enrollment_id': str(self.enrollment.id), 'claim_type': 'Medical reimbursement', 'amount': '2500.00', 'description': 'Clinic reimbursement'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(BenefitClaim.objects.get().status, BenefitClaim.Status.PENDING)
        self.assertEqual(BenefitDependent.objects.filter(employee=self.employee).count(), 1)

    def test_claim_requires_independent_review_and_payment_reference(self):
        claim = BenefitClaim.objects.create(enrollment=self.enrollment, employee=self.employee, claim_type='Medical', amount='1200.00', description='Receipt submitted', submitted_by=self.employee_user, submitted_at=timezone.now())
        self.client.login(username='benefits-employee', password='password')
        response = self.client.post('/api/benefits/claims/', data=json.dumps({'kind': 'decide', 'claim_id': str(claim.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.client.logout()
        self.client.login(username='benefits-approver', password='password')
        response = self.client.post('/api/benefits/claims/', data=json.dumps({'kind': 'decide', 'claim_id': str(claim.id), 'decision': 'APPROVED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        response = self.client.post('/api/benefits/claims/', data=json.dumps({'kind': 'pay', 'claim_id': str(claim.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        response = self.client.post('/api/benefits/claims/', data=json.dumps({'kind': 'pay', 'claim_id': str(claim.id), 'payment_reference': 'RECON-001'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        claim.refresh_from_db()
        self.assertEqual(claim.status, BenefitClaim.Status.PAID)



class PerformanceWorkflowExtensionsTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Performance Org', slug='performance-org')
        self.hr = User.objects.create_user(username='performance-hr', password='password')
        self.employee_user = User.objects.create_user(username='performance-employee', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='PERF-001', first_name='Performance', last_name='Employee')
        self.cycle = PerformanceCycle.objects.create(organization=self.org, name='Annual', start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), status=PerformanceCycle.Status.ACTIVE)
        self.review = PerformanceReview.objects.create(cycle=self.cycle, employee=self.employee, reviewer=self.hr)

    def test_employee_can_submit_self_feedback_only_for_own_review(self):
        self.client.login(username='performance-employee', password='password')
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'feedback', 'review_id': str(self.review.id), 'relationship': 'SELF', 'rating': 4, 'strengths': 'Reliable', 'development_areas': 'Presentation'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(PerformanceFeedback.objects.filter(review=self.review).count(), 1)

    def test_hr_can_create_pip_and_employee_can_add_checkin(self):
        self.client.login(username='performance-hr', password='password')
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'pip', 'employee_id': str(self.employee.id), 'cycle_id': str(self.cycle.id), 'title': 'Development plan', 'objectives': 'Improve service quality', 'start_date': '2026-12-01', 'end_date': '2027-01-31'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        plan = PerformanceImprovementPlan.objects.get()
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'pip_status', 'plan_id': str(plan.id), 'status': 'ACTIVE'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.client.logout()
        self.client.login(username='performance-employee', password='password')
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'checkin', 'plan_id': str(plan.id), 'check_in_date': '2026-12-15', 'progress': 40, 'notes': 'Completed first milestone'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(PerformancePlanCheckIn.objects.filter(plan=plan).count(), 1)

    def test_pip_rejects_cross_tenant_cycle(self):
        other = Organization.objects.create(name='Other Performance', slug='other-performance')
        other_cycle = PerformanceCycle.objects.create(organization=other, name='Other', start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        plan = PerformanceImprovementPlan(employee=self.employee, cycle=other_cycle, owner=self.hr, title='Cross tenant', objectives='No', start_date=date(2026, 1, 1), end_date=date(2026, 2, 1))
        with self.assertRaisesMessage(ValidationError, 'same organization'):
            plan.full_clean()


    def test_manager_can_submit_feedback_for_direct_report_only(self):
        manager = get_user_model().objects.create_user(username='performance-manager', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=manager, role='MANAGER')
        manager_profile = Employee.objects.create(organization=self.org, user=manager, employee_number='PERF-M', first_name='Team', last_name='Manager')
        self.employee.manager = manager_profile
        self.employee.save(update_fields=('manager',))
        self.client.login(username='performance-manager', password='password')
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'feedback', 'review_id': str(self.review.id), 'relationship': 'MANAGER', 'rating': 4, 'comments': 'Good progress'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        other_user = get_user_model().objects.create_user(username='performance-other')
        other_employee = Employee.objects.create(organization=self.org, user=other_user, employee_number='PERF-002', first_name='Other', last_name='Employee')
        other_review = PerformanceReview.objects.create(cycle=self.cycle, employee=other_employee, reviewer=self.hr)
        response = self.client.post('/api/performance/workflows/', data=json.dumps({'kind': 'feedback', 'review_id': str(other_review.id), 'relationship': 'MANAGER', 'rating': 4, 'comments': 'Not my report'}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

