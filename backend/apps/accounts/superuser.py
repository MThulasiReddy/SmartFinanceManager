import os
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import IntegrityError


@dataclass(frozen=True)
class SuperuserEnsureResult:
    status: str  # "created" | "skipped_exists" | "skipped_missing_env" | "skipped_username_conflict"
    message: str
    username: str | None = None


def ensure_initial_superuser(
    username: str | None = None,
    password: str | None = None,
    email: str | None = None,
    full_name: str | None = None,
) -> SuperuserEnsureResult:
    """Create a superuser from arguments or environment variables if none exists."""
    User = get_user_model()

    if User.objects.filter(is_superuser=True).exists():
        return SuperuserEnsureResult(
            status="skipped_exists",
            message="Superuser already exists; skipping automatic superuser creation.",
        )

    resolved_username = (
        username
        or os.getenv("DJANGO_SUPERUSER_USERNAME")
        or os.getenv("INITIAL_ADMIN_USERNAME")
        or ""
    ).strip()
    resolved_password = (
        password
        if password is not None and password != ""
        else (os.getenv("DJANGO_SUPERUSER_PASSWORD") or os.getenv("INITIAL_ADMIN_PASSWORD") or "")
    )
    resolved_email = (
        email
        if email is not None
        else (os.getenv("DJANGO_SUPERUSER_EMAIL") or os.getenv("INITIAL_ADMIN_EMAIL") or "")
    ).strip()
    resolved_full_name = (
        full_name
        or os.getenv("DJANGO_SUPERUSER_FULL_NAME")
        or os.getenv("INITIAL_ADMIN_FULL_NAME")
        or "Primary Administrator"
    ).strip()

    if not resolved_username or not resolved_password:
        return SuperuserEnsureResult(
            status="skipped_missing_env",
            message=(
                "No superuser exists yet, and DJANGO_SUPERUSER_USERNAME / "
                "DJANGO_SUPERUSER_PASSWORD are not set. Skipping superuser creation."
            ),
        )

    if User.objects.filter(username=resolved_username).exists():
        return SuperuserEnsureResult(
            status="skipped_username_conflict",
            username=resolved_username,
            message=(
                f"User '{resolved_username}' already exists without superuser privileges; "
                "skipping automatic superuser creation."
            ),
        )

    try:
        user = User.objects.create_superuser(
            username=resolved_username,
            email=resolved_email,
            password=resolved_password,
            full_name=resolved_full_name,
            role=User.Role.ADMIN,
        )
    except IntegrityError:
        if User.objects.filter(is_superuser=True).exists():
            return SuperuserEnsureResult(
                status="skipped_exists",
                message="Superuser already exists; skipping automatic superuser creation.",
            )
        return SuperuserEnsureResult(
            status="skipped_username_conflict",
            username=resolved_username,
            message=(
                f"User '{resolved_username}' already exists; "
                "skipping automatic superuser creation."
            ),
        )

    return SuperuserEnsureResult(
        status="created",
        username=user.username,
        message=f"Created initial superuser '{user.username}'.",
    )
