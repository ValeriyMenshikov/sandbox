import uuid
from datetime import datetime
from typing import Optional

from application.services.dm.models import DmModel
from application.services.dm.users import User


class Forum(DmModel):
    id: str
    unread_topics_count: int = 0


class LastTopicComment(DmModel):
    created: datetime
    author: User


class Topic(DmModel):
    id: uuid.UUID
    author: User
    created: datetime
    title: Optional[str] = None
    description: Optional[str] = None
    attached: Optional[bool] = None
    closed: Optional[bool] = None
    last_comment: Optional[LastTopicComment] = None
    comments_count: int = 0
    unread_comments_count: int = 0
    forum: Forum
    likes: list[User] = []


class Comment(DmModel):
    id: uuid.UUID
    author: User
    created: datetime
    updated: Optional[datetime] = None
    text: Optional[str] = None
    likes: list[User] = []


# Request bodies: dm binds the same DTOs it returns; the server-side fields are ignored


class TopicInput(DmModel):
    title: Optional[str] = None
    description: Optional[str] = None
    attached: Optional[bool] = None
    closed: Optional[bool] = None
    forum: Optional[Forum] = None


class CommentInput(DmModel):
    text: Optional[str] = None
