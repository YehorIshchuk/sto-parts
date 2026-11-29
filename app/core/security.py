"""Паролі та JWT-токени на стандартній бібліотеці Python (без зовнішніх залежностей).

Пароль зберігається лише як хеш PBKDF2-HMAC-SHA256 з випадковою сіллю:
    pbkdf2_sha256$<ітерацій>$<сіль base64>$<хеш base64>

Токен доступу — JWT (RFC 7519) з підписом HS256: header.payload.signature,
кожна частина — base64url. У payload: sub (логін), role, exp (час закінчення).
"""

import base64
import hashlib
import hmac
import json
import os
import time

from app.core.config import settings

PBKDF2_ITERATIONS = 200_000


# ---------- Паролі ----------
def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "$".join(
        [
            "pbkdf2_sha256",
            str(iterations),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_b64, hash_b64 = stored.split("$")
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), base64.b64decode(salt_b64), int(iterations)
    )
    # Порівняння за сталий час — не дає підбирати хеш за часом відповіді.
    return hmac.compare_digest(digest, base64.b64decode(hash_b64))


# ---------- JWT (HS256) ----------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(message: bytes) -> str:
    return _b64url(hmac.new(settings.jwt_secret.encode(), message, hashlib.sha256).digest())


def create_access_token(subject: str, role: str, ttl_s: int | None = None) -> str:
    ttl_s = ttl_s if ttl_s is not None else settings.jwt_ttl_min * 60
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": subject, "role": role, "exp": int(time.time()) + ttl_s}
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode())
    )
    return signing_input + "." + _sign(signing_input.encode())


class InvalidTokenError(Exception):
    """Токен пошкоджений, підроблений або прострочений."""


def decode_access_token(token: str) -> dict:
    try:
        header_b64, payload_b64, signature = token.split(".")
    except ValueError as exc:
        raise InvalidTokenError("неправильний формат") from exc
    if not hmac.compare_digest(signature, _sign(f"{header_b64}.{payload_b64}".encode())):
        raise InvalidTokenError("неправильний підпис")
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except ValueError as exc:
        raise InvalidTokenError("неправильний формат") from exc
    if header.get("alg") != "HS256":
        raise InvalidTokenError("непідтримуваний алгоритм")
    if int(payload.get("exp", 0)) < time.time():
        raise InvalidTokenError("термін дії минув")
    return payload
