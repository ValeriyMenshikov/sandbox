import dataclasses
import json

from application.clients.brokers.kafka.producer import KafkaProducer
from application.clients.http.dm_api_account.models.api_models import Registration as DmRegistration
from application.logger import LOGGER
from application.services.account.exceptions import ValidationFailedError
from application.services.account.schema import Registration as AccountRegistration
from application.services.account.service import AccountService
from application.services.register.exceptions import RegistrationError
from application.services.register.repository.register_analytics import RegisterAnalytics


@dataclasses.dataclass
class RegisterService:
    account_service: AccountService
    register_analytics: RegisterAnalytics
    kafka_producer: KafkaProducer

    async def register(self, registration: DmRegistration) -> None:
        try:
            await self.account_service.register(
                AccountRegistration(
                    # `DmRegistration`'s fields are `Optional[str]` (the OLD proxy model, still the
                    # real wire type FastAPI/Kafka hand this method -- see the corrected scope note
                    # on the parameter type); the native `AccountRegistration` requires plain `str`.
                    # `or ""` satisfies that without changing behavior: `AccountService.register()`'s
                    # own validation treats `None` and `""` identically (`if not registration.login`
                    # -> the same "Empty" error either way), so coalescing here loses nothing.
                    login=registration.login or "",
                    email=registration.email or "",
                    password=registration.password or "",
                )
            )
        except ValidationFailedError as e:
            LOGGER.warning(f"Error while registration: {e.errors}")
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": e.errors,
                "error_type": "validation",
            }
            await self.register_analytics.set_event(
                request_data=registration.json(), status_code=400, error_message=json.dumps(e.errors)
            )
            await self.kafka_producer.send(topic="register-events-errors", message=message)
            raise RegistrationError(message=json.dumps(e.errors)) from e
        except Exception as e:
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": str(e),
                "error_type": "unknown",
            }
            await self.kafka_producer.send(topic="register-events-errors", message=message)
        else:
            await self.register_analytics.set_event(request_data=registration.json(), status_code=201, error_message="")
