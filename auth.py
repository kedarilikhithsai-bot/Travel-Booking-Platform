"""Authentication, password hashing, JWT token handling, and validation helpers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Callable

import jwt
from flask import current_app, g, jsonify, request

_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_PBKDF2_ITERATIONS = 260_000


def normalize_email(email: str) -> str:
    """Normalize an email address for consistent lookup and storage."""
    return email.strip().lower()


def validate_email(email: str) -> bool:
    """Return True if the email address matches a valid format."""
    return bool(email and _EMAIL_REGEX.match(email.strip()))


def validate_password(password: str) -> str | None:
    """Validate password strength and return an error message if invalid."""
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must not exceed 128 characters."
    return None


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        algorithm, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(derived, expected)


def create_access_token(user: dict[str, Any], secret_key: str, expiry_hours: int) -> str:
    """Issue a signed HS256 JWT for an authenticated user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["user_id"],
        "email": user["email"],
        "name": user["full_name"],
        "iat": now,
        "exp": now + timedelta(hours=expiry_hours),
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token(token: str, secret_key: str) -> dict[str, Any]:
    """Decode and validate an HS256 JWT, raising jwt.PyJWTError on failure."""
    return jwt.decode(token, secret_key, algorithms=["HS256"])


def require_auth(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect an endpoint by requiring a valid Bearer JWT in the Authorization header."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authentication required. Provide a Bearer token."}), 401

        token = auth_header[7:].strip()
        if not token:
            return jsonify({"error": "Authentication token is empty."}), 401

        try:
            claims = decode_access_token(token, current_app.config["JWT_SECRET_KEY"])
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Session expired. Please sign in again."}), 401
        except jwt.PyJWTError:
            return jsonify({"error": "Invalid authentication token."}), 401

        user_repo = current_app.extensions["repositories"]["users"]
        user = user_repo.get_by_id(claims["sub"])
        if not user:
            return jsonify({"error": "Authenticated user account no longer exists."}), 401

        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper
