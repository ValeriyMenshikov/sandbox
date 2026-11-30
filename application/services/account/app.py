from typing import Annotated, Optional

from fastapi import FastAPI, Header, Response, status
from fastapi.responses import JSONResponse
from nuke_di.fastapi import ClientRouter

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
router = ClientRouter(tags=["Account"])


@router.post("/", status_code=status.HTTP_201_CREATED)
async def register(registration: Registration, account_service: AccountService, response: Response) -> Response:
    try:
        await account_service.register(registration)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)
    # Same as dm_app.register: the injected response, with its status set explicitly
    response.status_code = status.HTTP_201_CREATED
    return response


@router.get("/", response_model=UserEnvelope)
async def get_current(
    account_service: AccountService, x_dm_auth_token: Annotated[Optional[str], Header()] = None
) -> UserEnvelope | JSONResponse:
    if x_dm_auth_token is None:
        return _problem(401, "User must be authenticated")
    try:
        return await account_service.get_current(x_dm_auth_token)
    except UnauthenticatedError:
        return _problem(401, "User must be authenticated")


@router.post("/password", response_model=UserEnvelope)
async def reset_password(request: ResetPasswordRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.reset_password(request)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


@router.put("/password", response_model=UserEnvelope)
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


@router.put("/email", response_model=UserEnvelope)
async def change_email(request: ChangeEmailRequest, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.change_email(request.login, request.password, request.email)
    except ValidationFailedError as exc:
        return _validation_problem(exc.errors)


# After `PUT /password` and `/email`, as in dm_app: Starlette matches routes in registration order
@router.put("/{token}", response_model=UserEnvelope)
async def activate(token: str, account_service: AccountService) -> UserEnvelope | JSONResponse:
    try:
        return await account_service.activate(token)
    except ActivationTokenInvalidError:
        return _problem(410, "Activation token is invalid! Address the technical support for further assistance")


@router.post("/login", response_model=UserEnvelope)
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


@router.delete("/login", status_code=204)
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


@router.delete("/login/all", status_code=204)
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
