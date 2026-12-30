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

    def test_explicit_sqlite_ignores_an_inherited_hosted_database_url(self):
        from config.environment import should_use_database_url

        self.assertFalse(should_use_database_url("sqlite", "postgresql://host/db"))

    def test_database_url_is_used_when_engine_is_not_explicitly_sqlite(self):
        from config.environment import should_use_database_url

        self.assertTrue(should_use_database_url("", "postgresql://host/db"))
        self.assertTrue(should_use_database_url("postgresql", "postgresql://host/db"))

    def test_postgresql_without_database_url_uses_split_connection_settings(self):
        from config.environment import should_use_database_url

        self.assertFalse(should_use_database_url("postgresql", ""))

    def test_staging_service_guard_accepts_only_the_exact_staging_host(self):
        from config.environment import is_verified_staging_service

        self.assertTrue(
            is_verified_staging_service(
                "staging",
                "https://bizflow-hris-staging.onrender.com",
            )
        )

    def test_staging_service_guard_rejects_production_environment(self):
        from config.environment import is_verified_staging_service

        self.assertFalse(
            is_verified_staging_service(
                "production",
                "https://bizflow-hris-staging.onrender.com",
            )
        )

    def test_staging_service_guard_rejects_non_staging_hosts(self):
        from config.environment import is_verified_staging_service

        self.assertFalse(
            is_verified_staging_service("staging", "https://example.onrender.com")
        )
        self.assertFalse(
            is_verified_staging_service("staging", "not-a-valid-url")
        )
        self.assertFalse(
            is_verified_staging_service("staging", "http://bizflow-hris-staging.onrender.com")
        )

    def test_staging_service_guard_checks_allowed_hosts_when_supplied(self):
        from config.environment import is_verified_staging_service

        self.assertFalse(
            is_verified_staging_service(
                "staging",
                "https://bizflow-hris-staging.onrender.com",
                allowed_hosts=("other.onrender.com",),
            )
        )
