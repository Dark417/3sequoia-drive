"""Check the token and Argon2 hash the Java user-service issued (P4-F3-T1) with 2python's own verifiers.

Run `cd 1java && ./gradlew :user-service:test` first; it writes 1java/user-service/build/probe/java_vectors.json.
Usage: python scripts/probes/verify_java_vectors.py  -> prints OK and exits 0, or names the failed check and exits 1.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2python"))
import jwt  # noqa: E402

from sequoia_common.auth import verify_password, verify_token  # noqa: E402

v = json.loads((ROOT / "1java/user-service/build/probe/java_vectors.json").read_text(encoding="utf-8"))
now = datetime.fromisoformat(v["now"].replace("Z", "+00:00"))
claims = jwt.decode(v["token"], v["secret"], algorithms=["HS256"], options={"verify_exp": False})
iat = int(now.timestamp())
checks = {
    "token verifies": verify_token(v["token"], v["secret"], now) == v["sub"],
    "claims equal 2python's": claims == {"sub": v["sub"], "iat": iat, "exp": iat + 86400},
    "token expires after 24 h": verify_token(v["token"], v["secret"], now + timedelta(hours=24)) is None,
    "hash parameters": v["hash"].startswith("$argon2id$v=19$m=65536,t=3,p=4$"),
    "hash verifies": verify_password(v["hash"], v["password"]),
    "wrong password refused": not verify_password(v["hash"], v["password"] + "x"),
}
failed = [name for name, ok in checks.items() if not ok]
print("FAILED: " + ", ".join(failed) if failed else "OK " + str(len(checks)) + " checks")
sys.exit(1 if failed else 0)
