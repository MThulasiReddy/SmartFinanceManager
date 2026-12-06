from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ImportBatchViewSet, ImportRowUpdateView, ImportSheetUpdateView

router = DefaultRouter()
router.register("batches", ImportBatchViewSet, basename="import-batches")

urlpatterns = [
    path("rows/<uuid:pk>/", ImportRowUpdateView.as_view(), name="import-row-update"),
    path("sheets/<uuid:pk>/", ImportSheetUpdateView.as_view(), name="import-sheet-update"),
    path("", include(router.urls)),
]
