"""Unified multi-modal travel search endpoints (flights, trains, buses, hotels)."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, jsonify, request

search_bp = Blueprint("search", __name__, url_prefix="/api/listings")

_ALLOWED_TYPES = {"all", "flight", "train", "bus", "hotel"}


@search_bp.get("/search")
def search_listings() -> tuple[Any, int]:
    travel_type = request.args.get("type", "all").strip().lower()
    if travel_type not in _ALLOWED_TYPES:
        return (
            jsonify(
                {
                    "error": "Invalid travel type. Allowed values: all, flight, train, bus, hotel."
                }
            ),
            400,
        )

    origin = request.args.get("origin", "").strip() or None
    destination = request.args.get("destination", "").strip() or None
    departure_date = request.args.get("date", "").strip() or None

    try:
        units = int(request.args.get("units", "1"))
    except ValueError:
        return jsonify({"error": "Query parameter 'units' must be an integer."}), 400
    if units < 1:
        return jsonify({"error": "Query parameter 'units' must be at least 1."}), 400

    max_price_raw = request.args.get("max_price", "").strip()
    max_price: float | None = None
    if max_price_raw:
        try:
            max_price = float(max_price_raw)
        except ValueError:
            return jsonify({"error": "Query parameter 'max_price' must be numeric."}), 400
        if max_price < 0:
            return jsonify({"error": "Query parameter 'max_price' must be non-negative."}), 400

    listing_repo = current_app.extensions["repositories"]["listings"]
    results = listing_repo.search(
        travel_type=travel_type,
        origin=origin,
        destination=destination,
        departure_date=departure_date,
        min_units=units,
        max_price=max_price,
    )
    return jsonify({"count": len(results), "listings": results}), 200


@search_bp.get("/<listing_id>")
def get_listing(listing_id: str) -> tuple[Any, int]:
    listing_repo = current_app.extensions["repositories"]["listings"]
    listing = listing_repo.get_by_id(listing_id)
    if not listing:
        return jsonify({"error": f"Listing {listing_id} was not found."}), 404
    return jsonify({"listing": listing}), 200
