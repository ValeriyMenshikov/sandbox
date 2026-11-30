from fastapi import Depends

from application.clients.http.base import Configuration
from application.clients.http.dm_api_forum.apis.comment_api import CommentApi
from application.clients.http.dm_api_forum.apis.forum_api import ForumApi
from application.clients.http.dm_api_forum.apis.topic_api import TopicApi
from application.settings import Settings

# Only for the `dm_api_forum` proxy, which goes away in Фаза 4


def get_settings() -> Settings:
    return Settings()


async def get_http_forum_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ForumApi:
    return ForumApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))


async def get_http_comment_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CommentApi:
    return CommentApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))


async def get_http_topic_api(
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> TopicApi:
    return TopicApi(Configuration(host=settings.HTTP_API_FORUM, disable_log=settings.DISABLE_LOG))
