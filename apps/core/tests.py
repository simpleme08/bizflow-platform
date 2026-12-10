from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.organization.models import Organization

from .services import record_audit


class AuditEventTests(TestCase):
    def test_audit_event_records_actor_action_and_entity(self):
        organization = Organization.objects.create(name='Acme', slug='acme')
        actor = get_user_model().objects.create_user(username='auditor')

        event = record_audit(
            organization=organization,
            actor=actor,
            action='test.created',
            entity=organization,
            details={'source': 'test'},
        )

        self.assertEqual(event.actor, actor)
        self.assertEqual(event.entity_type, 'Organization')
        self.assertEqual(event.details, {'source': 'test'})


class HealthCheckTests(TestCase):
    def test_health_endpoint(self):
        response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_readiness_endpoint_checks_database_and_cache(self):
        response = self.client.get(reverse('readiness'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ready', 'database': 'ok', 'cache': 'ok'})

    def test_legacy_client_site_route_is_removed(self):
        response = self.client.get('/client/high-speed-internet-support/')
        self.assertEqual(response.status_code, 404)


class InspectionDemoSeedSetupTests(TestCase):
    def test_seed_demo_runs_with_password_reset_enabled_and_restores_environment(self):
        import os
        from unittest.mock import patch
        from apps.core.management.commands.seed_inspection_demo import Command

        with patch.dict(os.environ, {'BIZFLOW_DEMO_RESET_PASSWORDS': 'false'}):
            with patch('apps.core.management.commands.seed_inspection_demo.call_command') as call_command:
                Command._seed_demo_with_synced_passwords()
                call_command.assert_called_once_with('seed_demo')
                self.assertEqual(os.environ.get('BIZFLOW_DEMO_RESET_PASSWORDS'), 'false')

    def test_seed_demo_removes_temporary_password_reset_flag_when_unset_before_call(self):
        import os
        from unittest.mock import patch
        from apps.core.management.commands.seed_inspection_demo import Command

        with patch.dict(os.environ):
            os.environ.pop('BIZFLOW_DEMO_RESET_PASSWORDS', None)
            with patch('apps.core.management.commands.seed_inspection_demo.call_command') as call_command:
                Command._seed_demo_with_synced_passwords()
                call_command.assert_called_once_with('seed_demo')
                self.assertNotIn('BIZFLOW_DEMO_RESET_PASSWORDS', os.environ)



class StagingDemoPasswordResetTests(TestCase):
    STAGING_HOST = "bizflow-hris-staging.onrender.com"
    DEMO_PASSWORD = "StagingDemo!2026"
    OLD_PASSWORD = "PreviousDemo!2026"

    def setUp(self):
        Organization.objects.create(name="Default Organization", slug="default")

    def _run_command(self, host=None, password=DEMO_PASSWORD, environment="production"):
        import os
        from unittest.mock import patch
        from django.test import override_settings
        from django.core.management import call_command

        with patch.dict(os.environ, {
            "DJANGO_ENV": environment,
            "RENDER_EXTERNAL_URL": f"https://{host or self.STAGING_HOST}",
            "BIZFLOW_DEMO_PASSWORD": password,
        }, clear=False):
            with override_settings(
                ENVIRONMENT=environment,
                ALLOWED_HOSTS=[self.STAGING_HOST],
            ):
                call_command("reset_staging_demo_passwords")

    def test_resets_only_existing_active_allowlisted_demo_accounts(self):
        User = get_user_model()
        active = User.objects.create_user(username="demo_hr", password=self.OLD_PASSWORD)
        inactive = User.objects.create_user(
            username="demo_sme", password=self.OLD_PASSWORD, is_active=False
        )
        unrelated = User.objects.create_user(username="ordinary_user", password=self.OLD_PASSWORD)

        self._run_command()

        active.refresh_from_db()
        inactive.refresh_from_db()
        unrelated.refresh_from_db()
        self.assertTrue(active.check_password(self.DEMO_PASSWORD))
        self.assertFalse(inactive.check_password(self.DEMO_PASSWORD))
        self.assertTrue(inactive.check_password(self.OLD_PASSWORD))
        self.assertTrue(unrelated.check_password(self.OLD_PASSWORD))

    def test_password_reset_is_not_repeated_after_a_worker_restart(self):
        from apps.core.models import AuditEvent

        user = get_user_model().objects.create_user(
            username="demo_hr", password=self.OLD_PASSWORD
        )
        self._run_command()
        self._run_command(password="DifferentDemo!2026")

        user.refresh_from_db()
        self.assertTrue(user.check_password(self.DEMO_PASSWORD))
        self.assertFalse(user.check_password("DifferentDemo!2026"))
        self.assertEqual(
            AuditEvent.objects.filter(
                action="staging.demo_passwords.reset",
                entity_id="demo-account-password-reset-v1",
            ).count(),
            1,
        )

    def test_refuses_to_run_outside_exact_staging_hostname(self):
        from django.core.management.base import CommandError

        user = get_user_model().objects.create_user(
            username="demo_hr", password=self.OLD_PASSWORD
        )
        with self.assertRaises(CommandError):
            self._run_command(host="not-bizflow-staging.onrender.com")
        user.refresh_from_db()
        self.assertTrue(user.check_password(self.OLD_PASSWORD))

    def test_staging_environment_is_accepted_for_the_exact_staging_service(self):
        user = get_user_model().objects.create_user(
            username="demo_hr", password=self.OLD_PASSWORD
        )
        self._run_command(environment="staging")
        user.refresh_from_db()
        self.assertTrue(user.check_password(self.DEMO_PASSWORD))

    def test_requires_strong_configured_demo_password(self):
        from django.core.management.base import CommandError

        user = get_user_model().objects.create_user(
            username="demo_hr", password=self.OLD_PASSWORD
        )
        with self.assertRaises(CommandError):
            self._run_command(password="short")
        user.refresh_from_db()
        self.assertTrue(user.check_password(self.OLD_PASSWORD))
