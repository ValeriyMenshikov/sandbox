from application.services.register.app import app as register_app
from application.services.users.app import app as user_app
from application.services.auth.app import app as auth_app
from application.services.mail.app import app as mail_app
from application.services.accountv2.app import app as accountv2_app
from application.services.broker.app import app as broker_app
from application.services.admin.app import app as admin_app
from application.services.dm_api_account.app import app as dm_api_account
from application.services.dm_api_forum.app import app as dm_api_forum
from application.logger import LOGGER

APP_MAP = {
    "register": register_app,
    "users": user_app,
    "auth": auth_app,
    "mail": mail_app,
    "accountV2": accountv2_app,
    "broker": broker_app,
    "admin": admin_app,
    "dm_api_account": dm_api_account,
    "dm_api_forum": dm_api_forum,
}
