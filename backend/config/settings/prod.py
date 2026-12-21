from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ADAPTERS, ALLOWED_HOSTS, DEBUG, FIELD_ENCRYPTION_KEYS, SECRET_KEY

if DEBUG:
    raise ImproperlyConfigured("DJANGO_DEBUG must be false in production")
if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY is required in production")
if not FIELD_ENCRYPTION_KEYS:
    raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY is required in production")
if len(ALLOWED_HOSTS) <= 3:
    raise ImproperlyConfigured("ALLOWED_HOSTS must list the public host name")
if ADAPTERS["keycloak_admin"] == "mock":  # users created in the UI would exist only locally, with no way to sign in
    raise ImproperlyConfigured("KEYCLOAK_ADMIN_ADAPTER must be set to http in production")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
API_DOCS_ENABLED = False
