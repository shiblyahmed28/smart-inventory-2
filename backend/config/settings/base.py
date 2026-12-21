"""Base settings. Infrastructure comes from environment variables (.env); business behaviour from Master Settings."""

from datetime import timedelta
from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()


def env_str(name: str, default: str = "") -> str:
    """Env var as string; an empty value in .env counts as unset."""
    return env.str(name, default=default) or default


def env_list(name: str, default: list[str] | None = None) -> list[str]:
    raw = env_str(name)
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or list(default or [])


DEBUG = env_str("DJANGO_DEBUG", "false").lower() in {"1", "true", "yes"}
SECRET_KEY = env_str("DJANGO_SECRET_KEY")  # dev/test settings generate a throwaway one; prod must set it

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend", *env_list("ALLOWED_HOSTS")]
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.postgres",  # trigram GIN indexes for item search (3.2, D-045)
    "rest_framework",
    "drf_spectacular",
    "drf_spectacular_sidecar",  # serves Swagger UI assets locally (no CDN; air-gapped installs)
    "core.common",
    "core.accounts",
    "core.organizations",
    "core.rbac",
    "core.audit",
    "core.files",
    "core.settings_registry",
    "core.notifications",
    "apps.masterdata",
    "apps.warehouses",
    "apps.workflow",
    "apps.inventory",
    "apps.identification",
    "apps.imports",
    "apps.analytics",
]

MIDDLEWARE = [
    "core.common.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "core.rbac.middleware.RbacRequestCacheMiddleware",
    "core.audit.middleware.AuditContextMiddleware",
]

AUTH_USER_MODEL = "accounts.User"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,  # Swagger UI (dev only) and DRF templates
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

# Database: DATABASE_URL (compose sets it from POSTGRES_*), else the POSTGRES_* variables.
_db_url = env_str("DATABASE_URL")
if _db_url:
    DATABASES = {"default": env.db_url_config(_db_url)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env_str("POSTGRES_DB", "smart_inventory"),
            "USER": env_str("POSTGRES_USER"),
            "PASSWORD": env_str("POSTGRES_PASSWORD"),
            "HOST": env_str("POSTGRES_HOST", "postgres"),
            "PORT": env_str("POSTGRES_PORT", "5432"),
        }
    }
DATABASES["default"]["CONN_MAX_AGE"] = 60
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"  # business models use UUIDv7 (core.common.models)

REDIS_URL = env_str("REDIS_URL", "redis://redis:6379/0")
# Shared by every worker: the RBAC scope cache and its version (core/rbac/selectors.py) live here, so a role change
# made through one process is seen by all of them on the next request.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL, "KEY_PREFIX": "si"},
}
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_RESULT_EXPIRES = 3600
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_HIJACK_ROOT_LOGGER = False  # keep our JSON logging in the worker
CELERY_TASK_TRACK_STARTED = True

# Time and language (AGENTS.md: store UTC, show Asia/Dhaka)
TIME_ZONE = env_str("TIME_ZONE", "Asia/Dhaka")
USE_TZ = True
CELERY_TIMEZONE = TIME_ZONE  # beat reads crontab times in Asia/Dhaka; stored and exchanged times stay UTC
CELERY_ENABLE_UTC = True
CELERY_BEAT_SCHEDULE = {
    "purge-idempotency-keys": {
        "task": "common.purge_idempotency_keys",
        "schedule": crontab(hour=3, minute=15),  # every night at 03:15 Asia/Dhaka
    },
    "sync-login-events": {
        "task": "audit.sync_login_events",
        "schedule": crontab(minute="*/5"),
    },
    "expire-reservations": {
        "task": "inventory.expire_reservations",
        "schedule": crontab(minute=10),  # hourly
    },
    "announce-expiring-stock": {
        "task": "inventory.announce_expiring",
        "schedule": crontab(hour=7, minute=0),  # every morning
    },
    "monthly-snapshots": {
        "task": "analytics.monthly_snapshots",
        "schedule": crontab(hour=0, minute=30),  # nightly; it acts from `analytics.monthly_snapshot_day` on
    },
    "abandoned-reports": {
        "task": "analytics.close_abandoned_reports",
        "schedule": crontab(minute=40),  # hourly
    },
    "approval-reminders": {
        "task": "workflow.remind_approvers",
        "schedule": crontab(minute=25),  # hourly
    },
    "requisition-expiry": {
        "task": "workflow.expire_requisitions",
        "schedule": crontab(minute=10),  # hourly
    },
    "requisition-holds": {
        "task": "workflow.hold_waiting_requisitions",
        "schedule": crontab(minute="*/15"),
    },
    "collection-reminders": {
        "task": "workflow.remind_collections",
        "schedule": crontab(minute="5,35"),
    },
    "custody-overdue": {
        "task": "workflow.notify_overdue_custody",
        "schedule": crontab(hour=8, minute=15),
    },
    # FUTURE(5.x+): each module adds its own entries (notification digests).
}
USE_I18N = True
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("bn", "বাংলা")]

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Secrets stored in the DB (comma list: first key encrypts, all keys decrypt; for rotation)
FIELD_ENCRYPTION_KEYS = env_list("FIELD_ENCRYPTION_KEY")

