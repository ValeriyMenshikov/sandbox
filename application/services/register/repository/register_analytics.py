import datetime
import uuid

from aiochclient import Record
from nuke_di import Client

from application.data_access.ch.access import ClickHouseClient
from application.settings import Settings


class RegisterAnalytics(Client):
    def __init__(self, ch_client: ClickHouseClient) -> None:
        self.ch_client = ch_client
        self.settings = Settings()

    async def set_event(self, request_data: str, status_code: int, error_message: str) -> None:
        event_time = datetime.datetime.now()
        event_time_str = event_time.strftime("%Y-%m-%d %H:%M:%S")
        # Values go through `params=`, which escapes them; CH_DB is a setting
        query = (
            f"INSERT INTO {self.settings.CH_DB}.user_registration_events ("  # noqa: S608
            "id, request_data, status_code, error_message, event_time"
            ") VALUES ({id}, {request_data}, {status_code}, {error_message}, {event_time});"
        )
        try:
            await self.ch_client.connection.execute(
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
        return await self.ch_client.connection.fetch(query=query)
