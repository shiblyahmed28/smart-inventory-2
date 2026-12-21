"""The Celery app (D-011). Worker: `celery -A config worker`; schedules: `celery -A config beat`.

Settings come from `django.conf.settings` with the `CELERY_` prefix (see config/settings/base.py). Tasks live in each
app's `tasks.py` and are discovered automatically.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("smart_inventory")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
