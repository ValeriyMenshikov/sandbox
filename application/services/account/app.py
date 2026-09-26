from typing import Annotated, Optional

from fastapi import APIRouter, FastAPI, Header, Response, status
from fastapi.responses import JSONResponse

from application.dependency.fastapi_di import fastapi_inject
from application.services.account.dm_app import AUTH_TOKEN_HEADER, _problem, _validation_problem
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

app = FastAPI(title="Account API (native)")
router = APIRouter(tags=["Account"])


@router.post("/account", status_code=status.HTTP_201_CREATED)
@fastapi_inject
async def register(registration: Registration, account_service: AccountService, response: Response) -> Response:
    try:
        await account_service.register(registration)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    # Same header-merging trap Task 12 hit: return the *injected* `response` with an explicit
    # `.status_code`, not a fresh `Response(...)` -- a returned `Response` instance bypasses
    # FastAPI's header-merge/decorator-status_code path entirely (see dm_app.py's register()).
    response.status_code = status.HTTP_201_CREATED
    return response


@router.get("/account", response_model=UserEnvelope)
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


@router.post("/account/password", response_model=UserEnvelope)
@fastapi_inject
async def reset_password(request: ResetPasswordRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.reset_password(request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@router.put("/account/password", response_model=UserEnvelope)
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


@router.put("/account/email", response_model=UserEnvelope)
@fastapi_inject
async def change_email(request: ChangeEmailRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.change_email(request.login, request.password, request.email)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


# Registered AFTER the other `PUT /account/...` routes above (`password`, `email`), not before
# them, even though the C# source (AccountController.cs:61) declares `{token}` first. ASP.NET
# Core's router matches by segment *specificity* -- a literal segment always outranks a `{token}`
# parameter regardless of declaration order -- but Starlette's router matches in *registration*
# order with no specificity ranking. Registering this before the literal routes would make
# `PUT /account/password` and `PUT /account/email` both get silently swallowed by this handler
# (with `token="password"` / `token="email"`), which is exactly what happened here before this was
# reordered (same bug as dm_app.py's `activate`, caught by tests/unit/contract/test_account_contracts.py
# for the dm-surface router; see test_sandbox_app.py for this router's regression coverage).
@router.put("/account/{token}", response_model=UserEnvelope)
@fastapi_inject
async def activate(token: str, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.activate(token)
    except ActivationTokenInvalidError:
        return _problem(410, "Activation token is invalid! Address the technical support for further assistance")


@router.post("/account/login", response_model=UserEnvelope)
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


@router.delete("/account/login", status_code=204)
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


@router.delete("/account/login/all", status_code=204)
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


app.include_router(router)
