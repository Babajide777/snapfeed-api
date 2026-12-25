"""Argon2id password hashing (the OWASP-recommended default) via pwdlib."""

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

_hasher = PasswordHash((Argon2Hasher(),))

# Verified against when the email doesn't exist, so a login for an unknown account
# takes as long as one with a wrong password and timing can't reveal which emails exist.
_DUMMY_HASH = _hasher.hash("snapfeed-timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> tuple[bool, str | None]:
    """Returns (is_valid, upgraded_hash). upgraded_hash is set when the stored hash
    used older parameters, so the caller can store the stronger one."""
    if password_hash is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False, None
    valid, updated = _hasher.verify_and_update(password, password_hash)
    return valid, updated
