"""Production opt-in retains catalog prerequisites and production security."""
import unittest

from pydantic import ValidationError

from app.core.config import Settings


class ProductionMergeSettings(unittest.TestCase):
    def settings(self, **overrides):
        values = dict(
            app_env="production",
            jwt_secret="test-only-secret-" * 4,
            frontend_origins="https://libriaverse.cl",
            session_cookie_secure=True,
            catalog_discovery_enabled=True,
            catalog_canonical_enabled=True,
            catalog_admin_preview_enabled=True,
        )
        values.update(overrides)
        return Settings(_env_file=None, **values)

    def test_production_requires_explicit_opt_in(self):
        self.assertFalse(self.settings().catalog_admin_merge_enabled)
        self.assertTrue(self.settings(catalog_admin_merge_enabled=True).catalog_admin_merge_enabled)

    def test_each_catalog_prerequisite_is_required(self):
        for flag in ("catalog_discovery_enabled", "catalog_canonical_enabled", "catalog_admin_preview_enabled"):
            with self.subTest(flag=flag), self.assertRaises(ValidationError):
                self.settings(catalog_admin_merge_enabled=True, **{flag: False})

    def test_production_security_still_applies(self):
        for override in (
            {"jwt_secret": "short"},
            {"frontend_origins": "http://libriaverse.cl"},
            {"session_cookie_secure": False},
        ):
            with self.subTest(override=override), self.assertRaises(ValidationError):
                self.settings(catalog_admin_merge_enabled=True, **override)
