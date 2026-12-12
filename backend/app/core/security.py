"""Password hashing and opaque session tokens.

* Passwords: Argon2id via ``pwdlib`` (maintained; recommended by FastAPI docs).
* Sessions: a random 256-bit token is sent to the browser in an HttpOnly cookie.
  Only its SHA-256 hash is stored, so a database leak does not reveal live tokens.
  Sessions expire server-side and are revoked on logout.
* CSRF: double-submit token. A random value is set in a readable cookie and must be
  echoed in the ``X-CSRF-Token`` header on every state-changing request.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

_password_hash = PasswordHash((Argon2Hasher(),))

# A valid hash used to keep login timing similar when the email does not exist.
_DUMMY_HASH = _password_hash.hash("timing-equaliser-not-a-real-password")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False
    return _password_hash.verify(password, password_hash)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
