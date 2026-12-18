"""Authentication and notification preference endpoints."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from app.auth import (
    create_access_token,
    hash_password,
    normalize_email,
    require_auth,
    validate_email,
    validate_password,
    verify_password,
)
from app.repositories import DuplicateUserError

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user.get("phone", ""),
        "created_at": user["created_at"],
    }


@auth_bp.post("/register")
def register() -> tuple[Any, int]:
    payload = request.get_json(silent=True) or {}
    full_name = str(payload.get("full_name", "")).strip()
    email = str(payload.get("email", "")).strip()
    password = str(payload.get("password", ""))
    phone = str(payload.get("phone", "")).strip()

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    if not validate_email(email):
        return jsonify({"error": "Please provide a valid email address."}), 400

    pw_error = validate_password(password)
    if pw_error:
        return jsonify({"error": pw_error}), 400

    user_repo = current_app.extensions["repositories"]["users"]
    notifications = current_app.extensions["notifications"]

    try:
        user = user_repo.create_user(
            full_name=full_name,
            email=normalize_email(email),
            password_hash=hash_password(password),
            phone=phone,
        )
    except DuplicateUserError as exc:
        return jsonify({"error": str(exc)}), 409

    subscription = notifications.ensure_email_subscription(user["email"])
    token = create_access_token(
        user,
        current_app.config["JWT_SECRET_KEY"],
        current_app.config["JWT_EXPIRY_HOURS"],
    )

    return (
        jsonify(
            {
                "message": "Registration successful.",
                "user": _public_user(user),
                "access_token": token,
                "notification_subscription": subscription,
            }
        ),
        201,
    )


@auth_bp.post("/login")
def login() -> tuple[Any, int]:
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email", "")).strip()
    password = str(payload.get("password", ""))

    if not validate_email(email) or not password:
        return jsonify({"error": "Valid email and password are required."}), 400

    user_repo = current_app.extensions["repositories"]["users"]
    user = user_repo.get_by_email(normalize_email(email))
    if not user or not verify_password(password, user["password_hash"]):
        return jsonify({"error": "Invalid email or password."}), 401

    token = create_access_token(
        user,
        current_app.config["JWT_SECRET_KEY"],
        current_app.config["JWT_EXPIRY_HOURS"],
    )

    return (
        jsonify(
            {
                "message": "Signed in successfully.",
                "user": _public_user(user),
                "access_token": token,
            }
        ),
        200,
    )


@auth_bp.get("/me")
@require_auth
def me() -> tuple[Any, int]:
    notifications = current_app.extensions["notifications"]
    sub_status = notifications.get_subscription_status(g.current_user["email"])
    return (
        jsonify(
            {
                "user": _public_user(g.current_user),
                "notification_subscription": sub_status,
            }
        ),
        200,
    )


@auth_bp.post("/notifications/subscribe")
@require_auth
def subscribe_alerts() -> tuple[Any, int]:
    notifications = current_app.extensions["notifications"]
    result = notifications.ensure_email_subscription(g.current_user["email"])
    return jsonify({"notification_subscription": result}), 200


@auth_bp.get("/notifications/history")
@require_auth
def notification_history() -> tuple[Any, int]:
    notifications = current_app.extensions["notifications"]
    items = notifications.list_local_notifications(email=g.current_user["email"])
    return jsonify({"notifications": items, "backend": current_app.config["STORAGE_BACKEND"]}), 200
