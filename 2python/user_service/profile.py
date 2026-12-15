"""The rules of `ProfileInput` (contracts/graphql/user.graphqls). Pure functions."""
import re
from datetime import date

NAME_MAX, PHONE_MAX, LICENSE_MAX = 100, 32, 32
OLDEST_DATE = date(1900, 1, 1)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_FORBIDDEN = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff]")  # control characters, unpaired surrogates


def clean_text(value: str, max_length: int) -> str:
    """Trimmed (spaces only); ValueError when empty, too long or with a character that is not allowed."""
    text = value.strip(" ")
    if not 1 <= len(text) <= max_length or _FORBIDDEN.search(text):
        raise ValueError("text")
    return text


def parse_date(value: str) -> date:
    """Exactly YYYY-MM-DD and a real date (date.fromisoformat alone also takes 20310201)."""
    if not _DATE.fullmatch(value) or (day := date.fromisoformat(value)) < OLDEST_DATE:
        raise ValueError("date")
    return day


def columns(full_name: str, phone: str, license_number: str | None, license_expires_on: str | None) -> dict:
    """The values to store for the whole profile; ValueError when any field breaks its rule."""
    return {
        "full_name": clean_text(full_name, NAME_MAX),
        "phone": clean_text(phone, PHONE_MAX),
        "license_number": None if license_number is None else clean_text(license_number, LICENSE_MAX),
        "license_expires_on": None if license_expires_on is None else parse_date(license_expires_on),
    }
