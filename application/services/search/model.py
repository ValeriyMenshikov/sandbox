"""The dm's search entities: `SearchEntityType`, the indexed document and the forum policy -> role mapping."""

import uuid
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Optional

INDEX_NAME = "dm_search"
EMPTY_GUID = str(uuid.UUID(int=0))


class SearchEntityType(IntEnum):
    UNKNOWN = 0
    FORUM_TOPIC = 1
    FORUM_COMMENT = 2
    GAME = 3
    USER = 4

    @property
    def dm_name(self) -> str:
        """The name System.Text.Json writes for the enum of the gRPC contract (FORUM_TOPIC -> ForumTopic)."""
        return "".join(part.capitalize() for part in self.name.split("_"))


# dm's UserRole flags
ROLE_GUEST, ROLE_PLAYER, ROLE_ADMINISTRATOR, ROLE_NANNY, ROLE_REGULAR, ROLE_SENIOR = 0, 1, 2, 4, 8, 16
ALL_ROLES = (ROLE_GUEST, ROLE_PLAYER, ROLE_ADMINISTRATOR, ROLE_NANNY, ROLE_REGULAR, ROLE_SENIOR)

# dm's ForumAccessPolicy flags
_POLICY_ADMINISTRATOR, _POLICY_SENIOR, _POLICY_NANNY, _POLICY_FORUM_MODERATOR, _POLICY_GUEST = 1, 2, 8, 16, 64


def authorized_roles(view_policy: int) -> list[int]:
    """The dm's ForumAccessPolicyExtension.GetAuthorizedRoles: note the `RegularModerator` policy flag is not read."""
    roles: list[int] = []
    if view_policy & _POLICY_GUEST:
        roles += [ROLE_GUEST, ROLE_PLAYER]
    if view_policy & _POLICY_NANNY:
        roles.append(ROLE_NANNY)
    if view_policy & _POLICY_FORUM_MODERATOR:
        roles.append(ROLE_REGULAR)
    if view_policy & _POLICY_SENIOR:
        roles.append(ROLE_SENIOR)
    if view_policy & _POLICY_ADMINISTRATOR:
        roles.append(ROLE_ADMINISTRATOR)
    return roles


def atomic_roles(role: int) -> list[int]:
    """`Enum.GetValues<UserRole>().Where(identity.User.Role.HasFlag)`: Guest (0) is always among them."""
    return [r for r in ALL_ROLES if role & r == r]


@dataclass
class SearchDocument:
    """The dm's `SearchEntity`, written to the index camelCase; `id` is also the document `_id`."""

    id: uuid.UUID
    entity_type: SearchEntityType
    parent_id: Optional[uuid.UUID] = None
    title: Optional[str] = None
    text: Optional[str] = None
    authorized_roles: Optional[list[int]] = None

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "id": str(self.id),
            "parentEntityId": str(self.parent_id) if self.parent_id else EMPTY_GUID,
            "entityType": int(self.entity_type),
        }
        for key, value in (("title", self.title), ("text", self.text), ("authorizedRoles", self.authorized_roles)):
            if value is not None:
                body[key] = value
        return body


@dataclass
class FoundEntity:
    id: uuid.UUID
    type: SearchEntityType
    found_title: str
    original_title: str
    found_text: str
