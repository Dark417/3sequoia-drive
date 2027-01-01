import enum
import functools
import hashlib
import logging
from typing import Self

import anyio.to_thread
import strawberry
from graphql import GraphQLError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from strawberry.types import Info

from sequoia_common import auth
from sequoia_common.gql import Schema
from sequoia_common.ids import parse_id
from user_service import models, profile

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


@strawberry.enum
class Role(enum.Enum):
    CUSTOMER = "CUSTOMER"
    STAFF = "STAFF"
    ADMIN = "ADMIN"


@strawberry.type
class Profile:
    full_name: str
    phone: str
    license_number: str | None
    license_expires_on: str | None = strawberry.field(description="YYYY-MM-DD. The licence is valid through this day.")


@strawberry.input(description=(
    "Text fields: spaces (U+0020) at both ends are dropped, then the length is counted in Unicode code points; control\n"
    "characters (U+0000 to U+001F, U+007F to U+009F) and unpaired surrogates are not allowed."
))
class ProfileInput:
    full_name: str = strawberry.field(description="1 to 100 characters.")
    phone: str = strawberry.field(description="1 to 32 characters.")
    license_number: str | None = strawberry.field(default=None, description="1 to 32 characters when given. Not required to book.")
    license_expires_on: str | None = strawberry.field(
        default=None, description="A real calendar date, exactly YYYY-MM-DD, from 1900-01-01 on, when given. Not required to book.")


@strawberry.federation.type(keys=["id"])
class User:
    id: strawberry.ID
    email_shown: strawberry.Private[str | None]  # P9: None when this viewer may not see it

    @strawberry.field(description=(
        "Trimmed and lowercased. P9: only for this user, STAFF and ADMIN (and always in AuthPayload.user); for anybody else, a host's\n"
        "guest or a guest's host included, asking for it is an error with extensions.code FORBIDDEN."))
    def email(self) -> str:
        if self.email_shown is None:
            raise business_error("FORBIDDEN", "only this user and the staff see the email")
        return self.email_shown

    role: Role = strawberry.field(
        description="The role stored for this account now (P5). Services trust the role in the token, which is the one at the last login.")
    profile: Profile | None = strawberry.field(
        default=None, description="Null until it is saved once, and null when the viewer is neither this user nor STAFF or ADMIN.")
    display_name: str | None = strawberry.field(default=None, description=(
        "P9: public, for every viewer and for nobody signed in: the first word of profile.fullName (up to the first space). Null until a\n"
        "profile is saved. This is all a guest sees of a host, and a host of a guest."))

    @classmethod
    def from_model(cls, m: models.User, viewer: auth.Identity | None) -> Self:
        own_or_staff = viewer is not None and (viewer.is_staff or viewer.sub == str(m.id))
        shown = own_or_staff and m.full_name is not None
        return cls(id=strawberry.ID(str(m.id)), email_shown=m.email if own_or_staff else None, role=Role(m.role), profile=Profile(
            full_name=m.full_name, phone=m.phone, license_number=m.license_number,
            license_expires_on=m.license_expires_on.isoformat() if m.license_expires_on else None,
        ) if shown else None, display_name=m.full_name.split(" ")[0] if m.full_name is not None else None)

    @classmethod
    async def resolve_reference(cls, info: Info, id: strawberry.ID) -> Self | None:
        user_id = parse_id(str(id))
        if user_id is None:
            return None
        async with info.context["session_factory"]() as session:
            row = await session.get(models.User, user_id)
        return cls.from_model(row, _viewer(info)) if row else None


def _viewer(info: Info) -> auth.Identity | None:
    ctx = info.context
    return auth.verify_identity(auth.bearer(ctx["authorization"]), ctx["secret"], ctx["clock"]())


@strawberry.type
class AuthPayload:
    token: str = strawberry.field(description="Send it as `Authorization: Bearer <token>`.")
    user: User


def _payload(info: Info, row: models.User) -> AuthPayload:
    token = auth.issue_token(str(row.id), info.context["secret"], info.context["clock"](), row.role)
    return AuthPayload(token=token, user=User.from_model(row, auth.Identity(str(row.id), row.role)))


@strawberry.type
class Query:
    @strawberry.field(description="The signed-in user, or null when nobody is signed in.")
    async def me(self, info: Info) -> User | None:
        viewer = _viewer(info)
        if viewer is None:
            return None
        async with info.context["session_factory"]() as session:
            row = await session.get(models.User, parse_id(viewer.sub))
        return User.from_model(row, viewer) if row else None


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

    @strawberry.mutation(description="Replaces the signed-in user's whole profile (P5). A field left out or null is cleared.")
    async def update_profile(self, info: Info, input: ProfileInput) -> User:
        viewer = _viewer(info)
        if viewer is None:
            raise business_error("UNAUTHENTICATED", "sign in first")
        try:
            values = profile.columns(input.full_name, input.phone, input.license_number, input.license_expires_on)
        except ValueError:
            raise business_error("INVALID_PROFILE", "A profile field is not valid.") from None
        async with info.context["session_factory"]() as session:
            row = await session.scalar(
                update(models.User).where(models.User.id == parse_id(viewer.sub)).values(**values).returning(models.User))
            await session.commit()
        if row is None:  # the token outlived its account
            raise business_error("UNAUTHENTICATED", "sign in first")
        return User.from_model(row, viewer)


schema = Schema(query=Query, mutation=Mutation)
