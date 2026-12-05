"""Run only the durable Gemini queue: python -m scripts.run_gemini_worker [--once]."""

import asyncio
import sys

from app.main import app as _app  # Register every ORM model before queue processing.
from app.core.config import get_settings
from app.modules.analytics.generation_runtime import service_allowed
from app.modules.analytics.gemini_worker import process_one, worker_loop


if __name__ == "__main__":
    settings = get_settings()
    if not settings.gemini_worker_enabled:
        raise SystemExit("GEMINI_WORKER_ENABLED=false: el worker no esta habilitado")
    if not service_allowed(settings):
        raise SystemExit("Activa GEMINI_FREE_SERVICE_ENABLED o confirma el servicio pagado; GEMINI_FREE_TEST_MODE solo admite development/test")
    if "--once" in sys.argv:
        process_one(settings=settings)
    else:
        asyncio.run(worker_loop())
