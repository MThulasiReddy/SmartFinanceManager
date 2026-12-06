from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ChangePasswordView,
    CustomLoginView,
    CustomRefreshView,
    LogoutView,
    ProfileView,
    StaffManagementViewSet,
)

router = DefaultRouter()
router.register("staff", StaffManagementViewSet, basename="staff")

urlpatterns = [
    path("login/", CustomLoginView.as_view(), name="auth-login"),
    path("refresh/", CustomRefreshView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", ProfileView.as_view(), name="auth-me"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("", include(router.urls)),
]
