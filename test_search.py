"""Tests for unified multi-modal travel search (flights, trains, buses, hotels)."""

from __future__ import annotations


def test_search_all_modes_and_by_type(client):
    all_resp = client.get("/api/listings/search?type=all")
    assert all_resp.status_code == 200
    all_data = all_resp.get_json()
    assert all_data["count"] == 12
    modes = {item["travel_type"] for item in all_data["listings"]}
    assert modes == {"flight", "train", "bus", "hotel"}

    for mode in ("flight", "train", "bus", "hotel"):
        resp = client.get(f"/api/listings/search?type={mode}")
        assert resp.status_code == 200
        items = resp.get_json()["listings"]
        assert len(items) >= 3
        assert all(i["travel_type"] == mode for i in items)


def test_search_filters_origin_destination_price_and_validation(client):
    resp = client.get(
        "/api/listings/search?type=train&origin=new%20york&destination=boston&max_price=12000"
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] == 1
    assert data["listings"][0]["listing_id"] == "TRN-AM-301"

    invalid_type = client.get("/api/listings/search?type=spaceship")
    assert invalid_type.status_code == 400

    negative_price = client.get("/api/listings/search?max_price=-10")
    assert negative_price.status_code == 400

    single = client.get("/api/listings/HTL-LDN-901")
    assert single.status_code == 200
    assert single.get_json()["listing"]["travel_type"] == "hotel"

    missing = client.get("/api/listings/DOES-NOT-EXIST")
    assert missing.status_code == 404
