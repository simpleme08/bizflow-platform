from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.organization.models import Organization, OrganizationMembership


class AttendanceProofTenantIsolationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.organization = Organization.objects.create(
            name='Attendance Tenant A',
            slug='attendance-tenant-a',
        )
        self.other_organization = Organization.objects.create(
            name='Attendance Tenant B',
            slug='attendance-tenant-b',
        )
        self.viewer = User.objects.create_user(username='attendance-viewer')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.viewer,
            role=OrganizationMembership.Role.EMPLOYEE,
            is_active=True,
        )
        employee_user = User.objects.create_user(username='attendance-record-owner')
        self.employee = Employee.objects.create(
            employee_number='ATTN-TENANT-A-001',
            user=employee_user,
            organization=self.organization,
            first_name='Tenant',
            last_name='Employee',
        )
        self.record = AttendanceRecord.objects.create(
            employee=self.employee,
            attendance_date=timezone.localdate(),
        )

        other_employee_user = User.objects.create_user(username='attendance-other-owner')
        other_employee = Employee.objects.create(
            employee_number='ATTN-TENANT-B-001',
            user=other_employee_user,
            organization=self.other_organization,
            first_name='Other',
            last_name='Employee',
        )
        self.other_record = AttendanceRecord.objects.create(
            employee=other_employee,
            attendance_date=timezone.localdate(),
        )

    def test_employee_membership_cannot_read_another_employees_proof(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            f'/api/attendance/{self.record.id}/proof/clock_in/'
        )

        self.assertEqual(response.status_code, 403)

    def test_attendance_proof_from_another_organization_is_not_found(self):
        self.client.force_login(self.viewer)

        response = self.client.get(
            f'/api/attendance/{self.other_record.id}/proof/clock_in/'
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_organization_membership_cannot_read_attendance_proof(self):
        membership = self.viewer.organization_memberships.get(
            organization=self.organization
        )
        membership.is_active = False
        membership.save(update_fields=('is_active', 'updated_at'))
        self.client.force_login(self.viewer)

        response = self.client.get(
            f'/api/attendance/{self.record.id}/proof/clock_in/'
        )

        self.assertEqual(response.status_code, 403)
