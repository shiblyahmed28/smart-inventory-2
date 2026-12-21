from cryptography.fernet import Fernet
from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F403
from .base import INSTALLED_APPS, env_str

DEBUG = False
SECRET_KEY = get_random_secret_key()
ALLOWED_HOSTS = ["*"]
API_DOCS_ENABLED = True
FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]  # random per run; never a real key
INSTALLED_APPS = [*INSTALLED_APPS, "core.common.tests.testapp"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# Tests run against the compose Postgres (make check starts it); Redis is only touched by the health tests.
REDIS_URL = env_str("REDIS_URL", "redis://redis:6379/0")
# The scope cache runs in-process under test (no state shared between tests or with a developer's Redis).
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
# Attachment bytes stay in memory under test.
ADAPTERS = {**ADAPTERS, "file_storage": "mock", "keycloak_events": "mock", "email": "mock"}  # noqa: F405
# Background tasks run inline under test; nothing is put on a broker.
CELERY_TASK_ALWAYS_EAGER = True
