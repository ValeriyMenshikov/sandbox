import dataclasses
import json

from nuke_di import Client

from application.clients.brokers.kafka.producer import KafkaProducer
from application.logger import LOGGER
from application.services.account.exceptions import ValidationFailedError
from application.services.account.schema import Registration
from application.services.account.service import AccountService
from application.services.register.exceptions import RegistrationError
from application.services.register.repository.register_analytics import RegisterAnalytics


@dataclasses.dataclass
class RegisterService(Client):
    account_service: AccountService
    register_analytics: RegisterAnalytics
    kafka_producer: KafkaProducer

    async def register(self, registration: Registration) -> None:
        try:
            await self.account_service.register(registration)
        except ValidationFailedError as e:
            LOGGER.warning(f"Error while registration: {e.errors}")
            # The whole dm error body, as when this service forwarded to dm
            problem = e.body()
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": problem,
                "error_type": "validation",
            }
            await self.register_analytics.set_event(
                request_data=registration.model_dump_json(), status_code=400, error_message=json.dumps(problem)
            )
            await self.kafka_producer.send(topic="register-events-errors", message=message)
            raise RegistrationError(message=json.dumps(problem)) from e
        except Exception as e:
            message = {
                "input_data": json.loads(registration.model_dump_json()),
                "error_message": str(e),
                "error_type": "unknown",
            }
            await self.kafka_producer.send(topic="register-events-errors", message=message)
        else:
            await self.register_analytics.set_event(
                request_data=registration.model_dump_json(), status_code=201, error_message=""
            )
