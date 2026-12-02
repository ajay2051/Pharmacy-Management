from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError, RestrictedError
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class Conflict(APIException):
    status_code = 409
    default_detail = "The request conflicts with the current state of the resource."
    default_code = "conflict"


class InsufficientStock(Conflict):
    default_detail = "Insufficient stock."
    default_code = "insufficient_stock"


def custom_exception_handler(exc, context):
    """Map database-level protection errors to clean 4xx responses instead of 500s."""
    if isinstance(exc, (ProtectedError, RestrictedError)):
        exc = Conflict("This record is referenced by other data and cannot be deleted. Deactivate it instead.")
    elif isinstance(exc, DjangoValidationError):
        exc = ValidationError(detail=exc.message_dict if hasattr(exc, "error_dict") else exc.messages)
    return exception_handler(exc, context)