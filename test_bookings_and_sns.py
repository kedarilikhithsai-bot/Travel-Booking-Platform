"""Tests for atomic bookings, oversell prevention, cancellations, isolation, and SNS alerts."""

from __future__ import annotations

from tests.conftest import register_and_get_headers


def test_create_and_cancel_booking_with_sns_alerts(client):
    headers, _user = register_and_get_headers(client, email="traveller@example.com")

    # Check initial availability
    listing_before = client.get("/api/listings/FLT-DL-204").get_json()["listing"]
    initial_units = listing_before["available_units"]

    # Create booking for 3 seats
    book_resp = client.post(
        "/api/bookings",
        headers=headers,
        json={"listing_id": "FLT-DL-204", "units": 3, "notes": "Window seats"},
    )
    assert book_resp.status_code == 201
    book_data = book_resp.get_json()
    booking = book_data["booking"]
    assert booking["status"] == "CONFIRMED"
    assert booking["units"] == 3
    assert booking["total_price"] == round(listing_before["price"] * 3, 2)
    assert book_data["notification"]["event_type"] == "BOOKING_CONFIRMED"
    assert book_data["notification"]["status"] == "sent"

    # Inventory decremented
    listing_after_book = client.get("/api/listings/FLT-DL-204").get_json()["listing"]
    assert listing_after_book["available_units"] == initial_units - 3

    # Cancel booking
    cancel_resp = client.post(f"/api/bookings/{booking['booking_id']}/cancel", headers=headers)
    assert cancel_resp.status_code == 200
    cancel_data = cancel_resp.get_json()
    assert cancel_data["booking"]["status"] == "CANCELLED"
    assert cancel_data["notification"]["event_type"] == "BOOKING_CANCELLED"
    assert cancel_data["notification"]["status"] == "sent"

    # Inventory restored
    listing_after_cancel = client.get("/api/listings/FLT-DL-204").get_json()["listing"]
    assert listing_after_cancel["available_units"] == initial_units

    # Double cancellation rejected
    second_cancel = client.post(f"/api/bookings/{booking['booking_id']}/cancel", headers=headers)
    assert second_cancel.status_code == 409

    # SNS history recorded both confirmation and cancellation
    history_resp = client.get("/api/auth/notifications/history", headers=headers)
    assert history_resp.status_code == 200
    events = [n["event_type"] for n in history_resp.get_json()["notifications"]]
    assert events == ["BOOKING_CANCELLED", "BOOKING_CONFIRMED"]


def test_oversell_prevention_and_cross_user_isolation(client):
    headers_a, _ = register_and_get_headers(client, full_name="User A", email="usera@example.com")
    headers_b, _ = register_and_get_headers(client, full_name="User B", email="userb@example.com")

    # Requesting 19 rooms on a 18-room hotel must fail with 409
    oversell = client.post(
        "/api/bookings",
        headers=headers_a,
        json={"listing_id": "HTL-NYC-902", "units": 19},
    )
    assert oversell.status_code == 409

    # Book 2 rooms for User A
    ok = client.post(
        "/api/bookings",
        headers=headers_a,
        json={"listing_id": "HTL-NYC-902", "units": 2},
    )
    assert ok.status_code == 201
    booking_id = ok.get_json()["booking"]["booking_id"]

    # User B cannot view or cancel User A's booking
    view_b = client.get(f"/api/bookings/{booking_id}", headers=headers_b)
    assert view_b.status_code == 403

    cancel_b = client.post(f"/api/bookings/{booking_id}/cancel", headers=headers_b)
    assert cancel_b.status_code == 403

    # User B's list does not contain User A's booking
    list_b = client.get("/api/bookings", headers=headers_b).get_json()
    assert list_b["count"] == 0
