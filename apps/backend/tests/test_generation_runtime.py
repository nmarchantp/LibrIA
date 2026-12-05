import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
from fastapi import Response
from app.core.config import Settings
from app.modules.analytics.generation_runtime import generation_runtime
from app.modules.analytics import insights_router


class GenerationRuntimeTest(unittest.TestCase):
    def production_free_settings(self, **overrides):
        values = dict(app_env='production', jwt_secret='test-only-secret-' * 4,
                      frontend_origins='https://libriaverse.cl', session_cookie_secure=True,
                      gemini_worker_enabled=True, gemini_free_service_enabled=True,
                      gemini_paid_service_confirmed=False, gemini_api_key='fake-test-key')
        values.update(overrides)
        return Settings(_env_file=None, **values)

    def test_production_free_service_without_paid_confirmation(self):
        settings = self.production_free_settings()
        self.assertTrue(generation_runtime(settings)['generation_enabled'])
        self.assertFalse(settings.gemini_paid_service_confirmed)
        self.assertFalse(settings.gemini_free_test_mode)
        from app.modules.users.onboarding import direct_generation_available
        self.assertTrue(direct_generation_available(settings))
        self.assertFalse(direct_generation_available(self.production_free_settings(gemini_api_key='')))

    def test_free_service_still_requires_worker_and_production_security(self):
        self.assertFalse(generation_runtime(self.production_free_settings(gemini_worker_enabled=False))['generation_enabled'])
        self.assertFalse(generation_runtime(self.production_free_settings(gemini_free_service_enabled=False))['generation_enabled'])
        for override in ({'jwt_secret':'short'}, {'session_cookie_secure':False}, {'gemini_free_test_mode':True}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                self.production_free_settings(**override)

    def test_production_free_worker_entrypoint_can_process_without_paid_confirmation(self):
        import runpy
        settings = self.production_free_settings()
        with patch('app.core.config.get_settings', return_value=settings), \
             patch('app.modules.analytics.gemini_worker.process_one') as process, \
             patch('sys.argv', ['run_gemini_worker', '--once']):
            runpy.run_module('scripts.run_gemini_worker', run_name='__main__')
        process.assert_called_once_with(settings=settings)

    def test_production_free_job_passes_gate_without_calling_provider(self):
        from app.modules.analytics.gemini_worker import process_one
        factory = MagicMock(side_effect=LookupError('reached database'))
        with self.assertRaisesRegex(LookupError, 'reached database'):
            process_one(settings=self.production_free_settings(), session_factory=factory)
        factory.assert_called_once()

    def test_disabled_is_reported_without_activating_service(self):
        result = generation_runtime(Settings(_env_file=None))
        self.assertFalse(result['generation_enabled'])
        self.assertEqual(result['generation_blocked_reason'], 'worker_disabled')

    def test_activation_is_required_even_if_worker_flag_is_on(self):
        result = generation_runtime(Settings(_env_file=None, gemini_worker_enabled=True))
        self.assertFalse(result['generation_enabled'])
        self.assertEqual(result['generation_blocked_reason'], 'activation_required')

    def test_existing_authorized_config_is_reported_as_enabled(self):
        for flags in ({'gemini_paid_service_confirmed':True}, {'gemini_free_test_mode':True}):
            with self.subTest(flags=flags):
                settings = Settings(_env_file=None, app_env='development', gemini_worker_enabled=True, **flags)
                self.assertTrue(generation_runtime(settings)['generation_enabled'])

    def test_recommendation_get_keeps_result_and_does_not_enqueue(self):
        db, owner = MagicMock(), SimpleNamespace(id='owner')
        stored = {'status':'outdated','generation_status':'pending','recommendations':None,'job_id':'saved'}
        with patch.object(insights_router,'recommendation_state',return_value=stored) as read, \
             patch.object(insights_router,'get_settings',return_value=Settings(_env_file=None)):
            result=insights_router.current_recommendation_state(Response(),owner,db)
        self.assertEqual(result['job_id'],'saved')
        self.assertEqual(result['generation_status'],'pending')
        self.assertFalse(result['generation_enabled'])
        read.assert_called_once_with(db,owner.id,enqueue=False)
        db.execute.assert_not_called()
