"""dm's `User` / `UserDetails` DTOs, built from the `Users` table."""

from datetime import datetime
from typing import Any, Optional

from application.services.dm.models import DmModel

# dm's UserRole [Flags]; every user has Guest (0), as `HasFlag(0)` is always true
_ROLES = (
    ("Guest", 0),
    ("Player", 1),
    ("Administrator", 1 << 1),
    ("NannyModerator", 1 << 2),
    ("RegularModerator", 1 << 3),
    ("SeniorModerator", 1 << 4),
)
ROLE_PLAYER = 1
ROLE_ADMINISTRATOR = 1 << 1


class Rating(DmModel):
    enabled: bool
    quality: int
    quantity: int


class User(DmModel):
    login: str
    roles: list[str]
    medium_picture_url: Optional[str] = None
    small_picture_url: Optional[str] = None
    status: Optional[str] = None
    rating: Rating
    online: Optional[datetime] = None
    name: Optional[str] = None
    location: Optional[str] = None
    registration: Optional[datetime] = None


class PagingSettings(DmModel):
    posts_per_page: int = 10
    comments_per_page: int = 10
    topics_per_page: int = 10
    messages_per_page: int = 10
    entities_per_page: int = 10


class UserSettings(DmModel):
    color_schema: str = "Modern"
    nanny_greetings_message: Optional[str] = None
    paging: PagingSettings = PagingSettings()


class UserDetails(User):
    icq: Optional[str] = None
    skype: Optional[str] = None
    original_picture_url: Optional[str] = None
    info: Optional[str] = None
    settings: UserSettings = UserSettings()


def roles(role: int) -> list[str]:
    return [name for name, flag in _ROLES if role & flag == flag]


def _general(user: Any) -> dict[str, Any]:
    return {
        "login": user.Login,
        "roles": roles(user.Role or 0),
        "medium_picture_url": user.MediumProfilePictureUrl,
        "small_picture_url": user.SmallProfilePictureUrl,
        "status": user.Status,
        "rating": Rating(enabled=not user.RatingDisabled, quality=user.QualityRating, quantity=user.QuantityRating),
        "online": user.LastVisitDate,
        "name": user.Name,
        "location": user.Location,
    }


def to_user(user: Any) -> User:
    """Dm maps users without the registration date everywhere but `GET /v1/account`."""
    return User(**_general(user))


def to_user_details(user: Any, settings: Optional[UserSettings] = None) -> UserDetails:
    return UserDetails(
        **_general(user),
        registration=user.RegistrationDate,
        icq=user.Icq,
        skype=user.Skype,
        original_picture_url=user.ProfilePictureUrl,
        info=user.Info,
        settings=settings or UserSettings(),
    )
