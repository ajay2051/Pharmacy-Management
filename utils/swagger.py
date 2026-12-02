"""Shared drf_yasg building blocks so each view's swagger_auto_schema stays short and consistent."""
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema


def _detail(description, example):
    return openapi.Schema(
        type=openapi.TYPE_OBJECT,
        description=description,
        properties={"detail": openapi.Schema(type=openapi.TYPE_STRING, example=example)},
    )


ERRORS = {
    400: openapi.Schema(
        type=openapi.TYPE_OBJECT,
        description="Field-specific validation errors",
        additional_properties=openapi.Schema(type=openapi.TYPE_ARRAY, items=openapi.Schema(type=openapi.TYPE_STRING)),
        example={"quantity": ["Ensure this value is greater than or equal to 1."]},
    ),
    401: _detail("Missing or invalid access token", "Authentication credentials were not provided."),
    403: _detail("Authenticated, but the role/branch is not allowed to do this", "You do not have permission to perform this action."),
    404: _detail("Not found, or belongs to a branch the caller cannot access", "Not found."),
    409: _detail("Conflict with current state (e.g. insufficient stock, record still referenced)", "This record is referenced by other data and cannot be deleted. Deactivate it instead."),
}

BRANCH_PARAM = openapi.Parameter("branch", openapi.IN_QUERY, description="Super Admin only: restrict results to this branch id", type=openapi.TYPE_INTEGER)
IDEMPOTENCY_HEADER = openapi.Parameter("Idempotency-Key", openapi.IN_HEADER, description="Unique key (max 100 chars) that makes retries safe", type=openapi.TYPE_STRING)


def api_doc(*, operation_id, description, tag, request_body=None, success=None, success_status=200, errors=(401, 403), extra_responses=None, manual_parameters=None):
    """swagger_auto_schema with the project's standard error responses attached."""
    responses = {}
    if success is not None:
        responses[success_status] = success
    for code in errors:
        responses[code] = ERRORS[code]
    responses.update(extra_responses or {})
    return swagger_auto_schema(
        operation_id=operation_id,
        operation_description=description,
        request_body=request_body,
        responses=responses,
        manual_parameters=manual_parameters,
        tags=[tag],
    )