from django.db import IntegrityError
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Standardize error responses without leaking internal tracebacks."""
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        return Response({"detail": detail, "error": "Validation error"}, status=status.HTTP_400_BAD_REQUEST)

    if isinstance(exc, IntegrityError):
        return Response(
            {"detail": "A database constraint prevented this operation (possible duplicate record).", "error": "IntegrityError"},
            status=status.HTTP_409_CONFLICT,
        )

    response = exception_handler(exc, context)
    if response is not None:
        return response

    return Response(
        {"detail": "An unexpected server error occurred. Please try again.", "error": "ServerError"},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
