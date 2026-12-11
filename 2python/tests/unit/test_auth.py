from datetime import datetime, timedelta, timezone

import jwt
import pytest

from sequoia_common import auth

SECRET = "test-only-secret-not-real-0123456789abcdef-test-only-secret-not-real-0123"
OTHER = "another-test-only-secret-0123456789abcd"
NOW = datetime(2030, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
DAY = timedelta(hours=24)


def _encode(claims, secret=SECRET, alg="HS256"):
    return jwt.encode(claims, secret, algorithm=alg)


def test_round_trip():
    token = auth.issue_token("42", SECRET, NOW)
    assert auth.verify_token(token, SECRET, NOW) == "42"


def test_claims_are_sub_iat_exp_only():
    token = auth.issue_token("42", SECRET, NOW)
    claims = jwt.decode(token, SECRET, algorithms=["HS256"], options={"verify_exp": False, "verify_iat": False})
    assert claims == {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp())}
    assert jwt.get_unverified_header(token)["alg"] == "HS256"


def test_valid_one_second_before_expiry_and_invalid_at_expiry():
    token = auth.issue_token("7", SECRET, NOW)
    assert auth.verify_token(token, SECRET, NOW + DAY - timedelta(seconds=1)) == "7"
    assert auth.verify_token(token, SECRET, NOW + DAY) is None
    assert auth.verify_token(token, SECRET, NOW + DAY + timedelta(seconds=1)) is None


def test_expiry_uses_passed_clock_not_system_clock():
    token = auth.issue_token("7", SECRET, datetime(2001, 1, 1, tzinfo=timezone.utc))
    assert auth.verify_token(token, SECRET, datetime(2001, 1, 1, 1, tzinfo=timezone.utc)) == "7"
    assert auth.verify_token(token, SECRET, NOW) is None


@pytest.mark.parametrize("bad", [None, "", "abc", "a.b.c", "a.b"])
def test_missing_or_not_a_jwt(bad):
    assert auth.verify_token(bad, SECRET, NOW) is None


def test_changed_signature_character():
    token = auth.issue_token("42", SECRET, NOW)
    head, sig = token.rsplit(".", 1)
    flipped = ("B" if sig[0] != "B" else "C") + sig[1:]
    assert auth.verify_token(f"{head}.{flipped}", SECRET, NOW) is None


def test_other_secret():
    assert auth.verify_token(auth.issue_token("42", OTHER, NOW), SECRET, NOW) is None


def test_alg_none():
    claims = {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp())}
    token = jwt.encode(claims, None, algorithm="none")
    assert auth.verify_token(token, SECRET, NOW) is None


def test_other_hmac_algorithm():
    claims = {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp())}
    assert auth.verify_token(_encode(claims, alg="HS512"), SECRET, NOW) is None


def test_missing_sub_exp_or_empty_sub():
    exp = int((NOW + DAY).timestamp())
    assert auth.verify_token(_encode({"iat": 1, "exp": exp}), SECRET, NOW) is None
    assert auth.verify_token(_encode({"sub": "42", "iat": 1}), SECRET, NOW) is None
    assert auth.verify_token(_encode({"sub": "", "iat": 1, "exp": exp}), SECRET, NOW) is None
    assert auth.verify_token(_encode({"sub": 42, "iat": 1, "exp": exp}), SECRET, NOW) is None


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Bearer abc", "abc"),
        ("bearer abc", "abc"),
        ("BEARER abc", "abc"),
        (None, None),
        ("", None),
        ("Bearer", None),
        ("Bearer ", None),
        ("Bearer  abc", None),
        ("Bearer abc def", None),
        ("Basic abc", None),
        ("abc", None),
        ("Bearerabc", None),
        (" Bearer abc", None),
    ],
)
def test_bearer(value, expected):
    assert auth.bearer(value) == expected


def test_load_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    assert auth.load_secret() == SECRET
    monkeypatch.setenv("JWT_SECRET", "x" * 32)
    assert auth.load_secret() == "x" * 32


@pytest.mark.parametrize("value", [None, "", "x" * 31])
def test_load_secret_missing_or_short(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("JWT_SECRET", raising=False)
    else:
        monkeypatch.setenv("JWT_SECRET", value)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        auth.load_secret()


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("a@x.com", "a@x.com"),
        ("  A@X.Com \n", "a@x.com"),
        ("a@x", None),
        ("a@@x.com", None),
        ("a b@x.com", None),
        ("a@x .com", None),
        ("@x.com", None),
        ("a@.com", None),
        ("", None),
        ("   ", None),
        ("plain", None),
        (None, None),
    ],
)
def test_normalize_email(raw, expected):
    assert auth.normalize_email(raw) == expected


def test_normalize_email_length_limit():
    ok = "a" * (254 - len("@x.com")) + "@x.com"
    assert len(ok) == 254 and auth.normalize_email(ok) == ok
    assert auth.normalize_email("a" + ok) is None


def test_password_hash_is_argon2id_salted_and_verifies():
    h1, h2 = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert h1 != h2
    assert h1.startswith("$argon2id$")
    assert auth.verify_password(h1, "correct horse") and auth.verify_password(h2, "correct horse")


def test_verify_password_wrong_or_invalid_hash_is_false():
    h = auth.hash_password("correct horse")
    assert auth.verify_password(h, "wrong horse") is False
    assert auth.verify_password("not a hash", "correct horse") is False
    assert auth.verify_password("", "") is False
