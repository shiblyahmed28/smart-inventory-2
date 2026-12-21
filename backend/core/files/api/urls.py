from django.urls import path

from . import views

urlpatterns = [
    path(
        "organization-logo/",
        views.OrganizationLogoViewSet.as_view({"get": "retrieve", "put": "update", "delete": "destroy"}),
        name="organization-logo",
    ),
    path("attachments/", views.AttachmentViewSet.as_view({"get": "list", "post": "create"}), name="attachment-list"),
    path("attachments/<uuid:pk>/", views.AttachmentViewSet.as_view({"get": "retrieve"}), name="attachment-detail"),
    path(
        "attachments/<uuid:pk>/download-url/",
        views.AttachmentViewSet.as_view({"get": "download_url"}),
        name="attachment-download-url",
    ),
]
