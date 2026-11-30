from application.services.register.app import app as register_app
from application.services.users.app import app as user_app
from application.services.auth.app import app as auth_app
from application.services.mail.app import app as mail_app
from application.services.accountv2.app import app as accountv2_app
from application.services.broker.app import app as broker_app
from application.services.admin.app import app as admin_app
from application.services.account.dm_app import create_app as create_accountv1_app
from application.services.forum.app import create_app as create_forum_app
from application.logger import LOGGER

APP_MAP = {
    "register": register_app,
    "users": user_app,
    "auth": auth_app,
    "mail": mail_app,
    "accountV2": accountv2_app,
    "broker": broker_app,
    "admin": admin_app,
    "accountV1": create_accountv1_app(),
    "forum": create_forum_app(),
}
