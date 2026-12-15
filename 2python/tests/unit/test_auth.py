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


def test_claims_are_sub_iat_exp_and_role_only():
    token = auth.issue_token("42", SECRET, NOW)
    claims = jwt.decode(token, SECRET, algorithms=["HS256"], options={"verify_exp": False, "verify_iat": False})
    assert claims == {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp()), "role": "CUSTOMER"}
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
    claims = {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp()), "role": "CUSTOMER"}
    token = jwt.encode(claims, None, algorithm="none")
    assert auth.verify_token(token, SECRET, NOW) is None


def test_other_hmac_algorithm():
    claims = {"sub": "42", "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp()), "role": "CUSTOMER"}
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
        ("a@xy.com", "a@xy.com"),
        ("a.b+c_d%e-f@sub.example.co", "a.b+c_d%e-f@sub.example.co"),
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
        # accepted by mistake in playtest round 1 (reg.log)
        ("edge@example.com.", None),
        ("edge@example..com", None),
        ("édgé@example.com", None),
        ("edge@exämple.com", None),
        ("тест@пример.рф", None),
        ("<script>alert(1)</script>x@example.com", None),
        ("nul\x00x@example.com", None),
        ("\U0001F600x@example.com", None),
        ("\u202eedge@example.com", None),
        ("edge\u200b@example.com", None),
        ("edge@exa\u200bmple.com", None),
        (".a@example.com", None),
        ("a.@example.com", None),
        ("a..b@example.com", None),
        ("a@-x.com", None),
        ("a@x-.com", None),
        ("a@example.c0m", None),
        ("a@example.c", None),
        ("a@x.com\u00a0", "a@x.com"),
        ("\u212a@example.com", None),  # Kelvin sign lowercases to "k"
        ("a@example.\u212aom", None),
    ],
)
def test_normalize_email(raw, expected):
    assert auth.normalize_email(raw) == expected


def test_normalize_email_length_limit():
    host = "b" * 63 + "." + "c" * 63 + ".com"  # labels of at most 63 characters
    ok = "a" * 64 + "@" + host
    assert auth.normalize_email(ok) == ok
    assert auth.normalize_email("a" + ok) is None  # local part 65
    assert auth.normalize_email("a@" + "b" * 64 + ".com") is None  # label 64
    assert auth.normalize_email("a" * 64 + "@" + ".".join(["b" * 63] * 3) + ".com") is None  # total over 254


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


@pytest.mark.parametrize("sub", ["01", "9" * 50, "9" * 4301, "9" * 5000, "9223372036854775808", "abc", "-1", "+7", " 7", "7.0", "٣"])
def test_verify_token_rejects_non_canonical_sub(sub):
    claims = {"sub": sub, "iat": int(NOW.timestamp()), "exp": int((NOW + DAY).timestamp()), "role": "CUSTOMER"}
    assert auth.verify_token(_encode(claims), SECRET, NOW) is None


@pytest.mark.parametrize("sub", ["0", "42", "9223372036854775807"])
def test_verify_token_accepts_canonical_sub(sub):
    assert auth.verify_token(auth.issue_token(sub, SECRET, NOW), SECRET, NOW) == sub


def _claims(iat, exp):
    claims = {"sub": "42", "exp": exp}
    if iat is not ...:
        claims["iat"] = iat
    return _encode(claims)


def test_verify_token_needs_an_integer_iat_and_a_bounded_lifetime():
    n = int(NOW.timestamp())
    assert auth.verify_token(_claims(n, n + 86400), SECRET, NOW) == "42"
    assert auth.verify_token(_claims(n, n + 86401), SECRET, NOW) is None  # lives longer than 24 hours
    assert auth.verify_token(_claims(n - 3600, n + 86400 * 5), SECRET, NOW) is None
    assert auth.verify_token(_claims(..., n + 60), SECRET, NOW) is None  # no iat
    assert auth.verify_token(_claims(float(n), n + 60), SECRET, NOW) is None  # iat not an integer
    assert auth.verify_token(_claims("x", n + 60), SECRET, NOW) is None
    assert auth.verify_token(_claims(True, n + 60), SECRET, NOW) is None


def test_verify_token_iat_at_most_60_seconds_ahead():
    n = int(NOW.timestamp())
    assert auth.verify_token(_claims(n + 60, n + 3600), SECRET, NOW) == "42"
    assert auth.verify_token(_claims(n + 61, n + 3600), SECRET, NOW) is None


# --- P5: the role claim (card D2) --------------------------------------------------------------------

def _with_role(**claims) -> str:
    iat = int(NOW.timestamp())
    return jwt.encode({"sub": "7", "iat": iat, "exp": iat + 60, **claims}, SECRET, algorithm="HS256")


def test_the_role_travels_in_the_token():
    for role, staff in (("CUSTOMER", False), ("STAFF", True), ("ADMIN", True)):
        who = auth.verify_identity(auth.issue_token("7", SECRET, NOW, role), SECRET, NOW)
        assert (who.sub, who.role, who.is_staff) == ("7", role, staff)


def test_a_token_from_before_p5_is_a_customer():
    assert auth.verify_identity(_with_role(), SECRET, NOW) == auth.Identity("7", "CUSTOMER")


@pytest.mark.parametrize("role", ["", "staff", "OWNER", None, 1, True, ["STAFF"], {"a": 1}])
def test_any_other_role_is_nobody_to_a_service_but_still_a_signed_token_to_the_edge(role):
    token = _with_role(role=role)
    assert auth.verify_identity(token, SECRET, NOW) is None
    assert auth.verify_token(token, SECRET, NOW) == "7"
