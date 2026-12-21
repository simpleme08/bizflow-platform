import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership
from .models import EmployeeCompetency, TrainingCertificate, TrainingCompetency, TrainingCourse, TrainingEnrollment, TrainingSession


class TrainingWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.org = Organization.objects.create(name='Training Org', slug='training-org')
        self.hr = User.objects.create_user(username='training-hr', password='password')
        self.employee_user = User.objects.create_user(username='training-employee', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=self.hr, role='HR')
        OrganizationMembership.objects.create(organization=self.org, user=self.employee_user, role='EMPLOYEE')
        self.employee = Employee.objects.create(organization=self.org, user=self.employee_user, employee_number='TR-001', first_name='Training', last_name='Employee')
        self.course = TrainingCourse.objects.create(organization=self.org, title='Safety', status='PUBLISHED', created_by=self.hr)
        now = timezone.now()
        self.session = TrainingSession.objects.create(course=self.course, starts_at=now + timedelta(days=1), ends_at=now + timedelta(days=1, hours=2), capacity=1)

    def test_employee_can_view_published_course_and_self_enroll(self):
        self.client.login(username='training-employee', password='password')
        response = self.client.get('/api/training/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['courses']), 1)
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'enroll', 'session_id': str(self.session.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], 'ENROLLED')

    def test_employee_cannot_create_course_or_view_draft(self):
        draft = TrainingCourse.objects.create(organization=self.org, title='Draft', created_by=self.hr)
        self.client.login(username='training-employee', password='password')
        self.assertEqual(len(self.client.get('/api/training/').json()['courses']), 1)
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'course', 'title': 'Unauthorized'}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_duplicate_enrollment_is_rejected(self):
        TrainingEnrollment.objects.create(session=self.session, employee=self.employee, status='ENROLLED')
        self.client.login(username='training-employee', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'enroll', 'session_id': str(self.session.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 409)

    def test_cross_tenant_session_is_not_visible_or_enrollable(self):
        other = Organization.objects.create(name='Other Training', slug='other-training')
        other_hr = get_user_model().objects.create_user(username='other-hr')
        other_course = TrainingCourse.objects.create(organization=other, title='Other', status='PUBLISHED', created_by=other_hr)
        other_session = TrainingSession.objects.create(course=other_course, starts_at=timezone.now() + timedelta(days=2), ends_at=timezone.now() + timedelta(days=2, hours=1))
        self.client.login(username='training-employee', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'enroll', 'session_id': str(other_session.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 404)

    def test_hr_can_create_course_with_audit(self):
        self.client.login(username='training-hr', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'course', 'title': 'First Aid', 'status': 'PUBLISHED'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertTrue(TrainingCourse.objects.filter(organization=self.org, title='First Aid').exists())

    def test_manager_cannot_nominate_another_managers_employee(self):
        manager = get_user_model().objects.create_user(username='manager', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=manager, role='MANAGER')
        manager_profile = Employee.objects.create(organization=self.org, user=manager, employee_number='TR-M', first_name='Team', last_name='Lead')
        other_employee = Employee.objects.create(organization=self.org, user=get_user_model().objects.create_user(username='other-employee'), employee_number='TR-002', first_name='Other', last_name='Employee')
        self.client.login(username='manager', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'nominate', 'session_id': str(self.session.id), 'employee_id': str(other_employee.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_audit_failure_rolls_back_course_creation(self):
        self.client.login(username='training-hr', password='password')
        with patch('apps.training.views.record_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                self.client.post('/api/training/', data=json.dumps({'kind': 'course', 'title': 'Rollback'}), content_type='application/json')
        self.assertFalse(TrainingCourse.objects.filter(organization=self.org, title='Rollback').exists())


    def test_manager_nomination_requires_hr_decision_before_enrollment(self):
        manager = get_user_model().objects.create_user(username='training-manager', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=manager, role='MANAGER')
        manager_profile = Employee.objects.create(organization=self.org, user=manager, employee_number='TR-M2', first_name='Team', last_name='Manager')
        self.employee.manager = manager_profile
        self.employee.save(update_fields=('manager',))
        self.client.login(username='training-manager', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'nominate', 'session_id': str(self.session.id), 'employee_id': str(self.employee.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], 'NOMINATED')
        enrollment_id = response.json()['id']
        self.client.logout()
        self.client.login(username='training-hr', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'approve', 'enrollment_id': enrollment_id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ENROLLED')
        self.client.logout()
        self.client.login(username='training-manager', password='password')
        feed = self.client.get('/api/training/')
        self.assertEqual(feed.status_code, 200)
        self.assertEqual(feed.json()['nominations'][0]['status'], 'ENROLLED')

    def test_completion_issues_certificate_and_awards_course_competencies(self):
        competency = TrainingCompetency.objects.create(organization=self.org, name='Workplace Safety')
        self.course.competencies.add(competency)
        self.course.certificate_valid_days = 365
        self.course.save(update_fields=('certificate_valid_days',))
        enrollment = TrainingEnrollment.objects.create(session=self.session, employee=self.employee, status='ENROLLED')
        self.session.status = 'COMPLETED'
        self.session.save(update_fields=('status',))
        self.client.login(username='training-hr', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'complete', 'enrollment_id': str(enrollment.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, 'COMPLETED')
        self.assertTrue(TrainingCertificate.objects.filter(enrollment=enrollment).exists())
        self.assertTrue(EmployeeCompetency.objects.filter(employee=self.employee, competency=competency).exists())

        feed = self.client.get('/api/training/')
        enrollment_data = next(
            item for item in feed.json()['my_enrollments'] if item['id'] == str(enrollment.id)
        )
        self.assertEqual(enrollment_data['session_status'], TrainingSession.Status.COMPLETED)
        self.assertEqual(enrollment_data['delivery_mode'], self.session.delivery_mode)
        self.assertIsNotNone(enrollment_data['certificate_expires_at'])


    def test_cancelling_enrollment_promotes_oldest_waitlisted_employee(self):
        other_user = get_user_model().objects.create_user(username='training-waitlisted', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=other_user, role='EMPLOYEE')
        other_employee = Employee.objects.create(organization=self.org, user=other_user, employee_number='TR-WAIT', first_name='Waitlisted', last_name='Employee')
        first = TrainingEnrollment.objects.create(session=self.session, employee=self.employee, status='ENROLLED')
        second = TrainingEnrollment.objects.create(session=self.session, employee=other_employee, status='WAITLISTED')
        self.client.login(username='training-employee', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'cancel', 'enrollment_id': str(first.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, 'CANCELLED')
        self.assertEqual(second.status, 'ENROLLED')


    def test_hr_must_complete_session_before_completing_enrollments(self):
        enrollment = TrainingEnrollment.objects.create(session=self.session, employee=self.employee, status='ENROLLED')
        self.session.starts_at = timezone.now() - timedelta(hours=3)
        self.session.ends_at = timezone.now() - timedelta(hours=1)
        self.session.save(update_fields=('starts_at', 'ends_at'))
        self.client.login(username='training-hr', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'complete', 'enrollment_id': str(enrollment.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 409)
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'session_status', 'session_id': str(self.session.id), 'status': 'COMPLETED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'complete', 'enrollment_id': str(enrollment.id)}), content_type='application/json')
        self.assertEqual(response.status_code, 200)


    def test_cancelling_session_cancels_all_active_enrollments(self):
        first = TrainingEnrollment.objects.create(session=self.session, employee=self.employee, status='ENROLLED')
        other_user = get_user_model().objects.create_user(username='training-session-cancel', password='password')
        OrganizationMembership.objects.create(organization=self.org, user=other_user, role='EMPLOYEE')
        other_employee = Employee.objects.create(organization=self.org, user=other_user, employee_number='TR-CANCEL', first_name='Session', last_name='Cancel')
        second = TrainingEnrollment.objects.create(session=self.session, employee=other_employee, status='WAITLISTED')
        self.client.login(username='training-hr', password='password')
        response = self.client.post('/api/training/', data=json.dumps({'kind': 'session_status', 'session_id': str(self.session.id), 'status': 'CANCELLED'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, 'CANCELLED')
        self.assertEqual(second.status, 'CANCELLED')

    def test_sme_can_deliver_training_without_leave_or_payroll_authority(self):
        sme = get_user_model().objects.create_user(username="training-sme", password="password")
        OrganizationMembership.objects.create(
            organization=self.org, user=sme, role=OrganizationMembership.Role.SME
        )
        self.client.login(username="training-sme", password="password")

        course_response = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "course", "title": "Incident Response", "status": "PUBLISHED"}),
            content_type="application/json",
        )
        self.assertEqual(course_response.status_code, 201)
        course = TrainingCourse.objects.get(id=course_response.json()["id"])
        self.assertEqual(course.instructor_id, sme.id)

        starts_at = timezone.now() - timedelta(hours=3)
        ends_at = timezone.now() - timedelta(hours=1)
        session_response = self.client.post(
            "/api/training/",
            data=json.dumps({
                "kind": "session",
                "course_id": str(course.id),
                "starts_at": starts_at.isoformat(),
                "ends_at": ends_at.isoformat(),
                "delivery_mode": "IN_PERSON",
            }),
            content_type="application/json",
        )
        self.assertEqual(session_response.status_code, 201)
        session = TrainingSession.objects.get(id=session_response.json()["id"])
        enrollment = TrainingEnrollment.objects.create(
            session=session, employee=self.employee, status=TrainingEnrollment.Status.ENROLLED
        )

        completed_session = self.client.post(
            "/api/training/",
            data=json.dumps({
                "kind": "session_status",
                "session_id": str(session.id),
                "status": "COMPLETED",
            }),
            content_type="application/json",
        )
        self.assertEqual(completed_session.status_code, 200)
        completed_enrollment = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "complete", "enrollment_id": str(enrollment.id)}),
            content_type="application/json",
        )
        self.assertEqual(completed_enrollment.status_code, 200)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, TrainingEnrollment.Status.COMPLETED)
        self.assertTrue(TrainingCertificate.objects.filter(enrollment=enrollment).exists())
        feed = self.client.get("/api/training/")
        enrollment_data = next(
            item for item in feed.json()["my_enrollments"] if item["id"] == str(enrollment.id)
        )
        self.assertEqual(enrollment_data["session_status"], TrainingSession.Status.COMPLETED)
        self.assertEqual(enrollment_data["delivery_mode"], "IN_PERSON")

        self.assertEqual(self.client.get("/payroll/").status_code, 403)
        self.assertEqual(self.client.get("/leave/").status_code, 403)

    def test_manager_feed_exposes_only_active_direct_reports_for_nominations(self):
        manager = get_user_model().objects.create_user(username="training-direct-manager", password="password")
        OrganizationMembership.objects.create(
            organization=self.org, user=manager, role=OrganizationMembership.Role.MANAGER
        )
        manager_profile = Employee.objects.create(
            organization=self.org, user=manager, employee_number="TR-DM",
            first_name="Direct", last_name="Manager",
        )
        self.employee.manager = manager_profile
        self.employee.save(update_fields=("manager",))

        other_user = get_user_model().objects.create_user(username="training-unrelated", password="password")
        OrganizationMembership.objects.create(
            organization=self.org, user=other_user, role=OrganizationMembership.Role.EMPLOYEE
        )
        Employee.objects.create(
            organization=self.org, user=other_user, employee_number="TR-OTHER",
            first_name="Unrelated", last_name="Employee",
        )

        self.client.login(username="training-direct-manager", password="password")
        response = self.client.get("/api/training/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.json()["direct_reports"]],
            [str(self.employee.id)],
        )

    def test_invalid_course_payload_types_return_a_client_error(self):
        self.client.login(username="training-hr", password="password")
        invalid_title = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "course", "title": ["not", "text"]}),
            content_type="application/json",
        )
        invalid_boolean = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "course", "title": "Safe Handling", "mandatory": "false"}),
            content_type="application/json",
        )

        self.assertEqual(invalid_title.status_code, 400)
        self.assertEqual(invalid_boolean.status_code, 400)

    def test_employee_cannot_enroll_after_session_has_started(self):
        self.session.starts_at = timezone.now() - timedelta(hours=3)
        self.session.ends_at = timezone.now() - timedelta(hours=1)
        self.session.save(update_fields=("starts_at", "ends_at"))
        self.client.login(username="training-employee", password="password")
        response = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "enroll", "session_id": str(self.session.id)}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)

    def test_manager_nomination_cannot_be_approved_after_session_starts(self):
        manager = get_user_model().objects.create_user(username="training-late-manager", password="password")
        OrganizationMembership.objects.create(
            organization=self.org, user=manager, role=OrganizationMembership.Role.MANAGER
        )
        manager_profile = Employee.objects.create(
            organization=self.org, user=manager, employee_number="TR-LATE-M",
            first_name="Late", last_name="Manager",
        )
        self.employee.manager = manager_profile
        self.employee.save(update_fields=("manager",))
        self.client.login(username="training-late-manager", password="password")
        nomination = self.client.post(
            "/api/training/",
            data=json.dumps({
                "kind": "nominate",
                "session_id": str(self.session.id),
                "employee_id": str(self.employee.id),
            }),
            content_type="application/json",
        )
        self.assertEqual(nomination.status_code, 201)

        self.session.starts_at = timezone.now() - timedelta(hours=3)
        self.session.ends_at = timezone.now() - timedelta(hours=1)
        self.session.save(update_fields=("starts_at", "ends_at"))
        self.client.logout()
        self.client.login(username="training-hr", password="password")
        response = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "approve", "enrollment_id": nomination.json()["id"]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)

    def test_archived_course_nomination_cannot_be_approved(self):
        manager = get_user_model().objects.create_user(username="training-archive-manager", password="password")
        OrganizationMembership.objects.create(organization=self.org, user=manager, role="MANAGER")
        manager_profile = Employee.objects.create(
            organization=self.org, user=manager, employee_number="TR-ARCHIVE-M",
            first_name="Archive", last_name="Manager",
        )
        self.employee.manager = manager_profile
        self.employee.save(update_fields=("manager",))
        self.client.login(username="training-archive-manager", password="password")
        nomination = self.client.post(
            "/api/training/",
            data=json.dumps({
                "kind": "nominate",
                "session_id": str(self.session.id),
                "employee_id": str(self.employee.id),
            }),
            content_type="application/json",
        )
        self.assertEqual(nomination.status_code, 201)

        self.course.status = TrainingCourse.Status.ARCHIVED
        self.course.save(update_fields=("status",))
        self.client.logout()
        self.client.login(username="training-hr", password="password")
        response = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "approve", "enrollment_id": nomination.json()["id"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            TrainingEnrollment.objects.get(id=nomination.json()["id"]).status,
            TrainingEnrollment.Status.NOMINATED,
        )

    def test_cancelled_self_paced_session_cannot_be_completed(self):
        self.session.delivery_mode = "SELF_PACED"
        self.session.status = TrainingSession.Status.CANCELLED
        self.session.save(update_fields=("delivery_mode", "status"))
        enrollment = TrainingEnrollment.objects.create(
            session=self.session, employee=self.employee, status=TrainingEnrollment.Status.ENROLLED
        )
        self.client.login(username="training-hr", password="password")
        response = self.client.post(
            "/api/training/",
            data=json.dumps({"kind": "complete", "enrollment_id": str(enrollment.id)}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 409)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, TrainingEnrollment.Status.ENROLLED)
