from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.organization.models import Organization, OrganizationMembership
from apps.accounts.models import AccountSecurity


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class LoginHardeningTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.user = User.objects.create_user(username='login-user', password='correct-password')
        organization = Organization.objects.create(name='Login Test Co', slug='login-test')
        OrganizationMembership.objects.create(
            organization=organization,
            user=self.user,
            role=OrganizationMembership.Role.HR,
        )

    def tearDown(self):
        cache.clear()

    def test_failed_logins_are_throttled(self):
        for _ in range(5):
            response = self.client.post('/login/', {'username': 'login-user', 'password': 'wrong-password'})
            self.assertEqual(response.status_code, 401)
        response = self.client.post('/login/', {'username': 'login-user', 'password': 'wrong-password'})
        self.assertEqual(response.status_code, 429)

    def test_successful_login_clears_failed_attempts(self):
        for _ in range(4):
            response = self.client.post('/login/', {'username': 'login-user', 'password': 'wrong-password'})
            self.assertEqual(response.status_code, 401)
        response = self.client.post('/login/', {'username': 'login-user', 'password': 'correct-password'})
        self.assertEqual(response.status_code, 302)
        self.client.logout()
        for _ in range(5):
            response = self.client.post('/login/', {'username': 'login-user', 'password': 'wrong-password'})
            self.assertEqual(response.status_code, 401)



class ForcedPasswordChangeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='new-employee',
            email='new.employee@example.test',
            password='Password1',
        )
        organization = Organization.objects.create(name='Password Test Co', slug='password-test')
        OrganizationMembership.objects.create(
            organization=organization,
            user=self.user,
            role=OrganizationMembership.Role.EMPLOYEE,
        )
        AccountSecurity.objects.create(user=self.user, force_password_change=True)

    def test_login_is_redirected_to_mandatory_password_change(self):
        self.assertTrue(self.client.login(username='new-employee', password='Password1'))
        response = self.client.get('/ess/')
        self.assertRedirects(response, '/password-change/')

    def test_weak_password_is_rejected_and_user_remains_locked(self):
        self.client.login(username='new-employee', password='Password1')
        response = self.client.post('/password-change/', {
            'old_password': 'Password1',
            'new_password1': 'Password1',
            'new_password2': 'Password1',
        })
        self.assertEqual(response.status_code, 200)
        self.user.account_security.refresh_from_db()
        self.assertTrue(self.user.account_security.force_password_change)
        self.assertTrue(self.user.check_password('Password1'))

    def test_clock_api_receives_json_when_password_rotation_is_required(self):
        self.client.login(username='new-employee', password='Password1')

        response = self.client.get('/clock/action/', HTTP_ACCEPT='application/json')

        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.json()['password_change_required'])
        self.assertEqual(response.json()['change_password_url'], reverse('password-change'))

    def test_valid_password_change_unlocks_account(self):
        self.client.login(username='new-employee', password='Password1')
        response = self.client.post('/password-change/', {
            'old_password': 'Password1',
            'new_password1': 'A-Brand-New-Password-2026!',
            'new_password2': 'A-Brand-New-Password-2026!',
        })
        self.assertRedirects(response, '/password-change/done/')
        self.user.refresh_from_db()
        self.user.account_security.refresh_from_db()
        self.assertTrue(self.user.check_password('A-Brand-New-Password-2026!'))
        self.assertFalse(self.user.account_security.force_password_change)
