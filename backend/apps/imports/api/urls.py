from typing import Any

from django.urls import path

from . import views

urlpatterns = [
    path("import-entities/", views.ImportEntitiesView.as_view(), name="import-entities"),
    path("import-templates/<str:entity>/", views.ImportTemplateView.as_view(), name="import-template"),
    path("import-exports/<str:entity>/", views.ImportExportView.as_view(), name="import-export"),
    path("import-jobs/", views.ImportJobViewSet.as_view({"get": "list", "post": "create"}), name="import-job-list"),
    path("import-jobs/<uuid:pk>/", views.ImportJobViewSet.as_view({"get": "retrieve"}), name="import-job-detail"),
]
ACTIONS: Any = (("rows", "get"), ("commit", "post"), ("discard", "post"), ("error-file", "get"))
for tail, method in ACTIONS:
    name = tail.replace("-", "_")
    path_ = path(
        f"import-jobs/<uuid:pk>/{tail}/", views.ImportJobViewSet.as_view({method: name}), name=f"import-job-{tail}"
    )
    urlpatterns.append(path_)
