"""
Storage abstraction supporting Supabase Storage in production and local MEDIA_ROOT in dev.
Service-role keys remain strictly server-side.
"""
import urllib.request
import urllib.error
from pathlib import Path
from django.conf import settings
from django.core.files.storage import default_storage


def is_supabase_storage_configured() -> bool:
    return bool(settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY and settings.SUPABASE_STORAGE_BUCKET)


def store_file_bytes(relative_path: str, content: bytes, content_type: str = "application/octet-stream") -> str:
    """
    Upload bytes to Supabase Storage when configured, otherwise save to Django default_storage.
    Returns the stored relative path/key.
    """
    clean_path = relative_path.lstrip("/")
    if is_supabase_storage_configured():
        url = (
            f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/"
            f"{settings.SUPABASE_STORAGE_BUCKET}/{clean_path}"
        )
        req = urllib.request.Request(
            url,
            data=content,
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
                "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
                "Content-Type": content_type,
                "x-upsert": "true",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"Supabase upload failed with status {resp.status}")
        return clean_path

    # Local fallback inside MEDIA_ROOT
    from django.core.files.base import ContentFile

    if default_storage.exists(clean_path):
        default_storage.delete(clean_path)
    saved_name = default_storage.save(clean_path, ContentFile(content))
    return saved_name


def read_stored_bytes(relative_path: str) -> bytes:
    """Read bytes back from Supabase Storage or local MEDIA_ROOT."""
    clean_path = relative_path.lstrip("/")
    if is_supabase_storage_configured():
        url = (
            f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/"
            f"{settings.SUPABASE_STORAGE_BUCKET}/{clean_path}"
        )
        req = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
                "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read()

    with default_storage.open(clean_path, "rb") as f:
        return f.read()
