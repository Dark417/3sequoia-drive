"""Password hashing, JWT issue/verify, bearer parsing, secret loading, email normalisation (Design Doc 4.8)."""

import os
import re
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

TOKEN_LIFETIME = timedelta(hours=24)
MIN_SECRET_LENGTH = 32
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(hash: str, password: str) -> bool:
    try:
        return _hasher.verify(hash, password)
    except (VerificationError, InvalidHashError):
        return False


def issue_token(user_id: str, secret: str, now: datetime) -> str:
    iat = int(now.timestamp())
    claims = {"sub": user_id, "iat": iat, "exp": iat + int(TOKEN_LIFETIME.total_seconds())}
    return jwt.encode(claims, secret, algorithm="HS256")


def verify_token(token: str | None, secret: str, now: datetime) -> str | None:
    if not token:
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"], "verify_exp": False, "verify_iat": False},
        )
    except jwt.PyJWTError:
        return None
    sub, exp = claims.get("sub"), claims.get("exp")
    if not isinstance(sub, str) or not sub or not isinstance(exp, (int, float)):
        return None
    if now.timestamp() >= exp:
        return None
    return sub


def bearer(header_value: str | None) -> str | None:
    if not header_value:
        return None
    m = re.fullmatch(r"(?i:bearer) (\S+)", header_value)
    return m.group(1) if m else None


def load_secret() -> str:
    secret = os.environ.get("JWT_SECRET")
    if not secret or len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET must be set to a string of at least {MIN_SECRET_LENGTH} characters")
    return secret


def normalize_email(raw: str | None) -> str | None:
    if raw is None:
        return None
    email = raw.strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        return None
    return email
