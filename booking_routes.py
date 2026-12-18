"""Booking creation, retrieval, and cancellation endpoints with SNS email alerts."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, g, jsonify, request

from app.auth import require_auth
from app.repositories import (
    BookingAuthorizationError,
    BookingNotFoundError,
    BookingStateError,
    InsufficientAvailabilityError,
    ListingNotFoundError,
)

booking_bp = Blueprint("bookings", __name__, url_prefix="/api/bookings")


@booking_bp.get("")
@require_auth
def list_bookings() -> tuple[Any, int]:
    booking_repo = current_app.extensions["repositories"]["bookings"]
    bookings = booking_repo.list_user_bookings(g.current_user["user_id"])
    return jsonify({"count": len(bookings), "bookings": bookings}), 200


@booking_bp.post("")
@require_auth
def create_booking() -> tuple[Any, int]:
    payload = request.get_json(silent=True) or {}
    listing_id = str(payload.get("listing_id", "")).strip()
    traveller_name = str(payload.get("traveller_name", "")).strip() or g.current_user["full_name"]
    notes = str(payload.get("notes", "")).strip()

    if not listing_id:
        return jsonify({"error": "Field 'listing_id' is required."}), 400

    try:
        units = int(payload.get("units", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "Field 'units' must be an integer."}), 400
    if units < 1 or units > 20:
        return jsonify({"error": "Field 'units' must be between 1 and 20."}), 400

    repos = current_app.extensions["repositories"]
    listing = repos["listings"].get_by_id(listing_id)
    if not listing:
        return jsonify({"error": f"Listing {listing_id} was not found."}), 404

    try:
        booking = repos["bookings"].create_booking(
            user=g.current_user,
            listing=listing,
            units=units,
            traveller_name=traveller_name,
            notes=notes,
        )
    except ListingNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except InsufficientAvailabilityError as exc:
        return jsonify({"error": str(exc)}), 409

    notifications = current_app.extensions["notifications"]
    alert = notifications.send_booking_confirmation(g.current_user, booking)

    return (
        jsonify(
            {
                "message": "Booking confirmed.",
                "booking": booking,
                "notification": alert,
            }
        ),
        201,
    )


@booking_bp.get("/<booking_id>")
@require_auth
def get_booking(booking_id: str) -> tuple[Any, int]:
    booking_repo = current_app.extensions["repositories"]["bookings"]
    booking = booking_repo.get_by_id(booking_id)
    if not booking:
        return jsonify({"error": f"Booking {booking_id} was not found."}), 404
    if booking["user_id"] != g.current_user["user_id"]:
        return jsonify({"error": "You are not authorized to view this booking."}), 403
    return jsonify({"booking": booking}), 200


@booking_bp.post("/<booking_id>/cancel")
@require_auth
def cancel_booking(booking_id: str) -> tuple[Any, int]:
    booking_repo = current_app.extensions["repositories"]["bookings"]
    try:
        cancelled_booking = booking_repo.cancel_booking(booking_id, g.current_user["user_id"])
    except BookingNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except BookingAuthorizationError as exc:
        return jsonify({"error": str(exc)}), 403
    except BookingStateError as exc:
        return jsonify({"error": str(exc)}), 409

    notifications = current_app.extensions["notifications"]
    alert = notifications.send_booking_cancellation(g.current_user, cancelled_booking)

    return (
        jsonify(
            {
                "message": "Booking cancelled and seats/rooms released.",
                "booking": cancelled_booking,
                "notification": alert,
            }
        ),
        200,
    )
