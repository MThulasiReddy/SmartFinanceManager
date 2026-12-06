from django.contrib.auth import get_user_model
from rest_framework import generics, permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.permissions import IsAdminRole
from .serializers import (
    ChangePasswordSerializer,
    CustomTokenObtainPairSerializer,
    StaffUserSerializer,
    UserProfileSerializer,
)

User = get_user_model()


class CustomLoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.user
        log_audit_event(
            actor=user,
            action=AuditLog.Action.LOGIN,
            entity_type="User",
            entity_id=str(user.id),
            description=f"User '{user.username}' ({user.role}) signed in.",
            request=request,
        )
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class CustomRefreshView(TokenRefreshView):
    pass


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get("refresh")
        if refresh_token:
            try:
                token = RefreshToken(refresh_token)
                token.blacklist()
            except TokenError:
                pass
        log_audit_event(
            actor=request.user,
            action=AuditLog.Action.LOGOUT,
            entity_type="User",
            entity_id=str(request.user.id),
            description=f"User '{request.user.username}' logged out.",
            request=request,
        )
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class ProfileView(generics.RetrieveUpdateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UserProfileSerializer

    def get_object(self):
        return self.request.user

    def update(self, request, *args, **kwargs):
        # Customers may view their profile via /me/ but cannot alter business exposure settings
        if not request.user.is_superuser and getattr(request.user, "role", None) == User.Role.CUSTOMER:
            return Response(
                {"detail": "Customers cannot edit business settings."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        before = UserProfileSerializer(self.request.user).data
        user = serializer.save()
        log_audit_event(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type="User",
            entity_id=str(user.id),
            description=f"Profile updated for '{user.username}'.",
            before_state=before,
            after_state=UserProfileSerializer(user).data,
            request=self.request,
        )


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password", "updated_at"])

        log_audit_event(
            actor=user,
            action=AuditLog.Action.PASSWORD_CHANGE,
            entity_type="User",
            entity_id=str(user.id),
            description=f"Password changed for '{user.username}'.",
            request=request,
        )
        return Response({"detail": "Password updated successfully."}, status=status.HTTP_200_OK)


class StaffManagementViewSet(viewsets.ModelViewSet):
    """Manage Admin, Staff, and (for superusers) all user accounts."""

    queryset = User.objects.filter(role__in=[User.Role.ADMIN, User.Role.STAFF])
    serializer_class = StaffUserSerializer
    permission_classes = [IsAdminRole]
    search_fields = ["username", "full_name", "email", "phone_number"]

    def get_queryset(self):
        if self.request.user.is_superuser and (
            self.request.query_params.get("all_users") == "true" or self.action != "list"
        ):
            return User.objects.all().order_by("username")
        return User.objects.filter(role__in=[User.Role.ADMIN, User.Role.STAFF]).order_by("username")

    def perform_create(self, serializer):
        created_user = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action=AuditLog.Action.CREATE,
            entity_type="User",
            entity_id=str(created_user.id),
            description=f"Created user '{created_user.username}' (role={created_user.role}, superuser={created_user.is_superuser}).",
            after_state={
                "username": created_user.username,
                "role": created_user.role,
                "is_superuser": created_user.is_superuser,
                "is_active": created_user.is_active,
            },
            request=self.request,
        )

    def perform_update(self, serializer):
        target = self.get_object()
        if not self.request.user.is_superuser and target.is_superuser:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Only a superuser can modify a superuser account.")
        before = {
            "role": target.role,
            "is_superuser": target.is_superuser,
            "is_active": target.is_active,
        }
        updated_user = serializer.save()
        log_audit_event(
            actor=self.request.user,
            action=AuditLog.Action.UPDATE,
            entity_type="User",
            entity_id=str(updated_user.id),
            description=f"Updated user '{updated_user.username}' (role={updated_user.role}, superuser={updated_user.is_superuser}).",
            before_state=before,
            after_state={
                "role": updated_user.role,
                "is_superuser": updated_user.is_superuser,
                "is_active": updated_user.is_active,
            },
            request=self.request,
        )

    def destroy(self, request, *args, **kwargs):
        target = self.get_object()
        if str(target.pk) == str(request.user.pk):
            return Response(
                {"detail": "You cannot delete your own signed-in account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if target.is_superuser and not request.user.is_superuser:
            return Response(
                {"detail": "Only a superuser can delete another superuser account."},
                status=status.HTTP_403_FORBIDDEN,
            )
        username = target.username
        target_id = str(target.id)
        role = target.role
        target.delete()
        log_audit_event(
            actor=request.user,
            action=AuditLog.Action.DELETE,
            entity_type="User",
            entity_id=target_id,
            description=f"Deleted user account '{username}' ({role}).",
            request=request,
        )
        return Response({"detail": f"User '{username}' deleted."}, status=status.HTTP_200_OK)
