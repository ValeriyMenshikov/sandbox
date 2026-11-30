from typing import Optional

from fastapi.responses import JSONResponse
from nuke_di.fastapi import ClientRouter

from application.services.account.dm_app import AuthToken
from application.services.account.service import AccountService
from application.services.community.service import CommunityService, UserUpdate
from application.services.dm.models import Envelope, ListEnvelope, dm_json
from application.services.dm.users import User, UserDetails

# dm's UserController
users_router = ClientRouter()


@users_router.get("/v1/users", response_model=ListEnvelope[User], tags=["User"])
async def get_users(
    community: CommunityService,
    inactive: bool = False,
    skip: Optional[int] = None,
    number: Optional[int] = None,
    size: Optional[int] = None,
) -> JSONResponse:
    users, paging = await community.users(inactive, skip, number, size)
    return dm_json(ListEnvelope[User](resources=users, paging=paging))


@users_router.get("/v1/users/{login}", response_model=Envelope[User], tags=["User"])
async def get_user(login: str, community: CommunityService) -> JSONResponse:
    return dm_json(Envelope[User](resource=await community.user(login)))


@users_router.get("/v1/users/{login}/details", response_model=Envelope[UserDetails], tags=["User"])
async def get_user_details(login: str, community: CommunityService) -> JSONResponse:
    return dm_json(Envelope[UserDetails](resource=await community.details(login)))


@users_router.patch("/v1/users/{login}/details", response_model=Envelope[UserDetails], tags=["User"])
async def put_user_details(
    login: str,
    user: UserUpdate,
    community: CommunityService,
    account_service: AccountService,
    x_dm_auth_token: AuthToken = None,
) -> JSONResponse:
    current = await account_service.authenticate(x_dm_auth_token)
    return dm_json(Envelope[UserDetails](resource=await community.update(login, user, current)))
