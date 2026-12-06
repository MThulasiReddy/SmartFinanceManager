from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DeadlinesBoardView, LoanViewSet

router = DefaultRouter()
router.register("", LoanViewSet, basename="loans")

urlpatterns = [
    path("deadlines/", DeadlinesBoardView.as_view(), name="loan-deadlines"),
    path("", include(router.urls)),
]
