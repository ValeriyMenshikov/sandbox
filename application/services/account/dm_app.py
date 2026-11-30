from typing import Annotated, Optional

from fastapi import FastAPI, Header, Response, status
from fastapi.responses import JSONResponse
from nuke_di.fastapi import ClientRouter

from application.services.account.exceptions import UnauthenticatedError, ValidationFailedError
from application.services.account.schema import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    LoginCredentials,
    Registration,
    ResetPasswordRequest,
    UserDetailsEnvelope,
    UserEnvelope,
)
from application.services.account.service import AccountService
from application.services.dm import problems
from application.services.dm.models import dm_json

AUTH_TOKEN_HEADER = "X-Dm-Auth-Token"
AuthToken = Annotated[Optional[str], Header(alias=AUTH_TOKEN_HEADER)]

# dm's AccountController and LoginController: served on the dm surface (:5051) and as `accountV1` (:8085)
dm_router = ClientRouter()


@dm_router.post("/v1/account", status_code=status.HTTP_201_CREATED, tags=["Account"])
async def register(registration: Registration, account_service: AccountService) -> Response:
    await account_service.register(registration)
    return Response(status_code=status.HTTP_201_CREATED, headers={"Location": f"/v1/users/{registration.login}"})


@dm_router.get("/v1/account", response_model=UserDetailsEnvelope, tags=["Account"])
async def get_current(account_service: AccountService, x_dm_auth_token: AuthToken = None) -> JSONResponse:
    if x_dm_auth_token is None:
        raise UnauthenticatedError()
    return dm_json(await account_service.get_current(x_dm_auth_token))


@dm_router.post("/v1/account/password", response_model=UserEnvelope, tags=["Account"])
async def reset_password(request: ResetPasswordRequest, account_service: AccountService) -> JSONResponse:
    return dm_json(await account_service.reset_password(request))


@dm_router.put("/v1/account/password", response_model=UserEnvelope, tags=["Account"])
async def change_password(
    request: ChangePasswordRequest, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    if request.token:
        return dm_json(await account_service.change_password_by_token(request))
    if x_dm_auth_token is None:
        raise ValidationFailedError({"OldPassword": ["Invalid"]})
    try:
        return dm_json(await account_service.change_password_authenticated(x_dm_auth_token, request))
    except UnauthenticatedError:
        raise ValidationFailedError({"OldPassword": ["Invalid"]}) from None


@dm_router.put("/v1/account/email", response_model=UserEnvelope, tags=["Account"])
async def change_email(request: ChangeEmailRequest, account_service: AccountService) -> JSONResponse:
    return dm_json(await account_service.change_email(request.login, request.password, request.email))


# After `PUT .../password` and `.../email`: Starlette matches routes in registration order, so `{token}` first
# would swallow them
@dm_router.put("/v1/account/{token}", response_model=UserEnvelope, tags=["Account"])
async def activate(token: str, account_service: AccountService) -> JSONResponse:
    return dm_json(await account_service.activate(token))


@dm_router.post("/v1/account/login", response_model=UserEnvelope, tags=["Login"])
async def login(credentials: LoginCredentials, account_service: AccountService) -> JSONResponse:
    envelope, token = await account_service.login(credentials)
    return dm_json(envelope, headers={AUTH_TOKEN_HEADER: token})


@dm_router.delete("/v1/account/login", status_code=204, tags=["Login"])
async def logout(account_service: AccountService, x_dm_auth_token: AuthToken = None) -> Response:
    if x_dm_auth_token is None:
        raise UnauthenticatedError()
    await account_service.logout(x_dm_auth_token)
    return Response(status_code=204)


@dm_router.delete("/v1/account/login/all", status_code=204, tags=["Login"])
async def logout_all(account_service: AccountService, x_dm_auth_token: AuthToken = None) -> Response:
    if x_dm_auth_token is None:
        raise UnauthenticatedError()
    await account_service.logout_all(x_dm_auth_token)
    return Response(status_code=204)


def create_app() -> FastAPI:
    """`accountV1` on the sandbox surface: the same routes as the dm surface."""
    app = FastAPI(title="Account API v1 (dm)")
    problems.install(app)
    app.include_router(dm_router)
    return app
