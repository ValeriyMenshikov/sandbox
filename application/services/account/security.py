import json
from typing import Optional

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from application.settings import Settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def _fernet() -> Fernet:
    return Fernet(Settings().FERNET_KEY.encode("utf-8"))


def encode_auth_token(user_id: str, session_id: str) -> str:
    payload = json.dumps({"user_id": user_id, "session_id": session_id}).encode("utf-8")
    return _fernet().encrypt(payload).decode("utf-8")


def decode_auth_token(token: str) -> Optional[tuple[str, str]]:
    try:
        payload = _fernet().decrypt(token.encode("utf-8"))
        data = json.loads(payload)
        return data["user_id"], data["session_id"]
    except (InvalidToken, ValueError, KeyError, TypeError):
        return None
