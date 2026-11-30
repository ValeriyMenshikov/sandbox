import uuid
from datetime import datetime, timezone
from typing import Any

from application.clients.db.pg.dm.orm_models import User


def orm_user(**fields: Any) -> Any:
    """A `Users` row with dm's defaults for a registered player; `fields` override them."""
    values: dict[str, Any] = {
        "UserId": uuid.uuid4(),
        "Login": "alice",
        "Email": "alice@example.invalid",
        "RegistrationDate": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "Role": 1,
        "AccessPolicy": 0,
        "RatingDisabled": False,
        "QualityRating": 0,
        "QuantityRating": 0,
        "Activated": True,
        "CanMerge": False,
        "IsRemoved": False,
        "PasswordHash": "",
        **fields,
    }
    return User(**values)
