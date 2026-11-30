"""dm's error bodies: ASP.NET Core ProblemDetails, as dm's ErrorHandlingMiddleware writes them."""

import secrets
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# ASP.NET Core 6 ClientErrorMapping; other statuses (410 among them) get no `type`
_TYPES = {
    400: "https://tools.ietf.org/html/rfc7231#section-6.5.1",
    401: "https://tools.ietf.org/html/rfc7235#section-3.1",
    403: "https://tools.ietf.org/html/rfc7231#section-6.5.3",
    404: "https://tools.ietf.org/html/rfc7231#section-6.5.4",
    405: "https://tools.ietf.org/html/rfc7231#section-6.5.5",
    406: "https://tools.ietf.org/html/rfc7231#section-6.5.6",
    409: "https://tools.ietf.org/html/rfc7231#section-6.5.8",
    415: "https://tools.ietf.org/html/rfc7231#section-6.5.13",
    422: "https://tools.ietf.org/html/rfc4918#section-11.2",
    500: "https://tools.ietf.org/html/rfc7231#section-6.6.1",
}
BAD_REQUEST_TITLE = "One or more validation errors occurred."
VALIDATION_FAILED_TITLE = "Validation failed"
UNAUTHENTICATED = "User must be authenticated"


def trace_id() -> str:
    return f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-00"


def problem(status: int, title: str) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if status in _TYPES:
        body["type"] = _TYPES[status]
    body.update(title=title, status=status, traceId=trace_id())
    return body


def validation_problem(errors: dict[str, list[str]], title: str = BAD_REQUEST_TITLE) -> dict[str, Any]:
    return {**problem(400, title), "errors": errors}


class DmError(Exception):
    """An error dm answers with ProblemDetails (dm's HttpException)."""

    def __init__(self, status: int, title: str) -> None:
        super().__init__(title)
        self.status = status
        self.title = title

    def body(self) -> dict[str, Any]:
        return problem(self.status, self.title)


class DmBadRequestError(DmError):
    """dm's HttpBadRequestException: field errors under the default title."""

    def __init__(self, errors: dict[str, list[str]], title: str = BAD_REQUEST_TITLE) -> None:
        super().__init__(400, title)
        self.errors = errors

    def body(self) -> dict[str, Any]:
        return validation_problem(self.errors, self.title)


class DmValidationError(DmBadRequestError):
    """A FluentValidation failure: keys are dm's PascalCase property names."""

    def __init__(self, errors: dict[str, list[str]]) -> None:
        super().__init__(errors, VALIDATION_FAILED_TITLE)


def error_response(exc: DmError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.body())


async def _dm_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DmError)
    return error_response(exc)


async def _request_validation_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors: dict[str, list[str]] = {}
    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"][1:]) or "$"
        errors.setdefault(field, []).append(error["msg"])
    return JSONResponse(status_code=400, content=validation_problem(errors))


def install(app: FastAPI) -> None:
    """Answer dm errors and malformed requests the way dm does, on `app`."""
    app.add_exception_handler(DmError, _dm_error)
    app.add_exception_handler(RequestValidationError, _request_validation_error)
