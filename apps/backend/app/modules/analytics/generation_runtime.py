"""Expose configuration readiness without starting workers or calling a provider."""


def free_service_allowed(settings):
    return bool(getattr(settings, 'gemini_free_service_enabled', False) or (
        settings.gemini_free_test_mode and settings.app_env in {'development', 'test'}))


def service_allowed(settings):
    return bool(settings.gemini_paid_service_confirmed or free_service_allowed(settings))


def generation_runtime(settings):
    allowed = service_allowed(settings)
    return {
        'generation_enabled': bool(settings.gemini_worker_enabled and allowed),
        'generation_blocked_reason': ('worker_disabled' if not settings.gemini_worker_enabled
                                      else 'activation_required' if not allowed else None),
    }
