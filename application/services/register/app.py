import json
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    status,
)
from starlette.responses import JSONResponse

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.http.dm_api_account.apis.account_api import Registration
from application.dependency.dependency import (
    get_kafka_producer,
    get_register_service,
)
from application.dependency.fastapi_di import fastapi_inject
from application.services.account.exceptions import ActivationTokenInvalidError
from application.services.account.schema import UserEnvelope
from application.services.account.service import AccountService
from application.services.register.exceptions import RegistrationError
from application.services.register.service import RegisterService

app = FastAPI(title="Register API")
router = APIRouter(prefix="/user", tags=["Account"])


@router.post(
    path="/register",
    summary="Регистрация пользователя",
    description="""
    Метод для регистрации пользователя,
    после успешного выполнения на почтовый сервер будет отправлено письмо для подтверждения регистрации,
    с помощью токена необходимо подтвердить регистрацию в методе activate""",
    # noqa: W291
    status_code=status.HTTP_201_CREATED,
)
async def register(
    registration: Registration,
    register_service: RegisterService = Depends(get_register_service),  # noqa: B008
) -> JSONResponse:
    try:
        await register_service.register(registration=registration)
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={"message": "User has been registered and expects confirmation by e-mail"},
        )
    except RegistrationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=json.loads(e.message),
        ) from e


@router.post(
    path="/async-register",
    summary="Асинхронная регистрация пользователя",
    description="""
    Метод для асинхронной регистрации пользователя, при регистрации, отправляется сообщение в Kafka в топик email,
    в случае успешного выполнения на почтовый сервер будет отправлено письмо для подтверждения регистрации,
    с помощью токена необходимо подтвердить регистрацию в методе activate""",
    # noqa: W291
    status_code=status.HTTP_201_CREATED,
)
async def async_register(
    registration: Registration,
    kafka_producer: Annotated[KafkaProducer, Depends(get_kafka_producer)],
) -> JSONResponse:
    try:
        await kafka_producer.send(
            topic="register-events", message=json.loads(registration.model_dump_json(by_alias=True))
        )
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={
                "message": "User has been add to queue for registration if success expects confirmation by e-mail"
            },
        )
    except RegistrationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=json.loads(e.message),
        ) from e


@router.put(
    path="/activate",
    summary="Подтвердить регистрацию",
    description="Метод для подтверждения регистрации пользователя с помощью токена из письма.",
)
@fastapi_inject
async def activate(token: str, account_service: AccountService) -> UserEnvelope:
    try:
        return await account_service.activate(token)
    except ActivationTokenInvalidError:
        raise HTTPException(
            status_code=410,
            detail="Activation token is invalid! Address the technical support for further assistance",
        ) from None


app.include_router(router)
