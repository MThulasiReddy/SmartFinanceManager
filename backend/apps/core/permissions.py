from rest_framework.permissions import BasePermission


class IsSuperuser(BasePermission):
    """Allows access strictly to authenticated Django superusers."""

    message = "Superuser privileges are required for this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_superuser)


class IsAdminRole(BasePermission):
    """Allows access only to authenticated users with ADMIN role or superuser."""

    message = "Administrator privileges are required for this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_superuser or getattr(user, "role", None) == "ADMIN")
        )


class IsAdminOrStaff(BasePermission):
    """Allows access only to internal ADMIN or STAFF users (blocks CUSTOMER portal users)."""

    message = "Internal staff or administrator access is required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_superuser or getattr(user, "role", None) in ("ADMIN", "STAFF"))
        )


class IsAdminOrStaffReadOnly(BasePermission):
    """Admins have full access; staff may read safe methods; CUSTOMER users are denied."""

    message = "Internal staff or administrator access is required."

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        role = getattr(user, "role", None)
        if user.is_superuser or role == "ADMIN":
            return True
        if role == "STAFF":
            return request.method in ("GET", "HEAD", "OPTIONS")
        return False


class IsCustomerUser(BasePermission):
    """Allows access strictly to authenticated CUSTOMER users linked to a Customer profile."""

    message = "Customer portal access required."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "role", None) == "CUSTOMER"
            and hasattr(user, "customer_profile")
        )
