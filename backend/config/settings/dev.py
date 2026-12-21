from django.core.management.utils import get_random_secret_key

from .base import *  # noqa: F403
from .base import SECRET_KEY, env_str

DEBUG = env_str("DJANGO_DEBUG", "true").lower() in {"1", "true", "yes"}
SECRET_KEY = SECRET_KEY or get_random_secret_key()  # throwaway key per process; nothing here needs a stable one
ALLOWED_HOSTS = ["*"]
API_DOCS_ENABLED = True
