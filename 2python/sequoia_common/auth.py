"""Password hashing, JWT issue/verify, bearer parsing, secret loading, email normalisation (Design Doc 4.8)."""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from sequoia_common.ids import parse_id

TOKEN_LIFETIME = timedelta(hours=24)
MIN_SECRET_LENGTH = 32
ROLES = ("CUSTOMER", "STAFF", "ADMIN")
IAT_LEEWAY = 60  # seconds a token may be dated ahead of the verifier clock
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EMAIL = re.compile(
    r"(?!\.)(?!.*\.\.)(?!.*\.@)[a-z0-9._%+-]{1,64}@"  # local part: no leading/trailing dot, no ".."
    rf"(?:{_LABEL}\.)+[a-z]{{2,}}"  # at least two host labels; the last is 2+ letters
)
_hasher = PasswordHasher()


@dataclass(frozen=True)
class Identity:
    """Who a valid token is from. Services trust `role` as it is in the token (card D2, P5)."""

    sub: str
    role: str

    @property
    def is_staff(self) -> bool:
        return self.role in ("STAFF", "ADMIN")

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(hash: str, password: str) -> bool:
    try:
        return _hasher.verify(hash, password)
    except (VerificationError, InvalidHashError):
        return False


def issue_token(user_id: str, secret: str, now: datetime, role: str = "CUSTOMER") -> str:
    iat = int(now.timestamp())
    claims = {"sub": user_id, "iat": iat, "exp": iat + int(TOKEN_LIFETIME.total_seconds()), "role": role}
    return jwt.encode(claims, secret, algorithm="HS256")


def verify_token(token: str | None, secret: str, now: datetime) -> str | None:
    """The `sub` of a token with a good signature, times and id. api-gateway stops here: it does not look at the role."""
    claims = _verified_claims(token, secret, now)
    return claims["sub"] if claims else None


def verify_identity(token: str | None, secret: str, now: datetime) -> Identity | None:
    """What the services use: verify_token plus the role. No role claim (a token from before P5) is CUSTOMER."""
    claims = _verified_claims(token, secret, now)
    role = claims.get("role", "CUSTOMER") if claims else None
    return Identity(claims["sub"], role) if isinstance(role, str) and role in ROLES else None


def _verified_claims(token: str | None, secret: str, now: datetime) -> dict | None:
    if not token:
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "iat"], "verify_exp": False, "verify_iat": False},
        )
    except jwt.PyJWTError:
        return None
    sub, exp, iat = claims.get("sub"), claims.get("exp"), claims.get("iat")
    if not isinstance(sub, str) or not sub or not isinstance(exp, (int, float)):
        return None
    if type(iat) is not int or exp - iat > TOKEN_LIFETIME.total_seconds() or iat > now.timestamp() + IAT_LEEWAY:
        return None
    if now.timestamp() >= exp or parse_id(sub) is None:  # sub must be a canonical id
        return None
    return claims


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
    email = raw.strip()
    if not email.isascii():  # before lower(): "\u212a" (Kelvin sign) would fold to "k"
        return None
    email = email.lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        return None
    return email
