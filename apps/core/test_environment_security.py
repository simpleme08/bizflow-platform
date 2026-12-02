from django.test import SimpleTestCase

from config.environment import security_defaults


class EnvironmentSecurityDefaultsTests(SimpleTestCase):
    def test_development_keeps_local_http_working(self):
        values = security_defaults("development")
        self.assertTrue(values["debug_default"])
        self.assertFalse(values["ssl_redirect"])
        self.assertFalse(values["session_cookie_secure"])
        self.assertFalse(values["csrf_cookie_secure"])
        self.assertEqual(values["hsts_seconds"], 0)

    def test_staging_uses_https_and_secure_cookies_without_long_lived_hsts(self):
        values = security_defaults("staging")
        self.assertFalse(values["debug_default"])
        self.assertTrue(values["ssl_redirect"])
        self.assertTrue(values["session_cookie_secure"])
        self.assertTrue(values["csrf_cookie_secure"])
        self.assertEqual(values["hsts_seconds"], 300)
        self.assertFalse(values["hsts_include_subdomains"])
        self.assertFalse(values["hsts_preload"])

    def test_production_uses_full_transport_security_defaults(self):
        values = security_defaults("production")
        self.assertFalse(values["debug_default"])
        self.assertTrue(values["ssl_redirect"])
        self.assertTrue(values["session_cookie_secure"])
        self.assertTrue(values["csrf_cookie_secure"])
        self.assertEqual(values["hsts_seconds"], 31536000)
        self.assertTrue(values["hsts_include_subdomains"])
        self.assertTrue(values["hsts_preload"])
