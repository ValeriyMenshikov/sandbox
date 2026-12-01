"""dm's EventType: the routing key on `dm.events` and the numeric type in the message body."""

from enum import Enum


class Event(Enum):
    NEW_USER = ("community.user.registered", 1)
    ACTIVATED_USER = ("community.user.activated", 2)
    NEW_FORUM_TOPIC = ("forum.topic.created", 101)
    CHANGED_FORUM_TOPIC = ("forum.topic.changed", 102)
    DELETED_FORUM_TOPIC = ("forum.topic.deleted", 103)
    LIKED_TOPIC = ("forum.topic.liked", 104)
    NEW_FORUM_COMMENT = ("forum.comment.created", 111)
    CHANGED_FORUM_COMMENT = ("forum.comment.changed", 112)
    DELETED_FORUM_COMMENT = ("forum.comment.deleted", 113)
    LIKED_FORUM_COMMENT = ("forum.comment.liked", 114)
    NEW_CHARACTER = ("game.character.created", 361)

    @property
    def routing_key(self) -> str:
        return self.value[0]

    @property
    def type(self) -> int:
        return self.value[1]
