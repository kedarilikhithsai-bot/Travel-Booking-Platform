"""Contract tests verifying boto3 DynamoDB TransactWriteItems and SNS FilterPolicy payloads."""

from __future__ import annotations

import json
from typing import Any

from app.notifications import NotificationService
from app.repositories import BookingRepository


class FakeDynamoDBClient:
    """Captures transact_write_items payloads for contract verification."""

    def __init__(self) -> None:
        self.transactions: list[list[dict[str, Any]]] = []

    def transact_write_items(self, TransactItems: list[dict[str, Any]]) -> dict[str, Any]:
        self.transactions.append(TransactItems)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}


class FakeDynamoDBTable:
    def __init__(self, items: dict[str, dict[str, Any]] | None = None) -> None:
        self.items = items or {}

    def get_item(self, Key: dict[str, Any]) -> dict[str, Any]:
        pk = next(iter(Key.values()))
        item = self.items.get(pk)
        return {"Item": item} if item else {}


class FakeDynamoDBResource:
    def __init__(self, tables: dict[str, FakeDynamoDBTable]) -> None:
        self.tables = tables

    def Table(self, name: str) -> FakeDynamoDBTable:
        return self.tables[name]


class FakePaginator:
    def paginate(self, **_kwargs: Any):
        yield {"Subscriptions": []}


class FakeSNSClient:
    """Captures SNS subscribe and publish requests."""

    def __init__(self) -> None:
        self.subscriptions: list[dict[str, Any]] = []
        self.published: list[dict[str, Any]] = []

    def get_paginator(self, _name: str) -> FakePaginator:
        return FakePaginator()

    def subscribe(self, **kwargs: Any) -> dict[str, Any]:
        self.subscriptions.append(kwargs)
        return {"SubscriptionArn": "pending confirmation"}

    def publish(self, **kwargs: Any) -> dict[str, Any]:
        self.published.append(kwargs)
        return {"MessageId": "msg-123456"}


def test_dynamodb_transaction_and_sns_contracts():
    fake_ddb_client = FakeDynamoDBClient()
    fake_bookings_table = FakeDynamoDBTable()
    fake_listings_table = FakeDynamoDBTable()
    fake_ddb_resource = FakeDynamoDBResource(
        {"TravelBookings": fake_bookings_table, "TravelListings": fake_listings_table}
    )

    repo = BookingRepository(
        backend="aws",
        dynamodb_resource=fake_ddb_resource,
        dynamodb_client=fake_ddb_client,
        bookings_table_name="TravelBookings",
        listings_table_name="TravelListings",
    )

    user = {"user_id": "USR-1", "email": "alice@example.com", "full_name": "Alice"}
    listing = {
        "listing_id": "BUS-FL-701",
        "travel_type": "bus",
        "provider": "MetroCoach Lines",
        "title": "MetroCoach Sleeper Coach",
        "origin": "New York",
        "destination": "Washington DC",
        "departure_date": "2026-12-22",
        "departure_time": "07:30",
        "arrival_time": "12:00",
        "cabin_or_class": "Executive Coach",
        "price": 2850.0,
        "currency": "INR",
    }

    booking = repo.create_booking(user=user, listing=listing, units=2)
    assert len(fake_ddb_client.transactions) == 1
    tx = fake_ddb_client.transactions[0]
    assert tx[0]["Update"]["TableName"] == "TravelListings"
    assert "available_units >= :qty" in tx[0]["Update"]["ConditionExpression"]
    assert tx[1]["Put"]["TableName"] == "TravelBookings"
    assert tx[1]["Put"]["ConditionExpression"] == "attribute_not_exists(booking_id)"

    # Cancel transaction contract
    fake_bookings_table.items[booking["booking_id"]] = booking
    cancelled = repo.cancel_booking(booking["booking_id"], "USR-1")
    assert cancelled["status"] == "CANCELLED"
    assert len(fake_ddb_client.transactions) == 2
    cancel_tx = fake_ddb_client.transactions[1]
    assert cancel_tx[0]["Update"]["TableName"] == "TravelBookings"
    assert cancel_tx[1]["Update"]["TableName"] == "TravelListings"

    # SNS contract
    fake_sns = FakeSNSClient()
    sns_service = NotificationService(
        backend="aws",
        sns_client=fake_sns,
        topic_arn="arn:aws:sns:us-east-1:123456789012:TravelBookingAlerts",
    )

    sub_res = sns_service.ensure_email_subscription("Alice@Example.com")
    assert sub_res["status"] == "pending_confirmation"
    assert json.loads(fake_sns.subscriptions[0]["Attributes"]["FilterPolicy"]) == {
        "recipient_email": ["alice@example.com"]
    }

    pub_res = sns_service.send_booking_confirmation(user, booking)
    assert pub_res["status"] == "sent"
    assert pub_res["message_id"] == "msg-123456"
    attrs = fake_sns.published[0]["MessageAttributes"]
    assert attrs["recipient_email"]["StringValue"] == "alice@example.com"
    assert attrs["event_type"]["StringValue"] == "BOOKING_CONFIRMED"
