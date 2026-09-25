import dataclasses
import datetime
import uuid

from aiochclient import ChClient, Record

from application.settings import Settings


@dataclasses.dataclass
class RegisterAnalytics:
    ch_client: ChClient
    settings: Settings

    async def set_event(self, request_data: str, status_code: int, error_message: str) -> None:
        event_time = datetime.datetime.now()
        event_time_str = event_time.strftime("%Y-%m-%d %H:%M:%S")
        # Bug fix: request_data/error_message were interpolated directly into the SQL text with
        # no escaping at all (unlike admin_repository.py's manual quote-doubling) -- any single
        # quote in either value broke the query, and arbitrary input was a live SQL injection
        # vector. Switched to aiochclient's own params= substitution (see ChClient.execute
        # docstring), which escapes values safely; CH_DB is a trusted setting, not user input.
        query = (
            f"INSERT INTO {self.settings.CH_DB}.user_registration_events ("  # noqa: S608
            "id, request_data, status_code, error_message, event_time"
            ") VALUES ({id}, {request_data}, {status_code}, {error_message}, {event_time});"
        )
        try:
            await self.ch_client.execute(
                query=query,
                params={
                    "id": str(uuid.uuid4()),
                    "request_data": request_data,
                    "status_code": status_code,
                    "error_message": error_message,
                    "event_time": event_time_str,
                },
            )
        except Exception as e:
            print(e)

    async def get_events(self) -> list[Record]:
        query = f"SELECT * FROM {self.settings.CH_DB}.user_registration_events"  # noqa: S608
        return await self.ch_client.fetch(query=query)
