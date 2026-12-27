"""Hashes passwords with scrypt, which is part of Python."""

import base64
import hashlib
import hmac
import secrets
import unicodedata
from threading import BoundedSemaphore

from app.accounts.errors import NotAvailableError

# About 32 MB and a few tenths of a second per password. The cost is stored with each hash, so
# it can be raised later without locking anyone out.
_LOG_N, _R, _P = 15, 8, 3
# Many sign-ins at once must not use up the memory, nor all threads that answer requests.
# So 4 are worked on, 8 wait for about a second, and any more are refused at once.
_slots = BoundedSemaphore(4)
_places = BoundedSemaphore(12)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _LOG_N, _R, _P)
    return f"scrypt${_LOG_N}${_R}${_P}${_encode(salt)}${_encode(digest)}"


def is_password(password: str, stored: str) -> bool:
    _, log_n, r, p, salt, digest = stored.split("$")
    found = _scrypt(password, _decode(salt), int(log_n), int(r), int(p))
    return hmac.compare_digest(found, _decode(digest))


def _scrypt(password: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    # The same letters can be typed in two ways, for example on a Mac and on Windows.
    text = unicodedata.normalize("NFC", password).encode()
    n = 2**log_n
    if not _places.acquire(blocking=False):
        raise NotAvailableError(
            "busy", "Too many people are signing in right now. Try again in a moment."
        )
    try:
        with _slots:
            return hashlib.scrypt(
                text, salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32
            )
    finally:
        _places.release()


def _encode(value: bytes) -> str:
    return base64.b64encode(value).decode()


def _decode(value: str) -> bytes:
    return base64.b64decode(value)


# Compared when there is no account, so that the answer takes equally long.
NO_PASSWORD = f"scrypt${_LOG_N}${_R}${_P}${_encode(bytes(16))}${_encode(bytes(32))}"
