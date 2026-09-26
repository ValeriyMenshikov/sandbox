from typing import Annotated

from fastapi import APIRouter, FastAPI, Header, HTTPException, Response, status

from application.dependency.fastapi_di import fastapi_inject
from application.services.account.exceptions import ForbiddenError, UnauthenticatedError, WrongCredentialsError
from application.services.account.schema import LoginCredentials, UserEnvelope
from application.services.account.service import AccountService

app = FastAPI(title="Auth API")

router = APIRouter(
    prefix="/auth",
    tags=["Auth"],
)


@router.post(
    path="/auth",
    summary="Авторизация",
    description="Метод для авторизации пользователя",
)
@fastapi_inject
async def auth(login_credentials: LoginCredentials, account_service: AccountService) -> UserEnvelope:
    try:
        envelope, token = await account_service.login(login_credentials)
    except WrongCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={exc.field: [exc.message]}) from None
    except ForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.detail) from None
    envelope.metadata = {"token": token}
    return envelope


@router.delete(
    path="/logout",
    summary="Выход",
    description="Метод для выхода пользователя",
)
@fastapi_inject
async def logout(
    account_service: AccountService,
    token: Annotated[str, Header(description="Авторизационный токен")],
) -> Response:
    try:
        await account_service.logout(token)
    except UnauthenticatedError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthenticated") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    path="/logout/all",
    summary="Выход",
    description="Метод для выхода пользователя со всех устройств",
)
@fastapi_inject
async def logout_all(
    account_service: AccountService,
    token: Annotated[str, Header(description="Авторизационный токен")],
) -> Response:
    try:
        await account_service.logout_all(token)
    except UnauthenticatedError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthenticated") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


app.include_router(router)
