from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import AccountSecurity

from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import EmployeeLeaveBalance, LeaveApplication
from apps.organization.models import Organization, OrganizationMembership
from apps.workforce.models import Client, ClientSite, ShiftTemplate


class SeedHsisManilaDemoTests(TestCase):
    def setUp(self):
        self.password = "TestOnly-HSIS-Password-2026!"
        self.env = patch.dict("os.environ", {"BIZFLOW_HSIS_DEMO_PASSWORD": self.password})
        self.env.start()
        self.addCleanup(self.env.stop)

    def seed(self):
        call_command("seed_hsis_manila_demo", verbosity=0)

    def test_creates_isolated_manila_org_and_complete_demo_data(self):
        self.seed()

        org = Organization.objects.get(slug="high-speed-internet-support")
        self.assertEqual(org.name, "High Speed Internet Support")
        self.assertEqual(org.employees.count(), 13)
        self.assertEqual(Client.objects.filter(organization=org).count(), 3)
        self.assertEqual(
            ClientSite.objects.filter(client__organization=org, name="Manila Main Site").count(),
            3,
        )
        self.assertEqual(ShiftTemplate.objects.filter(organization=org).count(), 3)
        self.assertEqual(EmployeeLeaveBalance.objects.filter(employee__organization=org, year=timezone.localdate().year).count(), 39)
        self.assertGreater(AttendanceRecord.objects.filter(employee__organization=org).count(), 0)
        self.assertEqual(LeaveApplication.objects.filter(employee__organization=org).count(), 3)
        self.assertTrue(
            OrganizationMembership.objects.filter(
                organization=org, role=OrganizationMembership.Role.OWNER, is_active=True
            ).exists()
        )

        statuses = set(
            LeaveApplication.objects.filter(employee__organization=org).values_list("status", flat=True)
        )
        self.assertEqual(statuses, {"PENDING", "APPROVED", "REJECTED"})

    def test_uses_existing_staging_demo_password_when_hsis_password_is_unset(self):
        with patch.dict(
            "os.environ",
            {
                "BIZFLOW_HSIS_DEMO_PASSWORD": "",
                "BIZFLOW_DEMO_PASSWORD": self.password,
            },
        ):
            self.seed()

        owner = get_user_model().objects.get(username="hsi_manila_owner")
        self.assertTrue(owner.check_password(self.password))
        self.assertTrue(owner.account_security.force_password_change)

    def test_new_demo_accounts_require_password_change_on_first_login(self):
        self.seed()

        owner = get_user_model().objects.get(username="hsi_manila_owner")
        employee = get_user_model().objects.get(username="hsi_manila_agent_01")

        self.assertTrue(owner.account_security.force_password_change)
        self.assertTrue(employee.account_security.force_password_change)

    def test_repeat_run_is_idempotent_and_does_not_reset_existing_passwords(self):
        self.seed()
        org = Organization.objects.get(slug="high-speed-internet-support")
        user = get_user_model().objects.get(username="hsi_manila_agent_01")
        user.set_password("ManuallyChanged-Password-2026!")
        user.save(update_fields=["password"])
        security = AccountSecurity.objects.get(user=user)
        security.force_password_change = False
        security.save(update_fields=["force_password_change"])

        before = {
            "employees": Employee.objects.filter(organization=org).count(),
            "clients": Client.objects.filter(organization=org).count(),
            "attendance": AttendanceRecord.objects.filter(employee__organization=org).count(),
            "leave": LeaveApplication.objects.filter(employee__organization=org).count(),
            "balances": EmployeeLeaveBalance.objects.filter(employee__organization=org).count(),
        }

        self.seed()
        user.refresh_from_db()

        after = {
            "employees": Employee.objects.filter(organization=org).count(),
            "clients": Client.objects.filter(organization=org).count(),
            "attendance": AttendanceRecord.objects.filter(employee__organization=org).count(),
            "leave": LeaveApplication.objects.filter(employee__organization=org).count(),
            "balances": EmployeeLeaveBalance.objects.filter(employee__organization=org).count(),
        }
        self.assertEqual(after, before)
        self.assertTrue(user.check_password("ManuallyChanged-Password-2026!"))
        security.refresh_from_db()
        self.assertFalse(security.force_password_change)

    def test_dry_run_rolls_back_all_created_records(self):
        call_command("seed_hsis_manila_demo", dry_run=True, verbosity=0)
        self.assertFalse(
            Organization.objects.filter(slug="high-speed-internet-support").exists()
        )
        self.assertFalse(
            get_user_model().objects.filter(username="hsi_manila_owner").exists()
        )

    def test_does_not_modify_default_organization(self):
        default_org = Organization.objects.create(name="Default Organization", slug="default")
        original_employee_count = default_org.employees.count()

        self.seed()

        default_org.refresh_from_db()
        self.assertEqual(default_org.name, "Default Organization")
        self.assertEqual(default_org.employees.count(), original_employee_count)

    def test_attendance_seed_contains_only_completed_workdays(self):
        self.seed()
        org = Organization.objects.get(slug="high-speed-internet-support")
        self.assertFalse(
            AttendanceRecord.objects.filter(
                employee__organization=org,
                attendance_date=timezone.localdate(),
            ).exists()
        )

    def test_refuses_to_reuse_an_owner_account_linked_to_another_organization(self):
        other_org = Organization.objects.create(name="Existing Tenant", slug="existing-tenant")
        owner = get_user_model().objects.create_user(username="hsi_manila_owner", password="Existing-Password-2026!")
        membership = OrganizationMembership.objects.create(
            organization=other_org,
            user=owner,
            role=OrganizationMembership.Role.EMPLOYEE,
            is_active=True,
        )

        with self.assertRaises(CommandError):
            self.seed()

        self.assertFalse(
            Organization.objects.filter(slug="high-speed-internet-support").exists()
        )
        membership.refresh_from_db()
        self.assertEqual(membership.organization_id, other_org.id)
        self.assertEqual(membership.role, OrganizationMembership.Role.EMPLOYEE)

    def test_refuses_to_claim_an_existing_unlinked_owner_account(self):
        owner = get_user_model().objects.create_user(
            username="hsi_manila_owner",
            password="Existing-Owner-Password-2026!",
            first_name="Existing",
            last_name="Account",
        )

        with self.assertRaises(CommandError):
            self.seed()

        self.assertFalse(
            Organization.objects.filter(slug="high-speed-internet-support").exists()
        )
        owner.refresh_from_db()
        self.assertTrue(owner.check_password("Existing-Owner-Password-2026!"))
        self.assertEqual(owner.first_name, "Existing")
        self.assertFalse(owner.organization_memberships.exists())

    def test_refuses_to_claim_an_existing_unlinked_employee_account(self):
        user = get_user_model().objects.create_user(
            username="hsi_manila_hr",
            password="Existing-HR-Password-2026!",
            first_name="Existing",
            last_name="HR",
        )

        with self.assertRaises(CommandError):
            self.seed()

        self.assertFalse(
            Organization.objects.filter(slug="high-speed-internet-support").exists()
        )
        user.refresh_from_db()
        self.assertTrue(user.check_password("Existing-HR-Password-2026!"))
        self.assertEqual(user.first_name, "Existing")
        self.assertFalse(user.organization_memberships.exists())

# Staging-branch CI validation.
