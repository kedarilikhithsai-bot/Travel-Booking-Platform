"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)

_PLACEHOLDER_SECRET = "replace-with-a-strong-random-secret-at-least-32-chars"


@dataclass(frozen=True)
class Config:
    """Immutable runtime configuration for the travel booking platform."""

    STORAGE_BACKEND: str
    APP_ENV: str
    HOST: str
    PORT: int
    JWT_SECRET_KEY: str
    JWT_EXPIRY_HOURS: int
    AWS_REGION: str
    DYNAMODB_USERS_TABLE: str
    DYNAMODB_LISTINGS_TABLE: str
    DYNAMODB_BOOKINGS_TABLE: str
    SNS_TOPIC_ARN: str
    LOCAL_DATA_FILE: str


def load_config() -> Config:
    """Build a Config instance from current environment variables."""
    app_env = os.getenv("APP_ENV", "production").strip().lower()
    storage_backend = os.getenv("STORAGE_BACKEND", "aws").strip().lower()
    if storage_backend not in {"aws", "local"}:
        raise ValueError(f"Unsupported STORAGE_BACKEND: {storage_backend!r}. Use 'aws' or 'local'.")

    jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not jwt_secret or jwt_secret == _PLACEHOLDER_SECRET:
        if app_env == "production":
            logger.warning(
                "JWT_SECRET_KEY is unset or using the placeholder value in production; "
                "generating an ephemeral key (set JWT_SECRET_KEY in environment for multi-worker Gunicorn)."
            )
        jwt_secret = secrets.token_hex(32)

    return Config(
        STORAGE_BACKEND=storage_backend,
        APP_ENV=app_env,
        HOST=os.getenv("HOST", "0.0.0.0").strip(),
        PORT=int(os.getenv("PORT", "8000")),
        JWT_SECRET_KEY=jwt_secret,
        JWT_EXPIRY_HOURS=int(os.getenv("JWT_EXPIRY_HOURS", "24")),
        AWS_REGION=os.getenv("AWS_REGION", "us-east-1").strip(),
        DYNAMODB_USERS_TABLE=os.getenv("DYNAMODB_USERS_TABLE", "TravelUsers").strip(),
        DYNAMODB_LISTINGS_TABLE=os.getenv("DYNAMODB_LISTINGS_TABLE", "TravelListings").strip(),
        DYNAMODB_BOOKINGS_TABLE=os.getenv("DYNAMODB_BOOKINGS_TABLE", "TravelBookings").strip(),
        SNS_TOPIC_ARN=os.getenv("SNS_TOPIC_ARN", "").strip(),
        LOCAL_DATA_FILE=os.getenv("LOCAL_DATA_FILE", "./local_data.json").strip(),
    )
