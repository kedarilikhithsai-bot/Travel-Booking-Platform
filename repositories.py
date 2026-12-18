"""Data repositories for Users, Travel Listings, and Bookings (DynamoDB + Local fallback)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from app.aws_clients import LocalStore

_SERIALIZER = TypeSerializer()
_DESERIALIZER = TypeDeserializer()


class RepositoryError(Exception):
    """Base domain exception for repository operations."""


class DuplicateUserError(RepositoryError):
    """Raised when registering an email that already exists."""


class ListingNotFoundError(RepositoryError):
    """Raised when a requested travel listing does not exist."""


class InsufficientAvailabilityError(RepositoryError):
    """Raised when requested seats or rooms exceed available inventory."""


class BookingNotFoundError(RepositoryError):
    """Raised when a booking cannot be found."""


class BookingAuthorizationError(RepositoryError):
    """Raised when a user attempts to access or cancel another user's booking."""


class BookingStateError(RepositoryError):
    """Raised when a booking cannot transition from its current state."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_dynamodb(value: Any) -> Any:
    """Recursively convert floats to Decimal for DynamoDB Table resource calls."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_dynamodb(v) for v in value]
    return value


def _from_dynamodb(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back to int or float for JSON APIs."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamodb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamodb(v) for v in value]
    return value


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    """Serialize a Python dict into low-level DynamoDB AttributeValue format."""
    converted = _to_dynamodb(item)
    return {k: _SERIALIZER.serialize(v) for k, v in converted.items()}


def _query_all(table: Any, **kwargs: Any) -> list[dict[str, Any]]:
    """Execute a paginated DynamoDB Query and return all items."""
    items: list[dict[str, Any]] = []
    response = table.query(**kwargs)
    items.extend(response.get("Items", []))
    while "LastEvaluatedKey" in response:
        response = table.query(ExclusiveStartKey=response["LastEvaluatedKey"], **kwargs)
        items.extend(response.get("Items", []))
    return [_from_dynamodb(item) for item in items]


def _scan_all(table: Any, **kwargs: Any) -> list[dict[str, Any]]:
    """Execute a paginated DynamoDB Scan and return all items."""
    items: list[dict[str, Any]] = []
    response = table.scan(**kwargs)
    items.extend(response.get("Items", []))
    while "LastEvaluatedKey" in response:
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"], **kwargs)
        items.extend(response.get("Items", []))
    return [_from_dynamodb(item) for item in items]


class UserRepository:
    """Manages traveller accounts in DynamoDB or LocalStore."""

    def __init__(
        self,
        backend: str,
        dynamodb_resource: Any = None,
        table_name: str = "TravelUsers",
        local_store: LocalStore | None = None,
    ) -> None:
        self.backend = backend
        self.table_name = table_name
        self.table = dynamodb_resource.Table(table_name) if backend == "aws" else None
        self.local_store = local_store

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                for user in self.local_store.data["users"].values():
                    if user["email"] == normalized:
                        return dict(user)
                return None

        items = _query_all(
            self.table,
            IndexName="EmailIndex",
            KeyConditionExpression=Key("email").eq(normalized),
            Limit=1,
        )
        return items[0] if items else None

    def get_by_id(self, user_id: str) -> dict[str, Any] | None:
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                user = self.local_store.data["users"].get(user_id)
                return dict(user) if user else None

        resp = self.table.get_item(Key={"user_id": user_id})
        item = resp.get("Item")
        return _from_dynamodb(item) if item else None

    def create_user(
        self,
        full_name: str,
        email: str,
        password_hash: str,
        phone: str = "",
    ) -> dict[str, Any]:
        normalized = email.strip().lower()
        user_record = {
            "user_id": f"USR-{uuid.uuid4().hex[:12].upper()}",
            "full_name": full_name.strip(),
            "email": normalized,
            "phone": phone.strip(),
            "password_hash": password_hash,
            "created_at": _utc_now_iso(),
        }

        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                for existing in self.local_store.data["users"].values():
                    if existing["email"] == normalized:
                        raise DuplicateUserError("An account with this email already exists.")
                self.local_store.data["users"][user_record["user_id"]] = dict(user_record)
                self.local_store.save()
                return dict(user_record)

        if self.get_by_email(normalized) is not None:
            raise DuplicateUserError("An account with this email already exists.")

        try:
            self.table.put_item(
                Item=_to_dynamodb(user_record),
                ConditionExpression="attribute_not_exists(user_id)",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise DuplicateUserError("Account creation conflict; please try again.") from exc
            raise
        return user_record


class ListingRepository:
    """Searches and retrieves unified bus, train, flight, and hotel inventory."""

    VALID_TYPES = {"flight", "train", "bus", "hotel"}

    def __init__(
        self,
        backend: str,
        dynamodb_resource: Any = None,
        table_name: str = "TravelListings",
        local_store: LocalStore | None = None,
    ) -> None:
        self.backend = backend
        self.table_name = table_name
        self.table = dynamodb_resource.Table(table_name) if backend == "aws" else None
        self.local_store = local_store

    def get_by_id(self, listing_id: str) -> dict[str, Any] | None:
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                item = self.local_store.data["listings"].get(listing_id)
                return dict(item) if item else None

        resp = self.table.get_item(Key={"listing_id": listing_id})
        item = resp.get("Item")
        return _from_dynamodb(item) if item else None

    def upsert_listing(self, listing: dict[str, Any]) -> dict[str, Any]:
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                self.local_store.data["listings"][listing["listing_id"]] = dict(listing)
                self.local_store.save()
                return dict(listing)

        self.table.put_item(Item=_to_dynamodb(listing))
        return listing

    def search(
        self,
        travel_type: str | None = None,
        origin: str | None = None,
        destination: str | None = None,
        departure_date: str | None = None,
        min_units: int = 1,
        max_price: float | None = None,
    ) -> list[dict[str, Any]]:
        normalized_type = travel_type.strip().lower() if travel_type else None
        if normalized_type == "all":
            normalized_type = None

        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                candidates = [dict(item) for item in self.local_store.data["listings"].values()]
        elif normalized_type in self.VALID_TYPES:
            key_expr = Key("travel_type").eq(normalized_type)
            if departure_date:
                key_expr = key_expr & Key("departure_date").eq(departure_date.strip())
            candidates = _query_all(
                self.table,
                IndexName="TypeDateIndex",
                KeyConditionExpression=key_expr,
                FilterExpression=Attr("available_units").gte(min_units),
            )
        else:
            candidates = _scan_all(
                self.table,
                FilterExpression=Attr("available_units").gte(min_units),
            )

        return self._filter_and_sort(
            candidates,
            travel_type=normalized_type,
            origin=origin,
            destination=destination,
            departure_date=departure_date,
            min_units=min_units,
            max_price=max_price,
        )

    @staticmethod
    def _filter_and_sort(
        items: list[dict[str, Any]],
        travel_type: str | None,
        origin: str | None,
        destination: str | None,
        departure_date: str | None,
        min_units: int,
        max_price: float | None,
    ) -> list[dict[str, Any]]:
        origin_q = origin.strip().lower() if origin else ""
        dest_q = destination.strip().lower() if destination else ""
        date_q = departure_date.strip() if departure_date else ""

        results: list[dict[str, Any]] = []
        for item in items:
            if travel_type and item.get("travel_type", "").lower() != travel_type:
                continue
            if item.get("available_units", 0) < min_units:
                continue
            if date_q and item.get("departure_date", "") != date_q:
                continue
            if origin_q and origin_q not in item.get("origin", "").lower():
                continue
            if dest_q and dest_q not in item.get("destination", "").lower():
                continue
            if max_price is not None and float(item.get("price", 0)) > max_price:
                continue
            results.append(item)

        results.sort(key=lambda x: (x.get("departure_date", ""), float(x.get("price", 0))))
        return results


class BookingRepository:
    """Handles atomic travel bookings and cancellations using DynamoDB Transactions."""

    def __init__(
        self,
        backend: str,
        dynamodb_resource: Any = None,
        dynamodb_client: Any = None,
        bookings_table_name: str = "TravelBookings",
        listings_table_name: str = "TravelListings",
        local_store: LocalStore | None = None,
    ) -> None:
        self.backend = backend
        self.bookings_table_name = bookings_table_name
        self.listings_table_name = listings_table_name
        self.bookings_table = dynamodb_resource.Table(bookings_table_name) if backend == "aws" else None
        self.listings_table = dynamodb_resource.Table(listings_table_name) if backend == "aws" else None
        self.dynamodb_client = dynamodb_client
        self.local_store = local_store

    def get_by_id(self, booking_id: str) -> dict[str, Any] | None:
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                booking = self.local_store.data["bookings"].get(booking_id)
                return dict(booking) if booking else None

        resp = self.bookings_table.get_item(Key={"booking_id": booking_id})
        item = resp.get("Item")
        return _from_dynamodb(item) if item else None

    def list_user_bookings(self, user_id: str) -> list[dict[str, Any]]:
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                items = [
                    dict(b)
                    for b in self.local_store.data["bookings"].values()
                    if b["user_id"] == user_id
                ]
            items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
            return items

        return _query_all(
            self.bookings_table,
            IndexName="UserBookingsIndex",
            KeyConditionExpression=Key("user_id").eq(user_id),
            ScanIndexForward=False,
        )

    def create_booking(
        self,
        user: dict[str, Any],
        listing: dict[str, Any],
        units: int,
        traveller_name: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        if units < 1:
            raise ValueError("Units (passengers/rooms) must be at least 1.")

        unit_price = float(listing["price"])
        total_price = round(unit_price * units, 2)
        now = _utc_now_iso()
        booking_record = {
            "booking_id": f"BKG-{uuid.uuid4().hex[:10].upper()}",
            "user_id": user["user_id"],
            "user_email": user["email"],
            "traveller_name": (traveller_name or user["full_name"]).strip(),
            "listing_id": listing["listing_id"],
            "travel_type": listing["travel_type"],
            "provider": listing["provider"],
            "title": listing["title"],
            "origin": listing["origin"],
            "destination": listing["destination"],
            "departure_date": listing["departure_date"],
            "departure_time": listing["departure_time"],
            "arrival_time": listing["arrival_time"],
            "cabin_or_class": listing.get("cabin_or_class", ""),
            "units": units,
            "unit_price": unit_price,
            "total_price": total_price,
            "currency": listing.get("currency", "INR"),
            "notes": notes.strip(),
            "status": "CONFIRMED",
            "created_at": now,
            "cancelled_at": None,
        }

        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                stored_listing = self.local_store.data["listings"].get(listing["listing_id"])
                if not stored_listing:
                    raise ListingNotFoundError("Selected travel listing no longer exists.")
                if stored_listing["available_units"] < units:
                    raise InsufficientAvailabilityError(
                        f"Only {stored_listing['available_units']} unit(s) remaining for {stored_listing['title']}."
                    )
                stored_listing["available_units"] -= units
                self.local_store.data["bookings"][booking_record["booking_id"]] = dict(booking_record)
                self.local_store.save()
                return dict(booking_record)

        try:
            self.dynamodb_client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self.listings_table_name,
                            "Key": _serialize_item({"listing_id": listing["listing_id"]}),
                            "UpdateExpression": "SET available_units = available_units - :qty",
                            "ConditionExpression": "attribute_exists(listing_id) AND available_units >= :qty",
                            "ExpressionAttributeValues": _serialize_item({":qty": units}),
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.bookings_table_name,
                            "Item": _serialize_item(booking_record),
                            "ConditionExpression": "attribute_not_exists(booking_id)",
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                refreshed = self.listings_table.get_item(Key={"listing_id": listing["listing_id"]}).get("Item")
                if not refreshed:
                    raise ListingNotFoundError("Selected travel listing no longer exists.") from exc
                remaining = int(_from_dynamodb(refreshed["available_units"]))
                raise InsufficientAvailabilityError(
                    f"Only {remaining} unit(s) remaining for {listing['title']}."
                ) from exc
            raise

        return booking_record

    def cancel_booking(self, booking_id: str, user_id: str) -> dict[str, Any]:
        booking = self.get_by_id(booking_id)
        if not booking:
            raise BookingNotFoundError(f"Booking {booking_id} was not found.")
        if booking["user_id"] != user_id:
            raise BookingAuthorizationError("You are not authorized to cancel this booking.")
        if booking["status"] != "CONFIRMED":
            raise BookingStateError(f"Booking {booking_id} is already {booking['status']}.")

        cancelled_at = _utc_now_iso()

        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                stored_booking = self.local_store.data["bookings"].get(booking_id)
                if not stored_booking:
                    raise BookingNotFoundError(f"Booking {booking_id} was not found.")
                if stored_booking["user_id"] != user_id:
                    raise BookingAuthorizationError("You are not authorized to cancel this booking.")
                if stored_booking["status"] != "CONFIRMED":
                    raise BookingStateError(f"Booking {booking_id} is already {stored_booking['status']}.")

                stored_booking["status"] = "CANCELLED"
                stored_booking["cancelled_at"] = cancelled_at

                stored_listing = self.local_store.data["listings"].get(stored_booking["listing_id"])
                if stored_listing:
                    stored_listing["available_units"] += int(stored_booking["units"])

                self.local_store.save()
                return dict(stored_booking)

        try:
            self.dynamodb_client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self.bookings_table_name,
                            "Key": _serialize_item({"booking_id": booking_id}),
                            "UpdateExpression": "SET #st = :cancelled, cancelled_at = :ts",
                            "ConditionExpression": "#st = :confirmed AND user_id = :uid",
                            "ExpressionAttributeNames": {"#st": "status"},
                            "ExpressionAttributeValues": _serialize_item(
                                {
                                    ":cancelled": "CANCELLED",
                                    ":confirmed": "CONFIRMED",
                                    ":ts": cancelled_at,
                                    ":uid": user_id,
                                }
                            ),
                        }
                    },
                    {
                        "Update": {
                            "TableName": self.listings_table_name,
                            "Key": _serialize_item({"listing_id": booking["listing_id"]}),
                            "UpdateExpression": "SET available_units = available_units + :qty",
                            "ConditionExpression": "attribute_exists(listing_id)",
                            "ExpressionAttributeValues": _serialize_item({":qty": int(booking["units"])}),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                raise BookingStateError(
                    f"Booking {booking_id} could not be cancelled (it may already be cancelled)."
                ) from exc
            raise

        booking["status"] = "CANCELLED"
        booking["cancelled_at"] = cancelled_at
        return booking