# Email: SMTP from the environment (Mailpit in dev).
# An organization's own server (Master Settings > E-mail, encrypted) wins.
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env_str("EMAIL_HOST", "localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=25)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_str("EMAIL_USE_TLS", "false").lower() in {"1", "true", "yes"}
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", "Smart Inventory <noreply@localhost>")
# Notification e-mails (2.3): used for every organization that has not saved its own SMTP settings.
SMTP_FALLBACK = {
    "host": EMAIL_HOST,
    "port": EMAIL_PORT,
    "security": "TLS" if EMAIL_USE_TLS else "NONE",
    "username": EMAIL_HOST_USER,
    "password": EMAIL_HOST_PASSWORD,
    "from_email": DEFAULT_FROM_EMAIL,
    "admin_bcc": env_str("ADMIN_NOTIFICATION_EMAIL"),
    "timeout": EMAIL_TIMEOUT,
}

# Adapters: which implementation each external system uses (AGENTS.md; the demo runs with everything mocked)
ADAPTERS = {
    "email": env_str("EMAIL_ADAPTER", "smtp"),  # `mock` keeps messages in memory (tests)
    "sms": env_str("SMS_ADAPTER", "mock"),
    "keycloak_admin": env_str("KEYCLOAK_ADMIN_ADAPTER", "mock"),  # `http` in the dev stack (compose) so seed_demo works
    "keycloak_events": env_str("KEYCLOAK_EVENTS_ADAPTER", env_str("KEYCLOAK_ADMIN_ADAPTER", "mock")),
    "file_storage": env_str("FILE_STORAGE_ADAPTER", "local"),
    "label_printer": env_str("LABEL_PRINTER_ADAPTER", "file"),
}

# Sessions (2.1): how long a force-logged-out session stays on the deny list. Not shorter than the realm's
# `ssoSessionMaxLifespan`, or a token of the ended session could come back.
SESSION_DENY_SECONDS = 36000
# Keycloak's `ssoSessionIdleTimeout` (realm): a session unseen for this long is no longer listed as open.
SESSION_IDLE_SECONDS = 1800
# Login history: a GeoLite2 City/Country .mmdb file. Country and city stay empty when the file is not there.
GEOIP_DB_PATH = env_str("GEOIP_DB_PATH", str(BASE_DIR / "var" / "geoip" / "GeoLite2-City.mmdb"))

# Attachments (2.1). Size and allowed types are Master Settings (`files.max_upload_mb`, `files.allowed_types`).
ATTACHMENTS_ROOT = env_str("ATTACHMENTS_ROOT", str(BASE_DIR / "var" / "attachments"))
ATTACHMENT_URL_SECONDS = 300

# Keycloak (identity only; roles/permissions/scope live in our database). KEYCLOAK_URL is how the backend reaches
# Keycloak (JWKS); KEYCLOAK_PUBLIC_URL is the browser-facing URL that appears as `iss` in tokens.
KEYCLOAK_URL = env_str("KEYCLOAK_URL", "http://keycloak:8080/auth").rstrip("/")
KEYCLOAK_PUBLIC_URL = env_str("KEYCLOAK_PUBLIC_URL", "http://localhost:8080/auth").rstrip("/")
KEYCLOAK_REALM = env_str("KEYCLOAK_REALM", "smart-inventory")
KEYCLOAK_API_AUDIENCE = env_str("KEYCLOAK_API_AUDIENCE", "si-api")
KEYCLOAK_ISSUER = f"{KEYCLOAK_PUBLIC_URL}/realms/{KEYCLOAK_REALM}"
KEYCLOAK_JWKS_URL = f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect/certs"
KEYCLOAK_ADMIN_CLIENT_ID = env_str("KEYCLOAK_ADMIN_CLIENT_ID", "si-admin")
KEYCLOAK_ADMIN_CLIENT_SECRET = env_str("KEYCLOAK_ADMIN_CLIENT_SECRET")  # write-only: never logged or returned
JWT_LEEWAY_SECONDS = 30
JWKS_CACHE_SECONDS = 600

IDEMPOTENCY_TTL = timedelta(days=7)
IDEMPOTENCY_STALE_AFTER = timedelta(minutes=5)  # an unfinished claim older than this is taken over (killed worker)
API_DOCS_ENABLED = False

REST_FRAMEWORK = {
    # Deny by default; every view must opt in with explicit permission classes (AGENTS.md invariant 12/13).
    "DEFAULT_PERMISSION_CLASSES": ["core.common.api.permissions.DenyAll"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["core.accounts.authentication.KeycloakJWTAuthentication"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "core.common.api.pagination.PagePagination",
    "DEFAULT_FILTER_BACKENDS": [
        "core.common.api.filters.WhitelistFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "EXCEPTION_HANDLER": "core.common.api.exceptions.exception_handler",
    "COERCE_DECIMAL_TO_STRING": True,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "UNAUTHENTICATED_USER": None,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Smart Inventory API",
    "DESCRIPTION": "Ledger-driven inventory and warehouse management. Conventions: docs/API.md.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "REDOC_DIST": "SIDECAR",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "core.common.logging.RequestIdFilter"}},
    "formatters": {"json": {"()": "core.common.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["request_id"]}},
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", "INFO")},
    "loggers": {
        "django.server": {"level": "WARNING"},
        "fontTools": {"level": "WARNING"},  # WeasyPrint's font subsetting logs every table at INFO
    },
}
