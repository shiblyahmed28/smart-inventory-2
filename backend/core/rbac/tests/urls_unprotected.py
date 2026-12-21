"""URL conf for the system-check test: one API view that forgot its permission, and one that is fine."""

from django.urls import path
from rest_framework.response import Response
from rest_framework.views import APIView

from core.common.api.permissions import IsAuthenticatedUser
from core.rbac.api.permissions import RequiresPermission


class Forgotten(APIView):  # keeps the project default (deny all)
    def get(self, request):
        return Response({})


class Fine(APIView):
    permission_classes = [IsAuthenticatedUser]

    def get(self, request):
        return Response({})


class NoCode(APIView):  # RequiresPermission without saying which permission
    permission_classes = [RequiresPermission]

    def get(self, request):
        return Response({})


urlpatterns = [
    path("api/v1/forgotten/", Forgotten.as_view()),
    path("api/v1/fine/", Fine.as_view()),
    path("api/v1/nocode/", NoCode.as_view()),
    path("api/health/live", Fine.as_view()),  # allow-listed prefix: not checked
]
