from django.contrib.auth import get_user_model
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.employees.models import Employee
from apps.organization.models import Organization
from apps.organization.models import OrganizationMembership


class EmployeeLoginTests(TestCase):
    def test_public_website_is_available(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'People.')
        self.assertContains(response, 'Sign in')
        self.assertContains(response, 'Open time clock')
        html = response.content.decode()
        self.assertEqual(html.count('href="/login/"'), 1)
        self.assertNotIn('method="post"', html)
        self.assertNotContains(response, 'Client workspaces')

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='employee', password='password')
        organization = Organization.objects.create(name='Acme', slug='acme')
        OrganizationMembership.objects.create(organization=organization, user=self.user, role=OrganizationMembership.Role.EMPLOYEE)
        Employee.objects.create(employee_number='EMP-LOGIN', user=self.user, organization=organization, first_name='Ana', last_name='Reyes')


    def test_public_sign_in_link_resolves_to_unified_login(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/login/"')
        login_response = self.client.get('/login/')
        self.assertEqual(login_response.status_code, 200)
        self.assertContains(login_response, 'Sign in to BizFlow')

    def test_login_survives_throttling_cache_failure(self):
        with patch('apps.accounts.views.cache.get', side_effect=RuntimeError('redis unavailable')), \
             patch('apps.accounts.views.cache.incr', side_effect=RuntimeError('redis unavailable')):
            response = self.client.post('/login/', {'username': 'employee', 'password': 'password'})

        self.assertRedirects(response, '/ess/')
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_single_login_redirects_employee_to_ess(self):
        response = self.client.post('/login/', {'username': 'employee', 'password': 'password'})

        self.assertRedirects(response, '/ess/')

    def test_back_to_workspace_link_uses_logged_in_user_role(self):
        manager = get_user_model().objects.create_user(username='manager', password='password')
        organization = Organization.objects.create(name='Branch Ops', slug='branch-ops')
        OrganizationMembership.objects.create(organization=organization, user=manager, role=OrganizationMembership.Role.MANAGER)
        self.client.force_login(manager)
        manager_response = self.client.get('/employees/')
        self.assertContains(manager_response, 'href="/workspace/"')

        self.client.logout()
        self.client.force_login(self.user)
        employee_response = self.client.get('/ess/')
        self.assertNotContains(employee_response, 'Back to workspace')

    def test_dashboard_redirects_employees_to_ess(self):
        self.client.force_login(self.user)
        response = self.client.get('/workspace/')
        self.assertRedirects(response, '/ess/')

    def test_ess_page_hides_back_to_workspace_link(self):
        self.client.force_login(self.user)
        response = self.client.get('/ess/')
        self.assertNotContains(response, 'Back to workspace')

    def test_unified_login_rejects_account_without_organization_access(self):
        get_user_model().objects.create_user(username='admin-only', password='password')

        response = self.client.post('/login/', {'username': 'admin-only', 'password': 'password'})

        self.assertEqual(response.status_code, 401)

    @override_settings(ENVIRONMENT='production')
    def test_login_fails_closed_when_production_throttle_cache_is_unavailable(self):
        with patch('apps.accounts.views.cache.get', side_effect=RuntimeError('redis unavailable')):
            response = self.client.post('/login/', {'username': 'employee', 'password': 'password'})

        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    @override_settings(ENVIRONMENT='production')
    def test_failed_login_returns_service_unavailable_if_throttle_write_fails(self):
        with patch('apps.accounts.views.cache.get', return_value=0), \
             patch('apps.accounts.views.cache.set', side_effect=RuntimeError('redis unavailable')):
            response = self.client.post('/login/', {'username': 'employee', 'password': 'incorrect-password'})

        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.wsgi_request.user.is_authenticated)
