import uuid
from typing import Annotated, Any, Optional

from fastapi import FastAPI, Header, Response
from fastapi.responses import JSONResponse
from nuke_di.fastapi import ClientRouter

from application.services.account.dm_app import AuthToken
from application.services.account.service import AccountService
from application.services.dm import problems
from application.services.dm.bbtext import RENDER_MODE_HEADER
from application.services.dm.models import Envelope, ListEnvelope, dm_json
from application.services.dm.users import User
from application.services.forum.schema import Comment, CommentInput, Forum, Topic, TopicInput
from application.services.forum.service import ForumService

RenderMode = Annotated[Optional[str], Header(alias=RENDER_MODE_HEADER)]

# dm's ForumController, TopicController and CommentController: served on the dm surface (:5051) and as `forum` (:8085)
forum_router = ClientRouter()


async def _user(account_service: AccountService, token: Optional[str]) -> Optional[Any]:
    return await account_service.authenticate(token)


@forum_router.get("/v1/fora", response_model=ListEnvelope[Forum], tags=["Forum"])
async def get_fora(
    forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    fora = await forum_service.fora(await _user(account_service, x_dm_auth_token))
    return dm_json(ListEnvelope[Forum](resources=fora))


@forum_router.get("/v1/fora/{id}", response_model=Envelope[Forum], tags=["Forum"])
async def get_forum(
    id: str, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    forum = await forum_service.forum(id, await _user(account_service, x_dm_auth_token))
    return dm_json(Envelope[Forum](resource=forum))


@forum_router.delete("/v1/fora/{id}/comments/unread", status_code=204, tags=["Forum"])
async def read_forum_comments(
    id: str, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.mark_forum_read(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


@forum_router.get("/v1/fora/{id}/moderators", response_model=ListEnvelope[User], tags=["Forum"])
async def get_moderators(
    id: str, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    moderators = await forum_service.moderators(id, await _user(account_service, x_dm_auth_token))
    return dm_json(ListEnvelope[User](resources=moderators))


@forum_router.get("/v1/fora/{id}/topics", response_model=ListEnvelope[Topic], tags=["Forum"])
async def get_topics(
    id: str,
    forum_service: ForumService,
    account_service: AccountService,
    attached: bool = False,
    skip: Optional[int] = None,
    number: Optional[int] = None,
    size: Optional[int] = None,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    topics, paging = await forum_service.topics(id, user, x_dm_bb_render_mode, attached, skip, number, size)
    return dm_json(ListEnvelope[Topic](resources=topics, paging=paging))


@forum_router.post("/v1/fora/{id}/topics", status_code=201, response_model=Envelope[Topic], tags=["Forum"])
async def post_topic(
    id: str,
    topic: TopicInput,
    forum_service: ForumService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    created = await forum_service.create_topic(id, topic, user, x_dm_bb_render_mode)
    return dm_json(Envelope[Topic](resource=created), 201, {"Location": f"/v1/topics/{created.id}"})


@forum_router.get("/v1/topics/{id}", response_model=Envelope[Topic], tags=["Topic"])
async def get_topic(
    id: uuid.UUID,
    forum_service: ForumService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    return dm_json(Envelope[Topic](resource=await forum_service.topic(id, user, x_dm_bb_render_mode)))


@forum_router.patch("/v1/topics/{id}", response_model=Envelope[Topic], tags=["Topic"])
async def put_topic(
    id: uuid.UUID,
    topic: TopicInput,
    forum_service: ForumService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    updated = await forum_service.update_topic(id, topic, user, x_dm_bb_render_mode)
    return dm_json(Envelope[Topic](resource=updated))


@forum_router.delete("/v1/topics/{id}", status_code=204, tags=["Topic"])
async def delete_topic(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.delete_topic(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


@forum_router.post("/v1/topics/{id}/likes", status_code=201, response_model=Envelope[User], tags=["Topic"])
async def post_topic_like(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    user = await forum_service.like_topic(id, await _user(account_service, x_dm_auth_token))
    return dm_json(Envelope[User](resource=user), 201, {"Location": f"/v1/topics/{id}"})


@forum_router.delete("/v1/topics/{id}/likes", status_code=204, tags=["Topic"])
async def delete_topic_like(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.dislike_topic(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


@forum_router.get("/v1/topics/{id}/comments", response_model=ListEnvelope[Comment], tags=["Topic"])
async def get_forum_comments(
    id: uuid.UUID,
    forum_service: ForumService,
    account_service: AccountService,
    skip: Optional[int] = None,
    number: Optional[int] = None,
    size: Optional[int] = None,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    comments, paging = await forum_service.comments(id, user, x_dm_bb_render_mode, skip, number, size)
    return dm_json(ListEnvelope[Comment](resources=comments, paging=paging))


@forum_router.post("/v1/topics/{id}/comments", status_code=201, response_model=Envelope[Comment], tags=["Topic"])
async def post_forum_comment(
    id: uuid.UUID,
    comment: CommentInput,
    forum_service: ForumService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    created = await forum_service.create_comment(id, comment, user, x_dm_bb_render_mode)
    return dm_json(Envelope[Comment](resource=created), 201, {"Location": f"/v1/forum/comments/{created.id}"})


@forum_router.delete("/v1/topics/{id}/comments/unread", status_code=204, tags=["Topic"])
async def read_topic_comments(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.mark_topic_read(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


@forum_router.get("/v1/forum/comments/{id}", response_model=Envelope[Comment], tags=["Comment"])
async def get_forum_comment(
    id: uuid.UUID, forum_service: ForumService, x_dm_bb_render_mode: RenderMode = None
) -> JSONResponse:
    return dm_json(Envelope[Comment](resource=await forum_service.comment(id, x_dm_bb_render_mode)))


@forum_router.patch("/v1/forum/comments/{id}", response_model=Envelope[Comment], tags=["Comment"])
async def put_forum_comment(
    id: uuid.UUID,
    comment: CommentInput,
    forum_service: ForumService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
    x_dm_bb_render_mode: RenderMode = None,
) -> JSONResponse:
    user = await _user(account_service, x_dm_auth_token)
    updated = await forum_service.update_comment(id, comment, user, x_dm_bb_render_mode)
    return dm_json(Envelope[Comment](resource=updated))


@forum_router.delete("/v1/forum/comments/{id}", status_code=204, tags=["Comment"])
async def delete_forum_comment(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.delete_comment(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


@forum_router.post("/v1/forum/comments/{id}/likes", status_code=201, response_model=Envelope[User], tags=["Comment"])
async def post_forum_comment_like(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> JSONResponse:
    user = await forum_service.like_comment(id, await _user(account_service, x_dm_auth_token))
    return dm_json(Envelope[User](resource=user), 201, {"Location": f"/v1/forum/comments/{id}"})


@forum_router.delete("/v1/forum/comments/{id}/likes", status_code=204, tags=["Comment"])
async def delete_forum_comment_like(
    id: uuid.UUID, forum_service: ForumService, account_service: AccountService, x_dm_auth_token: AuthToken = None
) -> Response:
    await forum_service.dislike_comment(id, await _user(account_service, x_dm_auth_token))
    return Response(status_code=204)


def create_app() -> FastAPI:
    """`forum` on the sandbox surface: the same routes as the dm surface."""
    app = FastAPI(title="Forum API (dm)")
    problems.install(app)
    app.include_router(forum_router)
    return app

