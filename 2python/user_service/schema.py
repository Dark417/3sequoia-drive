import functools
import hashlib
import logging
from typing import Self

import anyio.to_thread
import strawberry
from graphql import GraphQLError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from strawberry.types import Info

from sequoia_common import auth
from sequoia_common.gql import Schema
from sequoia_common.ids import parse_id
from user_service import models

log = logging.getLogger(__name__)

MIN_PASSWORD, MAX_PASSWORD = 8, 128


def business_error(code: str, message: str) -> GraphQLError:
    return GraphQLError(message, extensions={"code": code})


@functools.cache
def _fake_hash() -> str:
    """Verified against when the email is unknown, so both login failures cost about the same."""
    return auth.hash_password("not-a-real-password")


def rate_limited() -> GraphQLError:
    return business_error("RATE_LIMITED", "Too many login attempts. Try again later.")


def invalid_credentials() -> GraphQLError:
    return business_error("INVALID_CREDENTIALS", "Email or password is incorrect.")


@strawberry.federation.type(keys=["id"])
class User:
    id: strawberry.ID
    email: str = strawberry.field(description="Trimmed and lowercased.")

    @classmethod
    def from_model(cls, m: models.User) -> Self:
        return cls(id=strawberry.ID(str(m.id)), email=m.email)

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        user_id = parse_id(str(id))
        if user_id is None:
            return None
        async with info.context["session_factory"]() as session:
            row = await session.get(models.User, user_id)
        return cls.from_model(row) if row else None


@strawberry.type
class AuthPayload:
    token: str = strawberry.field(description="Send it as `Authorization: Bearer <token>`.")
    user: User


def _payload(info: Info, row: models.User) -> AuthPayload:
    token = auth.issue_token(str(row.id), info.context["secret"], info.context["clock"]())
    return AuthPayload(token=token, user=User.from_model(row))


@strawberry.type
class Query:
    @strawberry.field(description="The signed-in user, or null when nobody is signed in.")
    async def me(self, info: Info) -> User | None:
        ctx = info.context
        sub = auth.verify_token(auth.bearer(ctx["authorization"]), ctx["secret"], ctx["clock"]())
        user_id = parse_id(sub) if sub is not None else None
        if user_id is None:
            return None
        async with ctx["session_factory"]() as session:
            row = await session.get(models.User, user_id)
        return User.from_model(row) if row else None


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Creates an account and signs it in. The email is stored trimmed and lowercased.")
    async def register(self, info: Info, email: str, password: str) -> AuthPayload:
        normal = auth.normalize_email(email)
        if normal is None:
            raise business_error("INVALID_EMAIL", "Enter a valid email address.")
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise business_error("WEAK_PASSWORD", "Password must be 8 to 128 characters.")
        hashed = await anyio.to_thread.run_sync(auth.hash_password, password)
        row = models.User(email=normal, password_hash=hashed, created_at=info.context["clock"]())
        async with info.context["session_factory"]() as session:
            session.add(row)
            try:
                await session.commit()
            except IntegrityError:  # the unique constraint decides concurrent registrations
                raise business_error("EMAIL_TAKEN", "This email is already registered.") from None
        return _payload(info, row)

    @strawberry.mutation(description="Signs in with the email (any letter case) and the password.")
    async def login(self, info: Info, email: str, password: str) -> AuthPayload:
        normal = auth.normalize_email(email)
        if normal is None:  # no account can have this email: no hashing, nothing to learn
            raise invalid_credentials()
        ctx = info.context  # every attempt counts, right or wrong; a refused one is not recorded
        # The key holds a hash: fixed length, so the longest valid email (254) fits local-cache's 256-character keys.
        key = "login:" + hashlib.sha256(normal.encode()).hexdigest()
        if not (await ctx["login_store"].record_and_allow(key, ctx["login_rules"])).allowed:
            raise rate_limited()
        async with info.context["session_factory"]() as session:
            row = await session.scalar(select(models.User).where(models.User.email == normal))
        hashed = row.password_hash if row else _fake_hash()
        ok = await anyio.to_thread.run_sync(auth.verify_password, hashed, password)
        if row is None or not ok:
            raise invalid_credentials()
        return _payload(info, row)


schema = Schema(query=Query, mutation=Mutation)
