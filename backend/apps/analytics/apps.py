from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    name = "apps.analytics"
    label = "analytics"
    verbose_name = "Dashboards and reports"

    def ready(self) -> None:
        from .reports import activity, custody, flows, requisitions, standing, stock  # noqa: F401  (they register)
