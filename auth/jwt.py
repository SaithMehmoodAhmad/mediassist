# auth/jwt.py — Full JWT module

import jwt         #noqa
from datetime import datetime, timedelta,timezone
from typing import Optional
import os


from config import get_settings

settings = get_settings()

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)       #noqa
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


SECRET_KEY = os.environ.get("SECRET_KEY", "CHANGE-THIS-IN-PRODUCTION-PLEASE")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = 7



def decode_access_token(token: str) -> Optional[dict]:          #noqa
    """Decode a JWT token. Returns payload dict or None if invalid."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def get_token_expiry(token: str) -> Optional[datetime]:     #noqa
    """Get when a token expires"""
    payload = decode_access_token(token)
    if payload and "exp" in payload:
        return datetime.fromtimestamp(payload["exp"])
    return None


def is_token_expired(token: str) -> bool:
    """Check if a token has expired"""
    expiry = get_token_expiry(token)
    if not expiry:
        return True  # Invalid token counts as expired
    return datetime.now(timezone.utc) > expiry           #noqa

def is_token_valid(token: str) -> bool:
    payload = decode_access_token(token)

    if payload is None: #noqa
        return False

    return True