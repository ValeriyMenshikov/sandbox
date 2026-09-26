from typing import Annotated, Optional

from fastapi import APIRouter, Header, Response, status
from fastapi.responses import JSONResponse

from application.dependency.fastapi_di import fastapi_inject
from application.services.account.exceptions import (
    ActivationTokenInvalidError,
    ForbiddenError,
    UnauthenticatedError,
    ValidationFailedError,
    WrongCredentialsError,
)
from application.services.account.schema import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
    UserEnvelope,
)
from application.services.account.service import AccountService

AUTH_TOKEN_HEADER = "X-Dm-Auth-Token"

dm_router = APIRouter(tags=["Account", "Login"])


def _validation_problem(errors: dict[str, list[str]]) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "type": "https://tools.ietf.org/html/rfc7231#section-6.5.1",
            "title": "One or more validation errors occurred.",
            "status": 400,
            "errors": errors,
        },
    )


def _problem(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"type": "about:blank", "title": detail, "status": status_code, "detail": detail},
    )


@dm_router.post("/v1/account", status_code=status.HTTP_201_CREATED)
@fastapi_inject
async def register(registration: Registration, account_service: AccountService, response: Response) -> Response:
    try:
        await account_service.register(registration)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    response.headers["Location"] = f"/v1/users/{registration.login}"
    # Must return the *injected* `response` here, not a fresh `Response(...)`: FastAPI only
    # merges the injected response's headers onto the final response when the handler returns
    # non-Response content (fastapi/routing.py's `get_request_handler`); if the handler returns
    # a `Response` instance directly, that instance is used as-is and the injected one --
    # along with the `Location` header just set on it -- is silently discarded. Also, that same
    # if-branch never consults the route decorator's `status_code=201` default (that only
    # applies in the non-Response-return branch), so the 201 has to be set explicitly here too,
    # or the injected `Response()`'s own default (200) would win.
    response.status_code = status.HTTP_201_CREATED
    return response


@dm_router.get("/v1/account", response_model=UserEnvelope)
@fastapi_inject
async def get_current(
    account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None
) -> UserEnvelope | JSONResponse:
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        return await account_service.get_current(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")


@dm_router.post("/v1/account/password", response_model=UserEnvelope)
@fastapi_inject
async def reset_password(request: ResetPasswordRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.reset_password(request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@dm_router.put("/v1/account/password", response_model=UserEnvelope)
@fastapi_inject
async def change_password(
    request: ChangePasswordRequest,
    account_service: AccountService,
    x_dm_auth_token: Annotated[Optional[str], Header()] = None,
) -> UserEnvelope | JSONResponse:
    try:
        if request.token:
            return await account_service.change_password_by_token(request)
        if x_dm_auth_token is None:
            raise ValidationFailedError({"old_password": ["Invalid"]})
        return await account_service.change_password_authenticated(x_dm_auth_token, request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    except UnauthenticatedError:
        return _validation_problem({"old_password": ["Invalid"]})


@dm_router.put("/v1/account/email", response_model=UserEnvelope)
@fastapi_inject
async def change_email(request: ChangeEmailRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.change_email(request.login, request.password, request.email)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


# Registered AFTER the other `PUT /v1/account/...` routes above (`password`, `email`), not before
# them, even though the C# source (AccountController.cs:61) declares `{token}` first. ASP.NET
# Core's router matches by segment *specificity* -- a literal segment always outranks a `{token}`
# parameter regardless of declaration order -- but Starlette's router matches in *registration*
# order with no specificity ranking. Registering this before the literal routes would make
# `PUT /v1/account/password` and `PUT /v1/account/email` both get silently swallowed by this
# handler (with `token="password"` / `token="email"`), which is exactly what happened here before
# this was reordered (caught by tests/unit/contract/test_account_contracts.py).
@dm_router.put("/v1/account/{token}", response_model=UserEnvelope)
@fastapi_inject
async def activate(token: str, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        envelope = await account_service.activate(token)
    except ActivationTokenInvalidError:
        return _problem(410, "Activation token is invalid! Address the technical support for further assistance")
    return envelope


@dm_router.post("/v1/account/login", response_model=UserEnvelope)
@fastapi_inject
async def login(
    credentials: LoginCredentials, account_service: AccountService, response: Response
) -> UserEnvelope | JSONResponse:
    try:
        envelope, token = await account_service.login(credentials)
    except WrongCredentialsError as exc:
        return _validation_problem({exc.field: [exc.message]})
    except ForbiddenError as exc:
        return _problem(403, exc.detail)
    response.headers[AUTH_TOKEN_HEADER] = token
    return envelope


@dm_router.delete("/v1/account/login", status_code=204)
@fastapi_inject
async def logout(
    account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None
) -> Response:
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)


@dm_router.delete("/v1/account/login/all", status_code=204)
@fastapi_inject
async def logout_all(
    account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None
) -> Response:
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        await account_service.logout_all(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")
    return Response(status_code=204)
