from django.urls import path

from core.rbac.tests.urls_unprotected import Fine

urlpatterns = [path("api/v1/fine/", Fine.as_view())]
